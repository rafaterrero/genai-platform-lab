"""Validate V2 integration and V1 compatibility."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from genai_platform.application.single_flight import (
    SingleFlightCapacityError,
    SingleFlightClosedError,
)
from genai_platform.config import Settings
from genai_platform.main import create_app

PATH = "/v2/descriptions/generate"

PAYLOAD = {
    "product_id": "SKU-A",
    "name": "Sterling Silver Bracelet",
    "category": "jewellery",
    "attributes": {"material": "silver"},
}


@pytest.fixture
def environment(monkeypatch):
    engine = Mock()
    engine.dispose = AsyncMock()

    generations = SimpleNamespace(
        health=AsyncMock(return_value=True),
        save=AsyncMock(),
    )
    deliveries = SimpleNamespace(
        health=AsyncMock(return_value=True),
        save=AsyncMock(),
    )

    monkeypatch.setattr(
        "genai_platform.main.create_database_engine",
        Mock(return_value=engine),
    )
    monkeypatch.setattr(
        "genai_platform.main.SQLAlchemyGenerationRepository",
        Mock(return_value=generations),
    )
    monkeypatch.setattr(
        "genai_platform.main.SQLAlchemyGenerationDeliveryRepository",
        Mock(return_value=deliveries),
    )

    calls = []

    def handler(request):
        if request.url.path == "/health":
            return httpx.Response(200)

        calls.append(request)
        return httpx.Response(
            200,
            json={
                "model": "retail-description-model",
                "choices": [
                    {
                        "message": {"content": "Generated description."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 277,
                    "completion_tokens": 34,
                },
            },
        )

    def make_client(settings):
        return httpx.AsyncClient(
            base_url="http://localhost",
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr(
        "genai_platform.main.create_inference_client",
        make_client,
    )

    return SimpleNamespace(
        engine=engine,
        generations=generations,
        deliveries=deliveries,
        calls=calls,
    )


def app_with(**overrides):
    options = {
        "v2_enabled": True,
        "l1_cache_enabled": True,
        "cache_deployment_reuse_authorized": True,
        "cache_authorization_scope": "laboratory",
        "cache_persistence_namespace": "database-v1",
        "inference_model_revision": "revision-v1",
        "inference_deployment_version": "deployment-v1",
        "persistence_enabled": True,
    }

    options.update(overrides)

    return create_app(Settings(_env_file=None, **options))


def test_v2_disabled_by_default(environment):
    app = create_app(Settings(_env_file=None))

    with TestClient(app) as client:
        assert client.post(PATH, json=PAYLOAD).status_code == 404
        assert PATH not in client.get("/openapi.json").json()["paths"]


def test_v2_and_v1_end_to_end(environment):
    app = app_with()

    with TestClient(app) as client:
        assert client.get("/health/ready").status_code == 200

        first = client.post(PATH, json=PAYLOAD)
        second = client.post(
            PATH,
            json={**PAYLOAD, "product_id": "SKU-B"},
        )

        assert first.status_code == second.status_code == 200
        a, b = first.json(), second.json()

        assert a["metadata"]["cache_status"] == "MISS"
        assert b["metadata"]["cache_status"] == "L1_HIT"
        assert a["generation_id"] == b["generation_id"]
        assert a["delivery_id"] != b["delivery_id"]
        assert b["product_id"] == "SKU-B"
        assert len(environment.calls) == 1

        legacy = client.post(
            "/v1/descriptions/generate",
            json=PAYLOAD,
        )

        assert legacy.status_code == 200
        assert legacy.json()["metadata"]["cache_status"] == "DISABLED"
        assert "delivery_id" not in legacy.json()
        assert len(environment.calls) == 2

        assert environment.generations.save.await_count == 2
        assert environment.deliveries.save.await_count == 2

        provider = app.state.inference_provider
        cache = app.state.generation_cache

        assert cache.statistics().entries == 1

    assert cache.statistics().entries == 0
    assert provider._client.is_closed
    assert app.state.single_flight.active_keys == 0
    environment.engine.dispose.assert_awaited_once()


@pytest.mark.parametrize(
    "overrides",
    [
        {"l1_cache_enabled": False},
        {"cache_authorization_scope": None},
        {"cache_persistence_namespace": None},
    ],
)
def test_cache_configuration_bypass(environment, overrides):
    with TestClient(app_with(**overrides)) as client:
        response = client.post(PATH, json=PAYLOAD)

    assert response.status_code == 200
    assert response.json()["metadata"]["cache_status"] == "DISABLED"


def test_v2_without_database(environment):
    with TestClient(app_with(persistence_enabled=False)) as client:
        assert client.get("/health/ready").status_code == 200

        first = client.post(PATH, json=PAYLOAD)
        second = client.post(PATH, json=PAYLOAD)

        assert first.status_code == second.status_code == 200
        assert second.json()["metadata"]["cache_status"] == "L1_HIT"

    environment.generations.save.assert_not_awaited()
    environment.deliveries.save.assert_not_awaited()


@pytest.mark.parametrize(
    ("generation_ready", "delivery_ready", "status"),
    [(True, False, 503), (False, True, 503), (True, True, 200)],
)
def test_v2_readiness(environment, generation_ready, delivery_ready, status):
    environment.generations.health.return_value = generation_ready
    environment.deliveries.health.return_value = delivery_ready

    with TestClient(app_with()) as client:
        assert client.get("/health/ready").status_code == status
        assert client.get("/health/live").status_code == 200

    if not generation_ready:
        environment.deliveries.health.assert_not_awaited()


def test_invalid_product_id(environment):
    with TestClient(app_with()) as client:
        response = client.post(
            PATH,
            json={**PAYLOAD, "product_id": "SKU\x00INVALID"},
        )

    assert response.status_code == 422
    assert not environment.calls


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (SingleFlightCapacityError, "GENERATION_OVERLOADED"),
        (SingleFlightClosedError, "GENERATION_UNAVAILABLE"),
    ],
)
def test_coordination_error_mapping(environment, error, code):
    app = app_with()

    with TestClient(app) as client:
        app.state.generation_service_v2.generate = AsyncMock(
            side_effect=error("Synthetic internal detail")
        )
        response = client.post(PATH, json=PAYLOAD)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == code
    assert "Synthetic internal detail" not in response.text


@pytest.mark.parametrize(
    ("v2_enabled", "l1_cache_enabled"),
    [(False, True), (True, False)],
)
def test_l2_requires_l1_and_v2(v2_enabled, l1_cache_enabled):
    with pytest.raises(ValueError, match="L2 requires"):
        create_app(
            Settings(
                _env_file=None,
                l2_cache_enabled=True,
                v2_enabled=v2_enabled,
                l1_cache_enabled=l1_cache_enabled,
            )
        )


def test_l2_optional_dependency_lifecycle(environment, monkeypatch):
    shared = AsyncMock()
    shared.get.return_value = None

    monkeypatch.setattr(
        "genai_platform.main.create_redis_cache",
        Mock(return_value=shared),
    )

    app = app_with(l2_cache_enabled=True)

    with TestClient(app) as client:
        response = client.post(PATH, json=PAYLOAD)

        assert response.status_code == 200
        assert response.json()["metadata"]["cache_status"] == "MISS"

        shared.put.assert_awaited_once()
        shared.close.assert_not_awaited()

    shared.close.assert_awaited_once()


def test_distributed_requires_l2():
    with pytest.raises(ValueError, match="requires L2"):
        create_app(
            Settings(
                _env_file=None,
                distributed_single_flight_enabled=True,
            )
        )


def test_distributed_coordination_lifecycle(environment, monkeypatch):
    shared = AsyncMock()
    shared.get.return_value = None
    shared.try_acquire.return_value = True

    monkeypatch.setattr(
        "genai_platform.main.create_redis_cache",
        Mock(return_value=shared),
    )

    app = app_with(
        l2_cache_enabled=True,
        distributed_single_flight_enabled=True,
    )

    with TestClient(app) as client:
        response = client.post(PATH, json=PAYLOAD)

        assert response.status_code == 200
        assert response.json()["metadata"]["cache_status"] == "MISS"

        shared.try_acquire.assert_awaited_once()
        shared.release.assert_awaited_once()
        shared.put.assert_awaited_once()

        assert len(environment.calls) == 1
        environment.generations.save.assert_awaited_once()
        environment.deliveries.save.assert_awaited_once()

    shared.close.assert_awaited_once()


def test_metrics_disabled(environment):
    with TestClient(app_with()) as client:
        assert client.get("/metrics").status_code == 404


def test_application_metrics(environment):
    from genai_platform.domain.exceptions import PersistenceError

    app = app_with(metrics_enabled=True)

    with TestClient(app) as client:
        first = client.post(PATH, json=PAYLOAD)
        second = client.post(PATH, json=PAYLOAD)

        assert first.status_code == second.status_code == 200
        assert first.json()["metadata"]["cache_status"] == "MISS"
        assert second.json()["metadata"]["cache_status"] == "L1_HIT"

        legacy = client.post("/v1/descriptions/generate", json=PAYLOAD)
        assert legacy.status_code == 200

        invalid = client.post(PATH, json={})
        assert invalid.status_code == 422

        environment.generations.save.side_effect = PersistenceError

        failed = client.post(
            PATH,
            json={**PAYLOAD, "name": "Different synthetic product"},
        )
        assert failed.status_code == 500

        scrape = client.get("/metrics")
        assert scrape.status_code == 200
        assert "genai_http_requests_total" in scrape.text
        assert "process_resident_memory_bytes" in scrape.text
        assert PAYLOAD["name"] not in scrape.text
        assert PAYLOAD["product_id"] not in scrape.text

        registry = app.state.telemetry.registry

        def value(name, **labels):
            return registry.get_sample_value(name, labels)

        assert value("genai_http_requests_total", version="v2", status="200") == 2

        assert value("genai_http_requests_total", version="v2", status="422") == 1

        assert value("genai_http_requests_total", version="v2", status="500") == 1

        assert (
            value(
                "genai_generation_responses_total",
                version="v2",
                cache_status="MISS",
            )
            == 1
        )

        assert (
            value(
                "genai_generation_responses_total",
                version="v2",
                cache_status="L1_HIT",
            )
            == 1
        )

        assert (
            value(
                "genai_generation_responses_total",
                version="v1",
                cache_status="DISABLED",
            )
            == 1
        )

        assert (
            value(
                "genai_inference_attempts_total",
                provider="vllm",
                outcome="completed",
            )
            == 3
        )

        assert (
            value(
                "genai_inference_tokens_total",
                provider="vllm",
                direction="input",
            )
            == 831
        )

        assert (
            value(
                "genai_inference_tokens_total",
                provider="vllm",
                direction="output",
            )
            == 102
        )

        assert value("genai_http_inflight", version="v2") == 0

        assert (
            value(
                "genai_http_request_duration_seconds_count",
                version="v2",
            )
            == 4
        )

        assert len(environment.calls) == 3


def test_application_tracing(environment, monkeypatch):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
    from opentelemetry.trace import StatusCode

    from genai_platform.domain.exceptions import PersistenceError

    exporter = InMemorySpanExporter()
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    monkeypatch.setattr(
        "genai_platform.main.create_trace_provider",
        lambda endpoint, sample_rate: provider,
    )

    app = app_with(tracing_enabled=True, metrics_enabled=False)

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/metrics").status_code == 404

        first = client.post(PATH, json=PAYLOAD)
        second = client.post(PATH, json=PAYLOAD)

        assert first.status_code == second.status_code == 200

        assert client.post(PATH, json={}).status_code == 422

        environment.generations.save.side_effect = PersistenceError

        failed = client.post(
            PATH,
            json={**PAYLOAD, "name": "Synthetic tracing failure"},
        )

        assert failed.status_code == 500

        spans = exporter.get_finished_spans()
        roots = [s for s in spans if s.name == "generation.request"]
        inferences = [s for s in spans if s.name == "inference.execute"]

        assert len(roots) == 4
        assert len(inferences) == 2

        assert sorted(s.attributes["http.response.status_code"] for s in roots) == [
            200,
            200,
            422,
            500,
        ]

        assert all(
            s.status.status_code == StatusCode.ERROR
            for s in roots
            if s.attributes["http.response.status_code"] == 500
        )

        root_ids = {s.context.trace_id for s in roots}

        assert all(s.context.trace_id in root_ids for s in inferences)
        assert all(not s.events for s in spans)
        assert PAYLOAD["name"] not in str(spans)
        assert PAYLOAD["product_id"] not in str(spans)
