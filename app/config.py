from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


# Typed settings loaded from environment variables (and .env when present).
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    webhook_secret: str
    log_level: str = "INFO"


# Single cached instance so settings are parsed once per process.
@lru_cache
def get_settings() -> Settings:
    return Settings()
