"""Composition of model identity, capabilities and generation policy."""

from dataclasses import dataclass

from genai_platform.domain.generation_policy import GenerationPolicy
from genai_platform.domain.model_capabilities import ModelCapabilities
from genai_platform.domain.model_identity import ModelIdentity


@dataclass(frozen=True, slots=True)
class ModelProfile:
    """Immutable configuration of an inference target."""

    identity: ModelIdentity
    capabilities: ModelCapabilities
    policy: GenerationPolicy

    def __post_init__(self) -> None:
        """Reject incompatible generation policies."""

        self.capabilities.validate_request(self.policy.build_request(()))
