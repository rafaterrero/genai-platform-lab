"""Immutable records of successful, validated generations."""

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.inference import InferenceRequest, InferenceResult
from genai_platform.domain.model_identity import ModelProvenance


def _required_text(name: str, value: str | None) -> str:
    """Require a non-empty, normalized metadata value."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"Invalid generation metadata: {name}")

    return value


def _validate_fingerprint(name: str, value: str) -> None:
    """Require a canonical SHA-256 hexadecimal fingerprint."""
    if not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError(f"Invalid fingerprint: {name}")


@dataclass(frozen=True, slots=True)
class GenerationRecord:
    """Durable representation of a successful generation."""

    generation_id: UUID
    product_id: str
    description: str

    provenance: ModelProvenance
    generation_fingerprint: str

    prompt_version: str
    prompt_fingerprint: str
    prompt_builder_version: str
    policy_version: str

    temperature: float
    max_tokens: int
    seed: int | None

    finish_reason: str
    input_tokens: int | None
    output_tokens: int | None

    inference_latency_ms: float
    generation_latency_ms: float

    created_at: datetime

    def __post_init__(self) -> None:
        """Validate durable record invariants."""

        if not isinstance(self.generation_id, UUID):
            raise ValueError("Invalid generation identifier")

        if not isinstance(self.provenance, ModelProvenance):
            raise ValueError("Invalid model provenance")

        _required_text("product_id", self.product_id)

        if len(self.product_id) > 64:
            raise ValueError("Product identifier exceeds length limit")

        _required_text("description", self.description)

        if len(self.description) > 4000:
            raise ValueError("Description exceeds length limit")

        for name in (
            "prompt_version",
            "prompt_builder_version",
            "policy_version",
            "finish_reason",
        ):
            _required_text(name, getattr(self, name))

        for name in (
            "generation_fingerprint",
            "prompt_fingerprint",
        ):
            value = _required_text(name, getattr(self, name))
            _validate_fingerprint(name, value)

        if not math.isfinite(self.temperature) or not (0.0 <= self.temperature <= 2.0):
            raise ValueError("Invalid generation temperature")

        if type(self.max_tokens) is not int or self.max_tokens < 1:
            raise ValueError("Invalid maximum output tokens")

        if self.seed is not None and type(self.seed) is not int:
            raise ValueError("Invalid generation seed")

        for name in ("input_tokens", "output_tokens"):
            value = getattr(self, name)

            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"Invalid token usage: {name}")

        for name in (
            "inference_latency_ms",
            "generation_latency_ms",
        ):
            value = getattr(self, name)

            if not math.isfinite(value) or value < 0:
                raise ValueError(f"Invalid latency: {name}")

        if self.created_at.utcoffset() is None:
            raise ValueError("Creation timestamp must be timezone-aware")

        object.__setattr__(
            self,
            "created_at",
            self.created_at.astimezone(UTC),
        )

    @classmethod
    def from_inference(
        cls,
        *,
        generation_id: UUID,
        product_id: str,
        request: InferenceRequest,
        result: InferenceResult,
        generation_latency_ms: float,
        created_at: datetime,
    ) -> "GenerationRecord":
        """Build a durable record from validated inference contracts."""

        if result.outcome is not CompletionOutcome.COMPLETED:
            raise ValueError("Only completed generations can be persisted")

        return cls(
            generation_id=generation_id,
            product_id=product_id,
            description=result.content.strip(),
            provenance=result.provenance,
            generation_fingerprint=_required_text(
                "generation_fingerprint",
                result.generation_fingerprint,
            ),
            prompt_version=_required_text(
                "prompt_version",
                request.prompt_version,
            ),
            prompt_fingerprint=_required_text(
                "prompt_fingerprint",
                request.prompt_fingerprint,
            ),
            prompt_builder_version=_required_text(
                "prompt_builder_version",
                request.prompt_builder_version,
            ),
            policy_version=_required_text(
                "policy_version",
                request.policy_version,
            ),
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            seed=request.seed,
            finish_reason=result.finish_reason,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            inference_latency_ms=result.latency_ms,
            generation_latency_ms=generation_latency_ms,
            created_at=created_at,
        )
