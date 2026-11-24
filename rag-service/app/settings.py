from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='RAG_', extra='ignore')
    database_url: str = 'postgresql://rag:rag@localhost:5432/rag'
    admin_key: str = ''
    cors_origins: str = ''
    allow_http_models: bool = False
    model_timeout: float = 60
    model_concurrency: int = 4
    job_lease_seconds: int = 180
    upload_mb: int = 20
    rate_limit_per_minute: int = 120


@lru_cache
def settings():
    return Settings()
