"""Provider-independent inference contracts."""

from dataclasses import dataclass
from typing import Literal, Protocol

from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.model_identity import ModelProvenance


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
    policy_version: str | None = None
    prompt_version: str | None = None
    prompt_fingerprint: str | None = None
    prompt_builder_version: str | None = None


@dataclass(frozen=True, slots=True)
class InferenceResult:
    """Normalized result returned by an inference provider."""

    content: str
    provenance: ModelProvenance
    outcome: CompletionOutcome
    finish_reason: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    generation_fingerprint: str | None = None

    @property
    def model(self) -> str:
        """Return the configured model identifier."""
        return self.provenance.configured.model_id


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
