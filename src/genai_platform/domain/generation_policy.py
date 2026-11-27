"""Provider-independent generation policy."""

import hashlib
import json
from dataclasses import asdict, dataclass

from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
)

DEFAULT_MAX_OUTPUT_TOKENS = 512
POLICY_SCHEMA_VERSION = "1"


@dataclass(frozen=True, slots=True)
class GenerationPolicy:
    """Immutable and versioned generation parameters."""

    version: str = "1.0.0"
    temperature: float = 0.0
    max_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    seed: int | None = 42

    def __post_init__(self) -> None:
        if (
            not isinstance(self.version, str)
            or not self.version
            or self.version != self.version.strip()
        ):
            raise ValueError("Invalid generation policy version")

        if (
            isinstance(self.temperature, bool)
            or not isinstance(self.temperature, (int, float))
            or not 0 <= self.temperature <= 2
        ):
            raise ValueError("Temperature must be between 0 and 2")

        if (
            isinstance(self.max_tokens, bool)
            or not isinstance(self.max_tokens, int)
            or self.max_tokens < 1
        ):
            raise ValueError("Max tokens must be a positive integer")

        if self.seed is not None and (
            isinstance(self.seed, bool) or not isinstance(self.seed, int)
        ):
            raise ValueError("Seed must be an integer")

        # Normalize equivalent numeric representations.
        object.__setattr__(
            self,
            "temperature",
            float(self.temperature) or 0.0,
        )

    @property
    def fingerprint(self) -> str:
        """Return a deterministic policy fingerprint."""

        payload = {
            "schema_version": POLICY_SCHEMA_VERSION,
            "policy": asdict(self),
        }

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def build_request(
        self,
        messages: tuple[InferenceMessage, ...],
        *,
        prompt_version: str | None = None,
        prompt_fingerprint: str | None = None,
        prompt_builder_version: str | None = None,
    ) -> InferenceRequest:
        """Apply generation policy to prepared messages."""

        return InferenceRequest(
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            seed=self.seed,
            policy_version=self.version,
            prompt_version=prompt_version,
            prompt_fingerprint=prompt_fingerprint,
            prompt_builder_version=prompt_builder_version,
        )
