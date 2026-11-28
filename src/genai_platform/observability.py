"""Bounded-cardinality application instrumentation."""

import asyncio
import time
from collections.abc import Awaitable

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    ProcessCollector,
)
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from genai_platform.domain.inference import (
    InferenceProvider,
    InferenceRequest,
    InferenceResult,
)
from genai_platform.domain.prepared_inference import (
    PreparedInference,
    PreparedInferenceProvider,
)
from genai_platform.tracing import traced

ROUTES = {
    "/v1/descriptions/generate": "v1",
    "/v2/descriptions/generate": "v2",
}

BUCKETS = (
    0.001,
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1,
    2,
    5,
    10,
    30,
    60,
    120,
)


class Telemetry:
    """Independent application metrics registry."""

    def __init__(self):
        self.registry = CollectorRegistry()

        ProcessCollector(registry=self.registry)

        self.requests = Counter(
            "genai_http_requests_total",
            "Generation HTTP requests",
            ["version", "status"],
            registry=self.registry,
        )

        self.http_duration = Histogram(
            "genai_http_request_duration_seconds",
            "Generation HTTP request duration",
            ["version"],
            buckets=BUCKETS,
            registry=self.registry,
        )

        self.inflight = Gauge(
            "genai_http_inflight",
            "Generation requests currently executing",
            ["version"],
            registry=self.registry,
        )

        self.responses = Counter(
            "genai_generation_responses_total",
            "Successful generation service responses",
            ["version", "cache_status"],
            registry=self.registry,
        )

        self.inferences = Counter(
            "genai_inference_attempts_total",
            "Completed provider invocation attempts",
            ["provider", "outcome"],
            registry=self.registry,
        )

        self.inference_duration = Histogram(
            "genai_inference_duration_seconds",
            "Provider invocation duration",
            ["provider"],
            buckets=BUCKETS,
            registry=self.registry,
        )

        self.tokens = Counter(
            "genai_inference_tokens_total",
            "Token usage reported by inference providers",
            ["provider", "direction"],
            registry=self.registry,
        )

    def record_response(self, version: str, cache_status: str):
        self.responses.labels(version, cache_status).inc()


class MetricsMiddleware:
    """Measure generation requests without reading request bodies."""

    def __init__(self, app: ASGIApp, telemetry: Telemetry):
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["path"] not in ROUTES:
            await self.app(scope, receive, send)
            return

        version = ROUTES[scope["path"]]
        status = "not_started"
        started = time.perf_counter()

        async def observed_send(message: Message):
            nonlocal status

            if message["type"] == "http.response.start":
                status = str(message["status"])

            await send(message)

        self.telemetry.inflight.labels(version).inc()

        try:
            await self.app(scope, receive, observed_send)
        finally:
            self.telemetry.inflight.labels(version).dec()
            self.telemetry.requests.labels(version, status).inc()
            self.telemetry.http_duration.labels(version).observe(
                time.perf_counter() - started
            )


class ObservedProvider:
    """Instrument real provider invocations, not cache consumers."""

    def __init__(
        self,
        provider: InferenceProvider,
        telemetry: Telemetry | None,
        name: str,
    ):
        self.provider = provider
        self.telemetry = telemetry
        self.name = name

    @traced("inference.execute")
    async def observe(self, operation: Awaitable[InferenceResult]) -> InferenceResult:
        if self.telemetry is None:
            return await operation

        started = time.perf_counter()
        outcome = "error"

        try:
            result = await operation
            outcome = result.outcome.value

            for direction, value in (
                ("input", result.input_tokens),
                ("output", result.output_tokens),
            ):
                if type(value) is int and 0 <= value <= 2**63 - 1:
                    self.telemetry.tokens.labels(self.name, direction).inc(value)

            return result

        except asyncio.CancelledError:
            outcome = "cancelled"
            raise

        finally:
            self.telemetry.inferences.labels(self.name, outcome).inc()

            self.telemetry.inference_duration.labels(self.name).observe(
                time.perf_counter() - started
            )

    async def generate(self, request: InferenceRequest):
        return await self.observe(self.provider.generate(request))

    async def health(self):
        return await self.provider.health()


class ObservedPreparedProvider(ObservedProvider):
    """Preserve immutable preparation and cache eligibility."""

    provider: PreparedInferenceProvider

    def prepare(self, request: InferenceRequest) -> PreparedInference:
        return self.provider.prepare(request)

    async def execute(self, prepared: PreparedInference):
        return await self.observe(self.provider.execute(prepared))


def observe_provider(
    provider: InferenceProvider,
    telemetry: Telemetry | None,
    name: str,
) -> InferenceProvider:
    if isinstance(provider, PreparedInferenceProvider):
        return ObservedPreparedProvider(provider, telemetry, name)

    return ObservedProvider(provider, telemetry, name)
