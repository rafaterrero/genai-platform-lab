"""Privacy-preserving OpenTelemetry instrumentation."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBasedTraceIdRatio
from opentelemetry.trace import SpanKind, StatusCode, Tracer

_active_tracer: ContextVar[Tracer | None] = ContextVar(
    "genai_active_tracer", default=None
)

TRACE_ROUTES = {
    "/v1/descriptions/generate": "v1",
    "/v2/descriptions/generate": "v2",
}


def create_trace_provider(endpoint: str, sample_rate: float = 1.0) -> TracerProvider:
    provider = TracerProvider(
        resource=Resource({"service.name": "genai-platform-api"}),
        sampler=ParentBasedTraceIdRatio(sample_rate),
        shutdown_on_exit=False,
    )

    exporter = OTLPSpanExporter(endpoint=endpoint, timeout=3)

    provider.add_span_processor(
        BatchSpanProcessor(
            exporter,
            max_queue_size=2048,
            max_export_batch_size=128,
            schedule_delay_millis=1000,
        )
    )

    return provider


@contextmanager
def trace_operation(name, *, kind=SpanKind.INTERNAL):
    tracer = _active_tracer.get()

    if tracer is None:
        yield None
        return

    with tracer.start_as_current_span(
        name,
        kind=kind,
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except BaseException:
            span.set_status(StatusCode.ERROR)
            raise


def traced(name):
    """Instrument an asynchronous operation without recording arguments."""

    def decorate(operation):
        @wraps(operation)
        async def wrapper(*args, **kwargs):
            with trace_operation(name):
                return await operation(*args, **kwargs)

        return wrapper

    return decorate


class TracingMiddleware:
    """Trace generation requests using fixed, bounded attributes."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] not in TRACE_ROUTES:
            await self.app(scope, receive, send)
            return

        tracer = scope["app"].state.tracer
        token = _active_tracer.set(tracer)

        try:
            with trace_operation("generation.request", kind=SpanKind.SERVER) as span:
                span.set_attribute("genai.api.version", TRACE_ROUTES[scope["path"]])

                async def observed_send(message):
                    if message["type"] == "http.response.start":
                        status = message["status"]
                        span.set_attribute("http.response.status_code", status)

                        if status >= 500:
                            span.set_status(StatusCode.ERROR)

                    await send(message)

                await self.app(scope, receive, observed_send)
        finally:
            _active_tracer.reset(token)
