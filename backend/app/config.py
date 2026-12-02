from functools import lru_cache
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    jwt_secret: str
    jwt_ttl_minutes: int = 30
    bcrypt_rounds: int = Field(default=12, ge=4, le=15)  # 12 = production default; tests use 4
    seed_viewer_password: str | None = None
    seed_analyst_password: str | None = None
    seed_admin_password: str | None = None
    db_path: str = "backend/data/gateway.db"
    policy_path: str = "backend/policy.yaml"
    rate_limit_per_min: int = 30
    tool_max_retries: int = 2
    retry_backoff_s: float = 0.05
    llm_provider: str = "mock"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    llm_max_calls_per_min: int = 10
    llm_max_calls_per_day: int = 200
    llm_price_in_per_1m: float = 0.10
    llm_price_out_per_1m: float = 0.40
    tool_result_max_chars: int = 2000  # ~500 tokens

    @field_validator("jwt_secret")
    @classmethod
    def _secret_len(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
