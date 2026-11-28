"""Application configuration."""

from pathlib import Path

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

from genai_platform.domain.generation_policy import GenerationPolicy
from genai_platform.domain.model_capabilities import ModelCapabilities
from genai_platform.domain.model_identity import ModelIdentity
from genai_platform.domain.model_profile import ModelProfile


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

    inference_provider: str = "vllm"
    foundry_auth_mode: str | None = None
    inference_profile_id: str = "retail-fast"

    inference_deployment_version: str | None = None
    inference_model_revision: str | None = None

    inference_max_context_tokens: int = Field(default=4096, ge=1)
    inference_max_output_tokens: int = Field(default=512, ge=1)

    inference_supports_seed: bool = True
    inference_supports_system_messages: bool = True

    inference_temperature_min: float = 0.0
    inference_temperature_max: float = 2.0

    generation_policy_version: str = "1.0.0"
    generation_temperature: float = 0.0
    generation_max_tokens: int = Field(default=512, ge=1)
    generation_use_seed: bool = True
    generation_seed: int = 42

    # Optional durable persistence.
    persistence_enabled: bool = False

    db_host: str = Field(default="postgres", min_length=1)
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = Field(default="genai_platform", min_length=1)
    db_user: str = Field(default="genai_runtime", min_length=1)

    db_password_file: Path | None = None

    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=2, ge=0)

    db_pool_timeout: float = Field(default=5.0, gt=0, allow_inf_nan=False)
    db_connect_timeout: int = Field(default=5, ge=2)
    db_statement_timeout_ms: int = Field(default=5000, ge=1)
    db_lock_timeout_ms: int = Field(default=3000, ge=1)

    persistence_timeout_seconds: float = Field(default=15.0, gt=0, allow_inf_nan=False)
    persistence_readiness_timeout_seconds: float = Field(
        default=3.0, gt=0, allow_inf_nan=False
    )

    # Optional V2 and application-level caching.
    v2_enabled: bool = False
    l1_cache_enabled: bool = False
    cache_deployment_reuse_authorized: bool = False
    cache_authorization_scope: str | None = Field(
        default=None, min_length=1, max_length=128
    )
    cache_persistence_namespace: str | None = Field(
        default=None, min_length=1, max_length=128
    )
    l1_cache_max_entries: int = Field(default=10000, ge=1)
    l1_cache_max_bytes: int = Field(default=64 * 1024 * 1024, ge=1)
    l1_cache_ttl_seconds: float = Field(default=300.0, gt=0, allow_inf_nan=False)
    single_flight_max_keys: int = Field(default=64, ge=1)
    single_flight_max_consumers_per_key: int = Field(default=128, ge=1)

    # Optional shared cache.
    l2_cache_enabled: bool = False
    l2_cache_ttl_seconds: int = Field(default=900, ge=1, le=86400)
    redis_host: str = "redis"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_user: str = "genai_runtime"
    redis_password_file: Path | None = None
    redis_max_connections: int = Field(default=8, ge=1, le=64)
    redis_timeout_seconds: float = Field(default=0.5, gt=0, le=2, allow_inf_nan=False)

    distributed_single_flight_enabled: bool = False
    distributed_wait_timeout_seconds: float = Field(
        default=5.0, gt=0, le=30, allow_inf_nan=False
    )

    metrics_enabled: bool = False
    tracing_enabled: bool = False
    tracing_sample_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    tracing_otlp_endpoint: str = "http://collector:4318/v1/traces"

    def model_profile(self) -> ModelProfile:
        """Build the configured inference profile."""

        return ModelProfile(
            identity=ModelIdentity(
                provider=self.inference_provider,
                profile_id=self.inference_profile_id,
                model_id=self.inference_model_id,
                serving_id=self.inference_model,
                deployment_version=self.inference_deployment_version,
                configured_revision=self.inference_model_revision,
            ),
            capabilities=ModelCapabilities(
                max_context_tokens=self.inference_max_context_tokens,
                max_output_tokens=self.inference_max_output_tokens,
                supports_seed=self.inference_supports_seed,
                supports_system_messages=self.inference_supports_system_messages,
                temperature_min=self.inference_temperature_min,
                temperature_max=self.inference_temperature_max,
            ),
            policy=GenerationPolicy(
                version=self.generation_policy_version,
                temperature=self.generation_temperature,
                max_tokens=self.generation_max_tokens,
                seed=(self.generation_seed if self.generation_use_seed else None),
            ),
        )
