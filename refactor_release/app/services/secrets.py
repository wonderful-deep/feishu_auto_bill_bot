from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional
import logging

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

log = logging.getLogger(__name__)


class SecretManager:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._cache: Optional[Dict[str, Any]] = None

    @staticmethod
    def _decode_master_key(master_key: str) -> bytes:
        s = (master_key or "").strip().strip('"').strip("'")
        s += "=" * (-len(s) % 4)
        key = base64.urlsafe_b64decode(s.encode("utf-8"))
        if len(key) not in (16, 24, 32):
            raise ValueError("AESGCM key must be 128, 192, or 256 bits.")
        return key

    def _resolve_master_key_value(self) -> str:
        # 1) Highest priority: explicit BOT_MASTER_KEY value.
        if (self.settings.bot_master_key or "").strip():
            return self.settings.bot_master_key

        # 2) If secrets_master_key_env points to an env var name, use that var.
        raw = (self.settings.secrets_master_key_env or "").strip()
        if raw:
            from_env = os.getenv(raw, "").strip()
            if from_env:
                return from_env
            # 3) Backward compatibility: allow putting key literal directly here.
            return raw

        return ""

    @staticmethod
    def generate_master_key() -> str:
        return base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=256)).decode("utf-8")

    @staticmethod
    def encrypt_payload(payload: dict[str, Any], master_key: str) -> bytes:
        key = SecretManager._decode_master_key(master_key)
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)
        plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        ciphertext = aesgcm.encrypt(nonce, plaintext, associated_data=None)
        return base64.urlsafe_b64encode(nonce + ciphertext)

    @staticmethod
    def decrypt_payload(blob: bytes, master_key: str) -> dict[str, Any]:
        key = SecretManager._decode_master_key(master_key)
        data = base64.urlsafe_b64decode(blob)
        nonce, ciphertext = data[:12], data[12:]
        aesgcm = AESGCM(key)
        plaintext = aesgcm.decrypt(nonce, ciphertext, associated_data=None)
        return json.loads(plaintext.decode("utf-8"))

    def read_all(self) -> dict[str, Any]:
        if self._cache is not None:
            return self._cache
        path = Path(self.settings.secrets_file)
        if not path.exists():
            self._cache = {}
            return self._cache
        master_key = self._resolve_master_key_value()
        if not master_key:
            log.warning("missing master key, fallback to empty secrets")
            self._cache = {}
            return self._cache
        try:
            self._cache = self.decrypt_payload(path.read_bytes(), master_key)
        except Exception:
            log.exception("decrypt secrets failed, fallback to empty secrets")
            self._cache = {}
        return self._cache

    def get(self, key: str, default: Any = None) -> Any:
        return self.read_all().get(key, default)
