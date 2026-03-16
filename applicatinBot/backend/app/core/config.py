from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "serveone-api"
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8080

    firebase_project_id: str = ""
    backend_api_key: str = ""
    auth_session_days: int = 30

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", case_sensitive=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
