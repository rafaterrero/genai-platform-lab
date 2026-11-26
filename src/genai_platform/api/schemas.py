"""Public API contracts for retail description generation."""

import math
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
)

from genai_platform.domain.enums import CacheStatus, Language, Tone

AttributeName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z][a-zA-Z0-9_-]*$",
    ),
]

AttributeValue = StrictStr | StrictInt | StrictFloat | StrictBool


class APIModel(BaseModel):
    """Shared API model configuration."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class ProductDescriptionRequest(APIModel):
    """Structured input for product description generation."""

    product_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)

    attributes: dict[AttributeName, AttributeValue] = Field(
        min_length=1,
        max_length=30,
    )

    language: Language = Language.EN_GB
    tone: Tone = Tone.PROFESSIONAL
    max_words: int = Field(default=80, ge=20, le=200, strict=True)

    @field_validator("attributes")
    @classmethod
    def validate_attributes(
        cls,
        attributes: dict[str, AttributeValue],
    ) -> dict[str, AttributeValue]:
        """Reject invalid or excessively large attribute values."""

        for key, value in attributes.items():
            if isinstance(value, str):
                if not value.strip():
                    raise ValueError(f"Attribute '{key}' must not be empty")

                if len(value) > 500:
                    raise ValueError(f"Attribute '{key}' exceeds 500 characters")

            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"Attribute '{key}' must be finite")

        return attributes


class GenerationMetadata(APIModel):
    """Technical metadata associated with a generation."""

    model: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)

    cache_status: CacheStatus = CacheStatus.DISABLED

    latency_ms: float = Field(ge=0, allow_inf_nan=False)

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ProductDescriptionResponse(APIModel):
    """Public response for a completed generation."""

    generation_id: UUID
    product_id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=4000)
    metadata: GenerationMetadata
