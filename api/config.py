"""api/config.py — Application settings loaded from environment / .env file."""

import re
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    db_path: str = "plainville.db"
    environment: Literal["production", "local"] = "production"
    local_public_record_demo: bool = False
    corrections_email: str | None = None

    @field_validator("corrections_email")
    @classmethod
    def validate_contact(cls, value):
        if value is not None and not re.fullmatch(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value
        ):
            raise ValueError("corrections_email must be a plain email address")
        return value

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
