from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="app.env", env_file_encoding="utf-8")

    app_name: str = "feishu-bill-bot"
    timezone: str = "Asia/Shanghai"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    public_host: str = "0.0.0.0"
    public_port: int = 8000
    admin_host: str = "127.0.0.1"
    admin_port: int = 8001

    database_url: str = "sqlite:///./data/billbot.db"
    data_dir: str = "./data"

    feishu_app_id: str = ""
    feishu_app_secret: str = ""
    feishu_verification_token: str = ""
    feishu_encrypt_key: str = ""
    feishu_allowed_ips: list[str] = Field(default_factory=list)
    feishu_request_ttl_seconds: int = 600

    admin_user_ids: list[str] = Field(default_factory=list)
    user_name_overrides: dict[str, str] = Field(default_factory=dict)

    max_request_body_bytes: int = 1024 * 64
    ip_rate_limit_per_minute: int = 120
    chat_rate_limit_per_minute: int = 90

    secrets_file: str = "./secrets/secrets.enc"
    secrets_master_key_env: str = "PPHVSTjSKX2OKHWfsrWj9dzBZYOPDaRr6FKQ4OvpTmU="
    bot_master_key: str = ""

    enable_glm: bool = True
    glm_base_url: str = "https://open.bigmodel.cn/api/coding/paas/v4"
    glm_model: str = "glm-4.7"
    glm_parse_model: str = "glm-4-flash"

    include_vehicle_income: bool = False
    security_alert_chat_id: str = ""

    def resolved_data_dir(self) -> Path:
        path = Path(self.data_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.resolved_data_dir()
    Path(settings.secrets_file).parent.mkdir(parents=True, exist_ok=True)
    return settings
