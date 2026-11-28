"""Immutable preparation of effective inference operations."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol, Self, runtime_checkable

from genai_platform.domain.generation_identity import (
    build_generation_fingerprint,
)
from genai_platform.domain.inference import (
    InferenceProvider,
    InferenceRequest,
    InferenceResult,
)
from genai_platform.domain.model_identity import ModelIdentity


@dataclass(frozen=True, slots=True)
class PreparedInference:
    """Immutable snapshot of an effective inference operation."""

    identity: ModelIdentity
    request: InferenceRequest = field(repr=False)
    adapter_version: str
    payload_json: str = field(repr=False)
    owner: object = field(repr=False)
    generation_fingerprint: str = field(init=False)

    def __post_init__(self) -> None:
        fingerprint = build_generation_fingerprint(
            self.identity,
            self.request,
            adapter_version=self.adapter_version,
            effective_payload=self.effective_payload(),
        )

        object.__setattr__(
            self,
            "generation_fingerprint",
            fingerprint,
        )

    @classmethod
    def from_payload(
        cls,
        *,
        identity: ModelIdentity,
        request: InferenceRequest,
        adapter_version: str,
        effective_payload: Mapping[str, object],
        owner: object,
    ) -> Self:
        """Capture an independent immutable payload snapshot."""

        return cls(
            identity=identity,
            request=request,
            adapter_version=adapter_version,
            payload_json=json.dumps(
                dict(effective_payload),
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ),
            owner=owner,
        )

    def effective_payload(self) -> dict[str, object]:
        """Return an independent copy of the captured payload."""

        payload = json.loads(self.payload_json)

        if not isinstance(payload, dict):
            raise ValueError("Prepared payload must be a JSON object")

        return payload


@runtime_checkable
class PreparedInferenceProvider(InferenceProvider, Protocol):
    """Optional capability of cache-compatible inference adapters."""

    def prepare(
        self,
        request: InferenceRequest,
    ) -> PreparedInference:
        """Prepare an inference operation without network access."""
        ...

    async def execute(
        self,
        prepared: PreparedInference,
    ) -> InferenceResult:
        """Execute a previously prepared inference operation."""
        ...
