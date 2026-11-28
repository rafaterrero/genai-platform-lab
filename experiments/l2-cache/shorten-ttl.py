"""Shorten the TTL of a single synthetic experiment entry."""

import asyncio
import json
import sys

from genai_platform.api.schemas_v2 import ProductDescriptionRequestV2
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.domain.cache_identity import CacheContext, build_cache_key
from genai_platform.infrastructure.caching.redis_cache import (
    create_redis_cache,
    redis_key,
)
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)


async def main():
    config = Settings()
    payload = ProductDescriptionRequestV2(**json.load(sys.stdin))
    builder = ProductDescriptionPromptBuilder(policy=config.model_profile().policy)

    async with create_inference_client(config) as client:
        provider = create_inference_provider(client, config)
        prepared = provider.prepare(builder.build(payload))

    key = build_cache_key(
        prepared,
        context=CacheContext(
            authorization_scope=config.cache_authorization_scope,
            persistence_enabled=config.persistence_enabled,
            persistence_namespace=config.cache_persistence_namespace,
        ),
        deployment_reuse_authorized=True,
    )

    assert key is not None

    cache = create_redis_cache(config)

    try:
        storage_key = redis_key(key)
        raw = await cache._client.get(storage_key)

        assert raw is not None
        assert await cache._client.set(storage_key, raw, px=5000)
        assert 0 < await cache._client.pttl(storage_key) <= 5000
    finally:
        await cache.close()

    print("SYNTHETIC ENTRY TTL: 5000 ms")


if __name__ == "__main__":
    asyncio.run(main())
