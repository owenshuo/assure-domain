from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AssureDomainSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="ASSUREDOMAIN_",
        extra="ignore",
    )

    namecom_mode: Literal["fixture", "sandbox"] = "fixture"
    namecom_base_url: str = "https://api.dev.name.com"
    namecom_username: str = ""
    namecom_token: SecretStr = Field(default_factory=lambda: SecretStr(""))
    allow_sandbox_writes: bool = False
    sandbox_execution_key: SecretStr = Field(default_factory=lambda: SecretStr(""))

    @model_validator(mode="after")
    def validate_namecom_boundary(self) -> AssureDomainSettings:
        if self.namecom_mode == "sandbox":
            if self.namecom_base_url.rstrip("/") != "https://api.dev.name.com":
                raise ValueError("sandbox_mode_requires_namecom_test_endpoint")
            if not self.namecom_username.endswith("-test"):
                raise ValueError("sandbox_username_must_end_with_test")
            if not self.namecom_token.get_secret_value():
                raise ValueError("sandbox_token_required")
            if (
                self.allow_sandbox_writes
                and len(self.sandbox_execution_key.get_secret_value()) < 16
            ):
                raise ValueError("sandbox_writes_require_execution_key")
        return self
