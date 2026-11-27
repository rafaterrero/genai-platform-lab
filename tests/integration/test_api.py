"""Integration tests for the FastAPI application."""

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
