from __future__ import annotations

import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import EventIdempotency, MessageIdempotency
from app.security.crypto import FeishuEncryptor
from app.security.rate_limit import SlidingWindowLimiter
from app.security.verifier import FeishuRequestVerifier
from app.services.command_service import CommandService
from app.services.feishu_client import FeishuClient

router = APIRouter(prefix="/feishu", tags=["feishu"])
log = logging.getLogger(__name__)

verifier = FeishuRequestVerifier()
feishu_client = FeishuClient()
settings = get_settings()
ip_limiter: Optional[SlidingWindowLimiter] = None
chat_limiter: Optional[SlidingWindowLimiter] = None


def install_limiters(ip: SlidingWindowLimiter, chat: SlidingWindowLimiter) -> None:
    global ip_limiter, chat_limiter
    ip_limiter = ip
    chat_limiter = chat


@router.post("/webhook")
async def feishu_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()

    # Handle Feishu URL verification first, before strict event checks.
    try:
        raw_payload = json.loads(body.decode("utf-8"))
    except Exception:
        raw_payload = {}

    if "challenge" in raw_payload:
        token = raw_payload.get("token", "")
        if settings.feishu_verification_token and token and token != settings.feishu_verification_token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid verification token")
        return JSONResponse(content={"challenge": raw_payload.get("challenge", "")})

    # Encrypted URL verification: decrypt first and return challenge early.
    encrypted = raw_payload.get("encrypt")
    if encrypted and settings.feishu_encrypt_key:
        try:
            decrypted = FeishuEncryptor.decrypt(settings.feishu_encrypt_key, encrypted)
            if "challenge" in decrypted:
                token = decrypted.get("token", "")
                if settings.feishu_verification_token and token and token != settings.feishu_verification_token:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid verification token")
                return JSONResponse(content={"challenge": decrypted.get("challenge", "")})
        except Exception:
            # Continue to unified verifier for normal encrypted events.
            pass

    payload = await verifier.verify(request, body)

    if "challenge" in payload:
        return JSONResponse(content={"challenge": payload.get("challenge", "")})

    if not _allow_ip(request):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many requests (ip)")

    header = payload.get("header") or {}
    event = payload.get("event") or {}
    event_id = header.get("event_id", "")
    event_type = header.get("event_type", "")

    if not event_id:
        log.warning("ignore callback without event_id")
        return {"code": 0, "msg": "ignored without event_id"}
    if _is_duplicate_event(db, event_id):
        return {"code": 0, "msg": "ok"}
    _save_event_id(db, event_id, event_type)

    if event_type != "im.message.receive_v1":
        return {"code": 0, "msg": "ignored"}

    message = event.get("message") or {}
    if message.get("chat_type") != "group":
        return {"code": 0, "msg": "ignored non-group"}
    sender_type = (event.get("sender") or {}).get("sender_type", "")
    if sender_type == "app":
        return {"code": 0, "msg": "ignored bot self message"}
    chat_id = message.get("chat_id", "")
    if not _allow_chat(chat_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many requests (chat)")
    msg_id = message.get("message_id", "")
    if not msg_id:
        return {"code": 0, "msg": "ignored without message_id"}
    if _is_duplicate_message(db, chat_id=chat_id, message_id=msg_id, event_id=event_id):
        return {"code": 0, "msg": "ok duplicate message"}

    sender = (event.get("sender") or {}).get("sender_id") or {}
    open_id = sender.get("open_id", "")
    union_id = sender.get("union_id", "")
    user_id = sender.get("user_id", "") or open_id or sender.get("union_id", "")
    user_name = ((event.get("sender") or {}).get("sender_name")) or ""
    if user_id in settings.user_name_overrides:
        user_name = settings.user_name_overrides[user_id]
    if not user_name:
        try:
            if open_id:
                user_name = feishu_client.get_user_name_by_open_id(open_id, chat_id=chat_id)
            else:
                user_name = user_id or "unknown"
        except Exception:
            log.exception("lookup user name failed")
            user_name = user_id or "unknown"
    content = message.get("content", "")
    text = CommandService.extract_text_from_message_content(content)

    cmd = CommandService(db)
    try:
        reply = cmd.handle_text(
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            msg_id=msg_id,
            text=text,
            open_id=open_id,
            union_id=union_id,
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        log.exception("command handling failed")
        detail = str(exc).strip() or "no detail"
        if len(detail) > 300:
            detail = detail[:300] + "..."
        reply = f"\u5904\u7406\u5931\u8d25: {type(exc).__name__}: {detail}"

    try:
        feishu_client.send_text_to_chat(chat_id, reply)
    except Exception:
        log.exception("send message failed")
    return {"code": 0, "msg": "ok"}


def _allow_ip(request: Request) -> bool:
    if ip_limiter is None:
        return True
    host = request.client.host if request.client else "unknown"
    return ip_limiter.allow(host)


def _allow_chat(chat_id: str) -> bool:
    if chat_limiter is None:
        return True
    return chat_limiter.allow(chat_id)


def _is_duplicate_event(db: Session, event_id: str) -> bool:
    row = db.scalar(select(EventIdempotency).where(EventIdempotency.event_id == event_id))
    return row is not None


def _save_event_id(db: Session, event_id: str, event_type: str) -> None:
    db.add(EventIdempotency(event_id=event_id, event_type=event_type))
    db.flush()


def _is_duplicate_message(db: Session, chat_id: str, message_id: str, event_id: str) -> bool:
    exists = db.scalar(
        select(MessageIdempotency).where(
            MessageIdempotency.chat_id == chat_id,
            MessageIdempotency.message_id == message_id,
        )
    )
    if exists is not None:
        return True
    db.add(MessageIdempotency(chat_id=chat_id, message_id=message_id, event_id=event_id))
    db.flush()
    return False
