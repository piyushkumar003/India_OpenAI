from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = "sqlite:///./twiggy_genie.db"

    JWT_SECRET_KEY: str = "dev-secret-key-change-in-production-64chars-minimum-0123456789abcdef"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    LLM_PROVIDER: str = "groq"
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"

    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    DELIVERY_SPEED_KMH: float = 25.0
    CONFIRMATION_TTL_SECONDS: int = 300
    HIGH_VALUE_THRESHOLD_PAISE: int = 200000  # ₹2,000
    ORDER_STAGE_DURATION_SECONDS: int = 5

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
