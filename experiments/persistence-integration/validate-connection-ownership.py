"""Validate database connection ownership during real inference."""

import asyncio
import time
from uuid import uuid4

from sqlalchemy import event

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.generation_service import GenerationService
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)
from genai_platform.infrastructure.persistence.database import (
    create_database_engine,
)
from genai_platform.infrastructure.persistence.repository import (
    SQLAlchemyGenerationRepository,
)


async def main():
    settings = Settings()

    assert settings.persistence_enabled

    engine = create_database_engine(settings)

    events = []
    timestamps = {}
    started = time.perf_counter()

    def record_event(name):
        elapsed = (time.perf_counter() - started) * 1000
        events.append(name)
        timestamps[name] = elapsed
        print(f"{elapsed:10.3f} ms | {name}")

    def checkout(*args):
        record_event("database:checkout")

    def checkin(*args):
        record_event("database:checkin")

    event.listen(engine.sync_engine, "checkout", checkout)
    event.listen(engine.sync_engine, "checkin", checkin)

    try:
        assert engine.pool.checkedout() == 0

        repository = SQLAlchemyGenerationRepository(engine)

        async with create_inference_client(settings) as client:
            provider = create_inference_provider(client, settings)

            class ObservedProvider:
                """Observe connection ownership around real inference."""

                async def health(self):
                    return await provider.health()

                async def generate(self, request):
                    assert engine.pool.checkedout() == 0

                    record_event("inference:start")

                    result = await provider.generate(request)

                    assert engine.pool.checkedout() == 0

                    record_event("inference:end")

                    return result

            service = GenerationService(
                provider=ObservedProvider(),
                prompt_builder=ProductDescriptionPromptBuilder(
                    policy=settings.model_profile().policy
                ),
                timeout_seconds=settings.generation_timeout_seconds,
                repository=repository,
                persistence_timeout_seconds=(settings.persistence_timeout_seconds),
            )

            payload = ProductDescriptionRequest(
                product_id=f"ownership-{uuid4().hex}",
                name="Sterling Silver Bracelet",
                category="jewellery",
                attributes={"material": "silver"},
                language="en-GB",
                tone="elegant",
                max_words=80,
            )

            response = await service.generate(payload)

            record_event("generation:complete")

            assert events == [
                "inference:start",
                "inference:end",
                "database:checkout",
                "database:checkin",
                "generation:complete",
            ], events

            assert engine.pool.checkedout() == 0

            inference_ms = timestamps["inference:end"] - timestamps["inference:start"]

            connection_held_ms = (
                timestamps["database:checkin"] - timestamps["database:checkout"]
            )

            print()
            print("=== TIMING SUMMARY ===")
            print(f"Inference duration: {inference_ms:.3f} ms")
            print(f"Database connection held: {connection_held_ms:.3f} ms")
            print("Generation UUID:", response.generation_id)

            print("REAL INFERENCE: PASS")
            print("NO CONNECTION HELD DURING INFERENCE: PASS")
            print("DATABASE ACQUISITION AFTER INFERENCE: PASS")
            print("CONNECTION RELEASE BEFORE RESPONSE: PASS")

    finally:
        await engine.dispose()

    assert engine.pool.checkedout() == 0
    assert engine.pool.checkedin() == 0

    print("ENGINE DISPOSAL: PASS")
    print("CONNECTION OWNERSHIP VALIDATION: PASS")


if __name__ == "__main__":
    asyncio.run(main())
