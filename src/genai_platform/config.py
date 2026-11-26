"""Application configuration."""

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven application settings."""

    model_config = SettingsConfigDict(
        env_prefix="GENAI_",
        env_file=".env",
        extra="ignore",
    )

    app_name: str = "GenAI Platform Engineering Lab"
    app_version: str = "0.1.0"

    inference_base_url: HttpUrl = HttpUrl("http://localhost:18000")

    inference_model: str = "retail-description-model"
    inference_model_id: str = "Qwen/Qwen3.5-4B"
    inference_disable_thinking: bool = True

    inference_connect_timeout: float = Field(default=5.0, gt=0)
    inference_read_timeout: float = Field(default=60.0, gt=0)
    inference_write_timeout: float = Field(default=10.0, gt=0)
    inference_pool_timeout: float = Field(default=5.0, gt=0)

    inference_max_connections: int = Field(default=20, ge=1)
    inference_max_keepalive_connections: int = Field(
        default=10,
        ge=0,
    )

    generation_timeout_seconds: float = Field(
        default=75.0,
        gt=0,
        allow_inf_nan=False,
    )
