from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Bridge 2.0 API"
    app_env: str = "development"
    enable_dev_notification_seed: bool = False
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://bridge2:bridge2@localhost:5432/bridge2"
    cors_origins: str = "http://localhost:5173"
    private_storage_path: Path = Path("var/private-files")
    max_upload_files_per_batch: int = 20
    max_upload_file_bytes: int = 100 * 1024 * 1024
    max_upload_batch_bytes: int = 500 * 1024 * 1024

    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 10

    refresh_token_expire_days: int = 14
    refresh_cookie_name: str = "bridge2_refresh"
    refresh_cookie_secure: bool = False
    refresh_cookie_samesite: str = "lax"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_auth_cookie_settings(self) -> "Settings":
        same_site = self.refresh_cookie_samesite.lower()
        if same_site not in {"lax", "strict", "none"}:
            raise ValueError("REFRESH_COOKIE_SAMESITE must be lax, strict, or none")
        if same_site == "none" and not self.refresh_cookie_secure:
            raise ValueError("REFRESH_COOKIE_SECURE must be true when SameSite is none")
        if self.jwt_algorithm not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be HS256, HS384, or HS512")
        if self.access_token_expire_minutes <= 0:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be greater than zero")
        if self.refresh_token_expire_days <= 0:
            raise ValueError("REFRESH_TOKEN_EXPIRE_DAYS must be greater than zero")
        if self.app_env.lower() in {"production", "prod"}:
            if not self.refresh_cookie_secure:
                raise ValueError("REFRESH_COOKIE_SECURE must be true in production")
            if len(self.jwt_secret_key.encode("utf-8")) < 32:
                raise ValueError("JWT_SECRET_KEY must be at least 32 bytes in production")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
