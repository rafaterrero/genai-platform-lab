"""Cache-aware generation delivery API contracts."""

from uuid import UUID

from pydantic import Field, field_validator

from genai_platform.api.schemas import APIModel, ProductDescriptionRequest
from genai_platform.domain.generation_delivery import DeliveryCacheStatus
from genai_platform.domain.model_identity import ModelProvenance


class ProductDescriptionRequestV2(ProductDescriptionRequest):
    """Product description request with delivery-compatible identity."""

    @field_validator("product_id")
    @classmethod
    def validate_product_id(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Invalid product identifier")

        return value


class GenerationMetadataV2(APIModel):
    """Separate current inference consumption from original provenance."""

    model: str
    prompt_version: str
    cache_status: DeliveryCacheStatus

    pre_persistence_latency_ms: float = Field(ge=0, allow_inf_nan=False)

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)

    original_input_tokens: int | None = Field(default=None, ge=0)
    original_output_tokens: int | None = Field(default=None, ge=0)

    original_inference_latency_ms: float = Field(ge=0, allow_inf_nan=False)

    generation_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")

    provenance: ModelProvenance


class ProductDescriptionResponseV2(APIModel):
    """One independent delivery of original generated content."""

    generation_id: UUID
    delivery_id: UUID
    product_id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=4000)
    metadata: GenerationMetadataV2
