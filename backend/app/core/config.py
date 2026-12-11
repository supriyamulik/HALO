import os
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_DEV_SECRET = "dev-secret-key-change-in-production-halo-2024"


class Settings(BaseSettings):
    ENV: str = os.environ.get("HALO_ENV", "development")
    SECRET_KEY: str = DEFAULT_DEV_SECRET
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    DATABASE_URL: str = "sqlite:///./halo.db"
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"

    model_config = SettingsConfigDict(env_file=".env", extra="allow")

    @property
    def cors_origins_list(self) -> List[str]:
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        return origins or ["http://localhost:5173"]

    def validate_runtime_security(self) -> None:
        if self.ENV.lower() == "production" and (not self.SECRET_KEY or self.SECRET_KEY == DEFAULT_DEV_SECRET):
            raise RuntimeError(
                "HALO_ENV=production requires a non-default SECRET_KEY set in environment/.env."
            )


settings = Settings()
