from __future__ import annotations

import base64
import hashlib
import struct
from typing import Any, Dict

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7


def _b64decode_padded(data: str) -> bytes:
    pad_len = (4 - len(data) % 4) % 4
    return base64.b64decode(data + ("=" * pad_len))


class FeishuEncryptor:
    @staticmethod
    def decrypt(encrypt_key: str, encrypted_b64: str) -> Dict[str, Any]:
        ciphertext = _b64decode_padded(encrypted_b64)
        import json

        # Try Feishu framed format first:
        # key = base64_decode(encrypt_key), iv = key[:16]
        try:
            key = _b64decode_padded(encrypt_key)
            plain = _aes_cbc_pkcs7_decrypt(ciphertext, key, key[:16])
            msg_len = struct.unpack("!I", plain[16:20])[0]
            msg = plain[20 : 20 + msg_len]
            return json.loads(msg.decode("utf-8"))
        except Exception:
            pass

        # Fallback format observed in production callbacks:
        # key = SHA256(encrypt_key), iv = key[:16], plaintext starts with random 16 bytes then JSON.
        key2 = hashlib.sha256(encrypt_key.encode("utf-8")).digest()
        plain2 = _aes_cbc_pkcs7_decrypt(ciphertext, key2, key2[:16])
        start = plain2.find(b"{")
        if start < 0:
            raise ValueError("json start not found after decrypt")
        return json.loads(plain2[start:].decode("utf-8"))


def _aes_cbc_pkcs7_decrypt(ciphertext: bytes, key: bytes, iv: bytes) -> bytes:
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()
