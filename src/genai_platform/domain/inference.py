"""Provider-independent inference contracts."""

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True, slots=True)
class InferenceMessage:
    """A message submitted to an inference provider."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class InferenceRequest:
    """Provider-independent generation request."""

    messages: tuple[InferenceMessage, ...]
    temperature: float = 0.0
    max_tokens: int = 512
    seed: int | None = 42


@dataclass(frozen=True, slots=True)
class InferenceResult:
    """Normalized result returned by an inference provider."""

    content: str
    model: str
    finish_reason: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float


class InferenceProvider(Protocol):
    """Contract implemented by inference adapters."""

    async def generate(
        self,
        request: InferenceRequest,
    ) -> InferenceResult:
        """Generate content from a validated request."""
        ...

    async def health(self) -> bool:
        """Check whether the inference provider is available."""
        ...
