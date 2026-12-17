
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )

    database_url: str = (
        "postgresql+psycopg://plotory:plotory@localhost:5432/plotory"
    )

    jwt_secret: str = "ganti-ini"

    jwt_expire_minutes: int = 60 * 24

    gemini_api_key: str = ""

    gemini_model: str = "gemini-3.5-flash-lite"

    groq_api_key: str = ""

    groq_model: str = "openai/gpt-oss-120b"

    agent_max_steps: int = 8

    approval_ttl_hours: int = 24

    export_dir: str = "exports"

    upload_dir: str = "uploads"

    max_upload_bytes: int = 5 * 1024 * 1024


settings = Settings()
