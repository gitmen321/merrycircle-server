from functools import lru_cache
from ipaddress import ip_network
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    environment: Literal["development", "test", "production"] = "development"
    database_url: str = ""
    migration_database_url: str = ""
    secret_key: str = ""
    allowed_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    admin_allowed_origins: list[str] = ["http://localhost:5174", "http://127.0.0.1:5174"]
    admin_mfa_encryption_key: SecretStr = SecretStr("")
    google_client_id: str = ""
    cookie_secure: bool = False
    hold_seconds: int = Field(600, ge=30, le=3600)
    capacity_limit: int = Field(500, ge=1, le=100000)
    platform_fee_bps: int = Field(0, ge=0, le=10000)
    event_creation_fee_paise: Literal[0] = 0
    public_review_required: bool = True
    log_directory: str = "logs"
    release: str = "local"
    run_worker_in_api: bool = False
    worker_poll_seconds: int = Field(1, ge=1, le=60)
    log_to_stdout: bool = False
    redis_url: SecretStr = SecretStr("")
    cache_enabled: bool = True
    cache_ttl_seconds: int = Field(30, ge=5, le=60)
    cache_max_entries: int = Field(500, ge=1, le=2000)
    max_request_bytes: int = Field(65536, ge=16384, le=1048576)
    trusted_proxy_cidrs: list[str] = []
    cloudinary_cloud_name: str = "dsupae09p"
    cloudinary_api_key: SecretStr = SecretStr("")
    cloudinary_api_secret: SecretStr = SecretStr("")
    cloudinary_upload_preset: str = "merrycircle_covers"
    cloudinary_cover_folder: str = ""

    @model_validator(mode="after")
    def production_safe(self):
        if self.environment == "production" and set(self.allowed_origins) & set(self.admin_allowed_origins):
            raise ValueError("User and administrator origins must be separate")
        if self.redis_url.get_secret_value() and not self.redis_url.get_secret_value().startswith("rediss://"):
            raise ValueError("Redis must use a TLS rediss URL")
        for value in self.trusted_proxy_cidrs:
            network = ip_network(value)
            if network.prefixlen == 0:
                raise ValueError("Trust specific proxy networks, never every address")
        if not self.cloudinary_cover_folder:
            self.cloudinary_cover_folder = (
                f"merrycircle/{'prod' if self.environment == 'production' else 'dev'}/covers"
            )
        if self.database_url and not self.database_url.startswith("postgresql+psycopg://"):
            raise ValueError("Use a Supabase PostgreSQL psycopg URL; no local/SQLite fallback")
        for value in (self.database_url, self.migration_database_url):
            if value:
                parsed = urlsplit(value.replace("postgresql+psycopg", "postgresql"))
                if parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
                    raise ValueError("Local PostgreSQL is intentionally unsupported")
                if parse_qs(parsed.query).get("sslmode", [""])[0] not in {
                    "require",
                    "verify-ca",
                    "verify-full",
                }:
                    raise ValueError("Cloud PostgreSQL URLs must require TLS")
        if self.environment == "production" and (len(self.secret_key) < 32 or not self.cookie_secure):
            raise ValueError("Production requires a random SECRET_KEY and secure cookies")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()
