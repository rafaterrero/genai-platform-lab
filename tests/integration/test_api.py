"""Integration tests for the FastAPI application."""

import asyncio
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from genai_platform.config import Settings
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationError,
    GenerationOutputError,
    GenerationTimeoutError,
    InferenceError,
    InferenceRateLimitError,
    InferenceRequestError,
    InferenceResponseError,
    InferenceTimeoutError,
    InferenceUnavailableError,
    PersistenceCommitUnknownError,
    PersistenceError,
    PersistenceTimeoutError,
    PersistenceUnavailableError,
)
from genai_platform.domain.inference import (
    InferenceRequest,
    InferenceResult,
)
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)
from genai_platform.main import create_app


class FakeProvider:
    """Synthetic provider for API integration tests."""

    def __init__(self, healthy=True, error=None):
        self.healthy = healthy
        self.error = error
        self.calls = 0

    async def health(self) -> bool:
        return self.healthy

    async def generate(
        self,
        request: InferenceRequest,
    ) -> InferenceResult:
        self.calls += 1

        if self.error:
            raise self.error

        return InferenceResult(
            content="An elegant sterling silver bracelet.",
            provenance=ModelProvenance(
                configured=ModelIdentity(
                    provider="test-provider",
                    profile_id="test-profile",
                    model_id="synthetic-test-model",
                    serving_id="synthetic-test-model",
                ),
                reported_model="synthetic-test-model",
            ),
            finish_reason="stop",
            outcome=CompletionOutcome.COMPLETED,
            input_tokens=100,
            output_tokens=12,
            latency_ms=500.0,
            generation_fingerprint="a" * 64,
        )


@pytest.fixture
def payload():
    return {
        "product_id": "SKU-000123",
        "name": "Sterling Silver Bracelet",
        "category": "jewellery",
        "attributes": {
            "material": "sterling silver",
            "length_cm": 19,
        },
        "language": "en-GB",
        "tone": "elegant",
        "max_words": 80,
    }


def build_app(provider):
    return create_app(
        settings=Settings(_env_file=None),
        provider=provider,
    )


def test_liveness():
    with TestClient(build_app(FakeProvider())) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness():
    with TestClient(build_app(FakeProvider())) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_unavailable():
    provider = FakeProvider(healthy=False)

    with TestClient(build_app(provider)) as client:
        response = client.get("/health/ready")
        live_response = client.get("/health/live")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert live_response.status_code == 200


def test_successful_generation(payload):
    provider = FakeProvider()

    with TestClient(build_app(provider)) as client:
        response = client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

    assert response.status_code == 200

    body = response.json()

    assert UUID(body["generation_id"])
    assert body["product_id"] == payload["product_id"]
    assert body["description"] == ("An elegant sterling silver bracelet.")
    assert body["metadata"]["cache_status"] == "DISABLED"
    assert provider.calls == 1


def test_invalid_request(payload):
    provider = FakeProvider()
    payload["max_words"] = -1

    with TestClient(build_app(provider)) as client:
        response = client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == ("VALIDATION_ERROR")
    assert provider.calls == 0


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (
            InferenceTimeoutError,
            504,
            "INFERENCE_TIMEOUT",
        ),
        (
            InferenceRateLimitError,
            503,
            "INFERENCE_RATE_LIMITED",
        ),
        (
            InferenceUnavailableError,
            503,
            "INFERENCE_UNAVAILABLE",
        ),
        (
            InferenceRequestError,
            502,
            "INFERENCE_REQUEST_FAILED",
        ),
        (
            InferenceResponseError,
            502,
            "INVALID_INFERENCE_RESPONSE",
        ),
        (
            InferenceError,
            502,
            "INFERENCE_ERROR",
        ),
        (
            GenerationTimeoutError,
            504,
            "GENERATION_TIMEOUT",
        ),
        (
            GenerationOutputError,
            502,
            "INVALID_GENERATED_CONTENT",
        ),
        (
            GenerationError,
            500,
            "GENERATION_ERROR",
        ),
    ],
)
def test_error_mapping(payload, error, status, code):
    provider = FakeProvider(error=error("Synthetic private error detail"))

    with TestClient(build_app(provider)) as client:
        response = client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "Synthetic private error detail" not in response.text


def test_openapi_contract():
    with TestClient(build_app(FakeProvider())) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/v1/descriptions/generate" in paths


def test_default_application_lifecycle():
    app = create_app(settings=Settings(_env_file=None))

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200

        provider = app.state.inference_provider

        assert provider is not None
        assert provider._client.is_closed is False

    assert provider._client.is_closed is True


