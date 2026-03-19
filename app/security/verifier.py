from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import HTTPException, Request, status

from app.config import get_settings
from app.security.crypto import FeishuEncryptor


class FeishuRequestVerifier:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def verify(self, request: Request, body: bytes) -> dict[str, Any]:
        self._verify_ip(request)
        self._verify_timestamp(request)
        self._verify_signature(request, body)
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid json") from exc
        payload = self._maybe_decrypt_payload(payload)
        self._verify_token(payload)
        return payload

    def _verify_ip(self, request: Request) -> None:
        allowed = set(ip.strip() for ip in self.settings.feishu_allowed_ips if ip.strip())
        if not allowed:
            return
        host = request.client.host if request.client else ""
        if host not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ip not allowed")

    def _verify_timestamp(self, request: Request) -> None:
        ts = request.headers.get("X-Lark-Request-Timestamp", "")
        if not ts.isdigit():
            return
        now = int(time.time())
        if abs(now - int(ts)) > self.settings.feishu_request_ttl_seconds:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="request expired")

    def _verify_signature(self, request: Request, body: bytes) -> None:
        expected = request.headers.get("X-Lark-Signature", "")
        if not expected:
            return
        timestamp = request.headers.get("X-Lark-Request-Timestamp", "")
        nonce = request.headers.get("X-Lark-Request-Nonce", "")
        key = self.settings.feishu_encrypt_key
        if not key:
            return
        raw = f"{timestamp}{nonce}{key}".encode("utf-8") + body
        candidate_sha = hashlib.sha256(raw).hexdigest()
        candidate_hmac = base64.b64encode(hmac.new(key.encode("utf-8"), raw, hashlib.sha256).digest()).decode("utf-8")
        if not (hmac.compare_digest(expected, candidate_sha) or hmac.compare_digest(expected, candidate_hmac)):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid signature")

    def _verify_token(self, payload: dict[str, Any]) -> None:
        token = self.settings.feishu_verification_token
        if not token:
            return
        incoming = payload.get("token", "")
        if incoming and incoming != token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid verification token")

    def _maybe_decrypt_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        encrypted = payload.get("encrypt")
        if not encrypted:
            return payload
        key = self.settings.feishu_encrypt_key
        if not key:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="encrypt key required")
        try:
            return FeishuEncryptor.decrypt(key, encrypted)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="decrypt failed") from exc
