"""Application configuration."""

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