@pytest.fixture
def persistence_dependencies(monkeypatch):
    engine = Mock()
    engine.dispose = AsyncMock()

    repository = Mock()
    repository.health = AsyncMock(return_value=True)
    repository.save = AsyncMock()

    engine_factory = Mock(return_value=engine)
    repository_factory = Mock(return_value=repository)

    monkeypatch.setattr(
        "genai_platform.main.create_database_engine",
        engine_factory,
    )

    monkeypatch.setattr(
        "genai_platform.main.SQLAlchemyGenerationRepository",
        repository_factory,
    )

    return engine, repository, engine_factory, repository_factory


def build_persistent_app(provider, **settings):
    return create_app(
        settings=Settings(
            _env_file=None,
            persistence_enabled=True,
            **settings,
        ),
        provider=provider,
    )


def test_disabled_persistence_creates_no_engine(
    persistence_dependencies,
):
    engine, repository, factory, _ = persistence_dependencies

    with TestClient(build_app(FakeProvider())) as client:
        assert client.get("/health/ready").status_code == 200

    factory.assert_not_called()
    repository.health.assert_not_awaited()
    engine.dispose.assert_not_awaited()


def test_persistent_application_lifecycle(
    persistence_dependencies,
    payload,
):
    engine, repository, factory, repository_factory = persistence_dependencies

    provider = FakeProvider()
    app = build_persistent_app(provider)

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200

        response = client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

        assert response.status_code == 200

        record = repository.save.call_args.args[0]

        assert str(record.generation_id) == (response.json()["generation_id"])

        assert record.description == response.json()["description"]

        engine.dispose.assert_not_awaited()

    factory.assert_called_once()
    repository_factory.assert_called_once_with(engine)
    repository.save.assert_awaited_once()
    engine.dispose.assert_awaited_once()


def test_persistence_with_default_provider(
    persistence_dependencies,
):
    engine, _, _, _ = persistence_dependencies

    app = build_persistent_app(None)

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200

        provider = app.state.inference_provider

        assert not provider._client.is_closed

    assert provider._client.is_closed
    engine.dispose.assert_awaited_once()


def test_engine_disposed_after_startup_failure(
    persistence_dependencies,
):
    engine, _, _, repository_factory = persistence_dependencies

    repository_factory.side_effect = RuntimeError("Synthetic startup failure")

    app = build_persistent_app(FakeProvider())

    with pytest.raises(RuntimeError, match="Synthetic startup failure"):
        with TestClient(app):
            pytest.fail("Application should not start")

    engine.dispose.assert_awaited_once()


def test_required_credential_prevents_startup():
    app = build_persistent_app(FakeProvider())

    with pytest.raises(RuntimeError, match="credential file is required"):
        with TestClient(app):
            pytest.fail("Application should not start")


def test_database_unavailable_readiness(
    persistence_dependencies,
):
    _, repository, _, _ = persistence_dependencies

    repository.health.return_value = False

    with TestClient(build_persistent_app(FakeProvider())) as client:
        assert client.get("/health/live").status_code == 200

        response = client.get("/health/ready")

        assert response.status_code == 503
        assert response.json() == {"status": "not_ready"}


def test_inference_unavailable_skips_database_readiness(
    persistence_dependencies,
):
    _, repository, _, _ = persistence_dependencies

    provider = FakeProvider(healthy=False)

    with TestClient(build_persistent_app(provider)) as client:
        assert client.get("/health/ready").status_code == 503

    repository.health.assert_not_awaited()


def test_database_readiness_deadline(
    persistence_dependencies,
):
    _, repository, _, _ = persistence_dependencies

    async def blocked_health():
        await asyncio.Event().wait()

    repository.health.side_effect = blocked_health

    app = build_persistent_app(
        FakeProvider(),
        persistence_readiness_timeout_seconds=0.01,
    )

    with TestClient(app) as client:
        assert client.get("/health/ready").status_code == 503
        assert client.get("/health/live").status_code == 200


@pytest.mark.parametrize(
    ("error_type", "status", "code"),
    [
        (
            PersistenceUnavailableError,
            503,
            "PERSISTENCE_UNAVAILABLE",
        ),
        (
            PersistenceTimeoutError,
            503,
            "PERSISTENCE_TIMEOUT",
        ),
        (
            PersistenceCommitUnknownError,
            500,
            "PERSISTENCE_COMMIT_UNKNOWN",
        ),
        (
            PersistenceError,
            500,
            "PERSISTENCE_ERROR",
        ),
    ],
)
def test_persistence_http_error_mapping(
    persistence_dependencies,
    payload,
    error_type,
    status,
    code,
):
    _, repository, _, _ = persistence_dependencies

    repository.save.side_effect = error_type("Synthetic private error detail")

    provider = FakeProvider()

    with TestClient(build_persistent_app(provider)) as client:
        response = client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

    assert response.status_code == status
    assert response.json()["error"]["code"] == code

    assert "Synthetic private error detail" not in response.text

    assert provider.calls == 1
    repository.save.assert_awaited_once()
