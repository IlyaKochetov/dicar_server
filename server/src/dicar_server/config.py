from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DICAR_", extra="ignore")
    public_url: str
    secret_key: str = Field(min_length=43)
    database_url: str = "sqlite+aiosqlite:///./dicar.db"
    registration_mode: str = "disabled"
    log_level: str = "INFO"
    status_ttl_seconds: int = Field(default=30, ge=1, le=30)
    command_ttl_seconds: int = Field(default=10, ge=1, le=10)
    pairing_ttl_seconds: int = Field(default=120, ge=1, le=120)
    commands_per_minute: int = Field(default=6, ge=1, le=6)
    development: bool = False
    workers: int = 1
    redis_url: str | None = None

    @model_validator(mode="after")
    def validate_deployment(self):
        url = urlsplit(self.public_url)
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("public_url must be an absolute origin")
        if url.path not in ("", "/"):
            raise ValueError("public_url must not contain a path")
        if url.scheme != "https" and not (
            self.development and url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
        ):
            raise ValueError("HTTPS is required (HTTP loopback only in development)")
        if len(set(self.secret_key)) < 12 or any(
            value in self.secret_key.lower() for value in ("change-me", "placeholder", "example")
        ):
            raise ValueError("Generate a persistent random secret with openssl rand -hex 32")
        if self.registration_mode != "disabled":
            raise ValueError("Verified registration and invitations are not implemented; use CLI")
        if self.workers != 1 or self.redis_url:
            raise ValueError("Only single-process routing is supported in v1")
        self.public_url = self.public_url.rstrip("/")
        return self
