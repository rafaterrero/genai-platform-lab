"""Configuration-driven inference provider construction."""

import httpx

from genai_platform.config import Settings
from genai_platform.domain.inference import InferenceProvider
from genai_platform.infrastructure.inference.ollama import OllamaProvider
from genai_platform.infrastructure.inference.vllm import VLLMProvider


def create_inference_provider(
    client: httpx.AsyncClient,
    settings: Settings,
) -> InferenceProvider:
    """Create the configured inference adapter."""

    profile = settings.model_profile()

    if profile.identity.provider == "vllm":
        return VLLMProvider(client, settings)

    if profile.identity.provider == "ollama":
        return OllamaProvider(client, settings)

    raise ValueError("Unsupported inference provider")
