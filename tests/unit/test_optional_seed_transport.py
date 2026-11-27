"""Validate optional seed serialization at the transport boundary."""

import json

import httpx
import pytest

from genai_platform.config import Settings
from genai_platform.domain.generation_policy import GenerationPolicy
from genai_platform.domain.inference import InferenceMessage
from genai_platform.infrastructure.inference.vllm import VLLMProvider


@pytest.mark.parametrize("seed", [None, 42, 0])
async def test_seed_serialization(seed):
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))

        return httpx.Response(
            200,
            json={
                "model": "retail-description-model",
                "choices": [
                    {
                        "message": {"content": "Generated description"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://localhost:18000",
    ) as client:
        provider = VLLMProvider(client, Settings())

        request = GenerationPolicy(seed=seed).build_request(
            (InferenceMessage(role="user", content="Generate text"),)
        )

        await provider.generate(request)

    if seed is None:
        assert "seed" not in captured
    else:
        assert captured["seed"] == seed
