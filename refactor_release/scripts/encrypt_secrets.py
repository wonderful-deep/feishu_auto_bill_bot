from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.services.secrets import SecretManager


def main() -> None:
    parser = argparse.ArgumentParser(description="Encrypt secrets into secrets.enc")
    parser.add_argument("--glm-api-key", required=True, help="GLM API key")
    parser.add_argument("--output", default=None, help="Override output path")
    args = parser.parse_args()

    settings = get_settings()
    output = Path(args.output or settings.secrets_file)
    output.parent.mkdir(parents=True, exist_ok=True)

    # Keep behavior compatible with runtime secret resolution:
    # BOT_MASTER_KEY > env var named by secrets_master_key_env > literal secrets_master_key_env.
    master_key = (settings.bot_master_key or "").strip()
    if not master_key:
        env_name_or_key = (settings.secrets_master_key_env or "").strip()
        master_key = os.getenv(env_name_or_key, "").strip() if env_name_or_key else ""
        if not master_key:
            master_key = env_name_or_key
    if not master_key:
        master_key = SecretManager.generate_master_key()
        print(f"Missing BOT_MASTER_KEY. Generated key:\n{master_key}")

    payload = {"glm_api_key": args.glm_api_key}
    blob = SecretManager.encrypt_payload(payload, master_key)
    output.write_bytes(blob)
    print(json.dumps({"output": str(output), "keys": list(payload.keys())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
