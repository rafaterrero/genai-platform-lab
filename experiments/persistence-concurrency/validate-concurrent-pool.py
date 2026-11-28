"""Measure request-scoped database ownership under concurrent inference."""

import asyncio
import json
import math
import statistics
import time
from contextvars import ContextVar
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

CONCURRENCY = 16
WARMUP = 32
REQUESTS = 128

request_context = ContextVar("request_context", default=None)


def distribution(values):
    ordered = sorted(values)

    def percentile(p):
        return ordered[math.ceil(len(ordered) * p / 100) - 1]

    return {
        "min": min(ordered),
        "mean": statistics.mean(ordered),
        "p50": percentile(50),
        "p95": percentile(95),
        "p99": percentile(99),
        "max": max(ordered),
    }


async def main():
    settings = Settings()

    assert settings.persistence_enabled
    assert settings.db_pool_size == 5
    assert settings.db_max_overflow == 2

    engine = create_database_engine(settings)

    started = time.perf_counter()

    records = {}
    owners = {}
    inflight = set()
    inference_active = set()
    violations = []
    timeline = []

    peak_connections = {"warmup": 0, "measured": 0}
    peak_requests = {"warmup": 0, "measured": 0}

    def now():
        return (time.perf_counter() - started) * 1000

    def checkout(dbapi_connection, connection_record, proxy):
        request_id = request_context.get()
        connection_id = id(connection_record)

        if request_id not in records:
            violations.append("Checkout without request context")
            return

        row = records[request_id]

        if connection_id in owners:
            violations.append("Connection already owned")

        if request_id in inference_active:
            violations.append("Checkout during own inference")

        if row.get("checkout_ms") is not None:
            violations.append("Repeated checkout for one request")

        owners[connection_id] = request_id
        row["checkout_ms"] = now()

        phase = row["phase"]

        peak_connections[phase] = max(peak_connections[phase], len(owners))

        timeline.append(
            {
                "event": "checkout",
                "request_id": request_id,
                "elapsed_ms": row["checkout_ms"],
                "active_owners": len(owners),
                "other_inferences_active": len(inference_active - {request_id}),
            }
        )

    def checkin(dbapi_connection, connection_record):
        connection_id = id(connection_record)
        request_id = owners.pop(connection_id, None)

        if request_id is None:
            violations.append("Checkin without recorded owner")
            return

        row = records[request_id]
        row["checkin_ms"] = now()

        timeline.append(
            {
                "event": "checkin",
                "request_id": request_id,
                "elapsed_ms": row["checkin_ms"],
                "active_owners": len(owners),
            }
        )

    event.listen(engine.sync_engine, "checkout", checkout)
    event.listen(engine.sync_engine, "checkin", checkin)

    repository = SQLAlchemyGenerationRepository(engine)

    class ObservedRepository:
        async def health(self):
            return await repository.health()

        async def save(self, record):
            request_id = request_context.get()
            row = records[request_id]

            assert request_id not in inference_active
            assert request_id not in owners.values()

            row["save_start_ms"] = now()

            await repository.save(record)

            row["save_end_ms"] = now()

            assert request_id not in owners.values()

    try:
        async with create_inference_client(settings) as client:
            provider = create_inference_provider(client, settings)

            class ObservedProvider:
                async def health(self):
                    return await provider.health()

                async def generate(self, request):
                    request_id = request_context.get()
                    row = records[request_id]

                    assert request_id not in owners.values()

                    inference_active.add(request_id)
                    row["inference_start_ms"] = now()

                    try:
                        result = await provider.generate(request)
                    finally:
                        row["inference_end_ms"] = now()
                        inference_active.remove(request_id)

                    assert request_id not in owners.values()

                    return result

            service = GenerationService(
                provider=ObservedProvider(),
                prompt_builder=ProductDescriptionPromptBuilder(
                    policy=settings.model_profile().policy
                ),
                timeout_seconds=settings.generation_timeout_seconds,
                repository=ObservedRepository(),
                persistence_timeout_seconds=(settings.persistence_timeout_seconds),
            )

            async def run_phase(phase, count):
                semaphore = asyncio.Semaphore(CONCURRENCY)

                async def generate(index):
                    async with semaphore:
                        request_id = f"pool-{uuid4().hex}"

                        row = {
                            "phase": phase,
                            "index": index,
                            "product_id": request_id,
                            "success": False,
                            "checkout_ms": None,
                            "checkin_ms": None,
                        }

                        records[request_id] = row
                        token = request_context.set(request_id)

                        inflight.add(request_id)

                        peak_requests[phase] = max(peak_requests[phase], len(inflight))

                        try:
                            payload = ProductDescriptionRequest(
                                product_id=request_id,
                                name="Sterling Silver Bracelet",
                                category="jewellery",
                                attributes={
                                    "material": "silver",
                                    "length_cm": 19,
                                },
                                language="en-GB",
                                tone="elegant",
                                max_words=80,
                            )

                            response = await service.generate(payload)

                            row["complete_ms"] = now()
                            row["generation_id"] = str(response.generation_id)

                            assert response.product_id == request_id
                            assert response.description

                            row["success"] = True

                            assert (
                                row["inference_start_ms"]
                                <= row["inference_end_ms"]
                                <= row["save_start_ms"]
                                <= row["checkout_ms"]
                                <= row["checkin_ms"]
                                <= row["save_end_ms"]
                                <= row["complete_ms"]
                            )

                            assert request_id not in owners.values()

                        finally:
                            inflight.remove(request_id)
                            request_context.reset(token)

                async with asyncio.TaskGroup() as group:
                    for index in range(count):
                        group.create_task(generate(index))

                assert not owners
                assert not inference_active
                assert not inflight
                assert engine.pool.checkedout() == 0

            await run_phase("warmup", WARMUP)

            await asyncio.sleep(2)

            await run_phase("measured", REQUESTS)

        assert not violations, violations

        assert len(records) == WARMUP + REQUESTS

        assert all(row["success"] for row in records.values())

        assert (
            len({row["generation_id"] for row in records.values()}) == WARMUP + REQUESTS
        )

        assert len(timeline) == 2 * (WARMUP + REQUESTS)

        assert peak_requests["measured"] == CONCURRENCY

        assert 1 <= peak_connections["measured"] <= 7
        assert peak_connections["warmup"] <= 7

        measured = [row for row in records.values() if row["phase"] == "measured"]

        summary = {
            "concurrency": CONCURRENCY,
            "warmup_requests": WARMUP,
            "measured_requests": REQUESTS,
            "peak_inflight_requests": peak_requests,
            "peak_connection_owners": peak_connections,
            "connection_capacity": 7,
            "ownership_violations": len(violations),
            "pool_checkouts": len(timeline) // 2,
            "inference_ms": distribution(
                [
                    row["inference_end_ms"] - row["inference_start_ms"]
                    for row in measured
                ]
            ),
            "repository_save_ms": distribution(
                [row["save_end_ms"] - row["save_start_ms"] for row in measured]
            ),
            "pre_checkout_ms": distribution(
                [row["checkout_ms"] - row["save_start_ms"] for row in measured]
            ),
            "connection_ownership_ms": distribution(
                [row["checkin_ms"] - row["checkout_ms"] for row in measured]
            ),
            "checkouts_with_other_inferences_active": sum(
                item["event"] == "checkout" and item["other_inferences_active"] > 0
                for item in timeline
            ),
        }

    finally:
        await engine.dispose()

    assert engine.pool.checkedout() == 0
    assert engine.pool.checkedin() == 0

    summary["engine_disposed"] = True
    summary["validation"] = "PASS"

    print(
        json.dumps(
            {
                "summary": summary,
                "requests": list(records.values()),
                "pool_events": timeline,
            },
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
