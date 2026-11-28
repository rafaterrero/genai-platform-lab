"""Provider-independent generation cache contracts."""

import re
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.inference import InferenceResult
from genai_platform.domain.model_identity import ModelProvenance


@dataclass(frozen=True, slots=True)
class CachedGeneration:
    """Reusable content with its original inference identity."""

    generation_id: UUID
    result: InferenceResult = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.generation_id, UUID):
            raise ValueError("Invalid cached generation identifier")

        if not isinstance(self.result, InferenceResult):
            raise ValueError("Invalid cached inference result")

        result = self.result

        if result.outcome is not CompletionOutcome.COMPLETED:
            raise ValueError("Only completed generations may be cached")

        if (
            not isinstance(result.content, str)
            or not result.content
            or result.content != result.content.strip()
            or len(result.content) > 4000
        ):
            raise ValueError("Invalid cached content")

        if not isinstance(result.provenance, ModelProvenance):
            raise ValueError("Invalid cached model provenance")

        if (
            not isinstance(result.generation_fingerprint, str)
            or re.fullmatch(
                r"[0-9a-f]{64}",
                result.generation_fingerprint,
            )
            is None
        ):
            raise ValueError("Invalid cached generation fingerprint")

        if not isinstance(result.finish_reason, str) or not result.finish_reason:
            raise ValueError("Invalid cached finish reason")

        if type(result.latency_ms) not in (
            int,
            float,
        ) or not 0 <= result.latency_ms < float("inf"):
            raise ValueError("Invalid cached inference latency")

        for tokens in (result.input_tokens, result.output_tokens):
            if tokens is not None and (type(tokens) is not int or tokens < 0):
                raise ValueError("Invalid cached token usage")


class CacheUnavailableError(Exception):
    """An optional cache dependency is unavailable."""


class GenerationCache(Protocol):
    """Optional storage for reusable generation content."""

    async def get(self, key: str) -> CachedGeneration | None:
        """Return reusable content or a cache miss."""
        ...

    async def put(
        self,
        key: str,
        value: CachedGeneration,
    ) -> bool:
        """Return whether the entry was admitted to the cache."""
        ...

    async def put_until(
        self,
        key: str,
        value: CachedGeneration,
        deadline: float,
    ) -> bool:
        """Admit an entry without exceeding a monotonic deadline."""
        ...


class SharedGenerationCache(Protocol):
    """Shared cache preserving the remaining lifetime of entries."""

    async def get(self, key: str) -> tuple[CachedGeneration, float] | None:
        """Return content and its conservative monotonic deadline."""
        ...

    async def put(self, key: str, value: CachedGeneration) -> bool:
        """Publish a reusable generation."""
        ...
