from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from app.config import get_settings


@dataclass
class TokenCache:
    token: str = ""
    expire_at: float = 0.0


@dataclass
class UserNameCacheItem:
    name: str
    expire_at: float


class FeishuClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.token_cache = TokenCache()
        self._user_name_cache: dict[str, UserNameCacheItem] = {}
        self._user_name_cache_ttl_seconds = 600

    def _tenant_access_token(self) -> str:
        now = time.time()
        if self.token_cache.token and self.token_cache.expire_at > now + 30:
            return self.token_cache.token
        payload = {"app_id": self.settings.feishu_app_id, "app_secret": self.settings.feishu_app_secret}
        with httpx.Client(timeout=8.0) as client:
            resp = client.post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal", json=payload)
            resp.raise_for_status()
        data = resp.json()
        token = data.get("tenant_access_token", "")
        expire = int(data.get("expire", 3600))
        self.token_cache = TokenCache(token=token, expire_at=now + expire)
        return token

    def send_text_to_chat(self, chat_id: str, text: str) -> None:
        token = self._tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        payload = {"receive_id": chat_id, "msg_type": "text", "content": json.dumps({"text": text}, ensure_ascii=False)}
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()

    def get_user_name_by_open_id(self, open_id: str, chat_id: str = "") -> str:
        if not open_id:
            return "unknown"
        now = time.time()
        cached = self._user_name_cache.get(open_id)
        if cached and cached.expire_at > now:
            return cached.name

        # Prefer chat-level display name / nickname if chat_id is available.
        if chat_id:
            chat_name = self._get_chat_member_name(chat_id=chat_id, open_id=open_id)
            if chat_name:
                self._user_name_cache[open_id] = UserNameCacheItem(
                    name=chat_name, expire_at=now + self._user_name_cache_ttl_seconds
                )
                return chat_name

        token = self._tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(
                f"https://open.feishu.cn/open-apis/contact/v3/users/{open_id}",
                headers=headers,
                params={"user_id_type": "open_id"},
            )
        if resp.status_code >= 400:
            return open_id
        data = resp.json()
        user = (((data or {}).get("data") or {}).get("user") or {})
        # nickname/display name is usually closer to what users expect in chat.
        name = (
            user.get("nickname")
            or user.get("display_name")
            or user.get("name")
            or open_id
        )
        self._user_name_cache[open_id] = UserNameCacheItem(name=name, expire_at=now + self._user_name_cache_ttl_seconds)
        return name

    def _get_chat_member_name(self, chat_id: str, open_id: str) -> str:
        token = self._tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(
                f"https://open.feishu.cn/open-apis/im/v1/chats/{chat_id}/members/{open_id}",
                headers=headers,
                params={"member_id_type": "open_id"},
            )
        if resp.status_code >= 400:
            return ""
        data = resp.json()
        member = (((data or {}).get("data") or {}).get("member") or {})
        return (
            member.get("name")
            or member.get("display_name")
            or member.get("member_name")
            or member.get("nickname")
            or ""
        )
