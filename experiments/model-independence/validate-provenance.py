"""Validate live model provenance and fingerprint repeatability."""

import asyncio
import json
import urllib.request

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)


async def main():
    settings = Settings()
    profile = settings.model_profile()
    identity = profile.identity

    url = str(settings.inference_base_url).rstrip("/")
    url += "/v1/models"

    with urllib.request.urlopen(url, timeout=10) as response:
        models = json.load(response)["data"]

    matches = [model for model in models if model.get("id") == identity.serving_id]

    assert len(matches) == 1

    reported = matches[0]

    assert reported["root"] == identity.model_id
    assert reported["max_model_len"] == (profile.capabilities.max_context_tokens)

    builder = ProductDescriptionPromptBuilder(policy=profile.policy)

    product = ProductDescriptionRequest(
        product_id="SKU-000123",
        name="Sterling Silver Bracelet",
        category="jewellery",
        attributes={
            "material": "sterling silver",
            "colour": "silver",
            "length_cm": 19,
            "style": "minimalist",
        },
        language="en-GB",
        tone="elegant",
        max_words=80,
    )

    request = builder.build(product)

    async with create_inference_client(settings) as client:
        provider = create_inference_provider(client, settings)

        first = await provider.generate(request)
        second = await provider.generate(request)

    for result in (first, second):
        assert result.outcome is CompletionOutcome.COMPLETED
        assert result.provenance.configured == identity
        assert result.provenance.reported_model == identity.serving_id

        assert result.generation_fingerprint
        assert len(result.generation_fingerprint) == 64

        int(result.generation_fingerprint, 16)

    assert first.generation_fingerprint == second.generation_fingerprint

    print(
        json.dumps(
            {
                "provider": identity.provider,
                "profile": identity.profile_id,
                "configured_model": identity.model_id,
                "reported_root": reported["root"],
                "serving_id": identity.serving_id,
                "reported_model": first.provenance.reported_model,
                "configured_revision": identity.configured_revision,
                "verified_revision": first.provenance.verified_revision,
                "deployment_version": identity.deployment_version,
                "context_limit": reported["max_model_len"],
                "completion_outcome": first.outcome.value,
                "prompt_version": request.prompt_version,
                "policy_version": request.policy_version,
                "prompt_builder_version": request.prompt_builder_version,
                "generation_fingerprint": first.generation_fingerprint,
                "fingerprint_repeatability": True,
                "input_tokens": first.input_tokens,
                "output_tokens": first.output_tokens,
                "status": "PASS",
            },
            indent=2,
        )
    )


asyncio.run(main())
