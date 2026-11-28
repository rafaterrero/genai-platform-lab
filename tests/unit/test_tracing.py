"""Verify trace lifecycle, propagation and data minimization."""

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from opentelemetry.trace import StatusCode

from genai_platform.tracing import (
    _active_tracer,
    create_trace_provider,
    trace_operation,
    traced,
)


def test_trace_provider_factory(monkeypatch):
    exporter = InMemorySpanExporter()

    monkeypatch.setattr(
        "genai_platform.tracing.OTLPSpanExporter",
        lambda **kwargs: exporter,
    )

    provider = create_trace_provider("http://collector:4318/v1/traces")

    try:
        tracer = provider.get_tracer("test")

        with tracer.start_as_current_span("synthetic"):
            pass

        assert provider.force_flush()
        spans = exporter.get_finished_spans()

        assert len(spans) == 1
        assert spans[0].name == "synthetic"
        assert spans[0].resource.attributes["service.name"] == "genai-platform-api"
    finally:
        provider.shutdown()


async def test_nested_operations_and_error_privacy():
    exporter = InMemorySpanExporter()
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    token = _active_tracer.set(provider.get_tracer("test"))

    @traced("synthetic.child")
    async def operation():
        raise RuntimeError("sensitive synthetic exception")

    try:
        with trace_operation("synthetic.parent"):
            with pytest.raises(RuntimeError):
                await operation()

        child, parent = exporter.get_finished_spans()

        assert child.parent.span_id == parent.context.span_id
        assert child.context.trace_id == parent.context.trace_id
        assert child.status.status_code == StatusCode.ERROR
        assert child.status.description is None
        assert not child.events
        assert not child.attributes
    finally:
        _active_tracer.reset(token)
        provider.shutdown()


async def test_tracing_disabled():
    @traced("synthetic")
    async def operation():
        return 42

    assert await operation() == 42


@pytest.mark.parametrize(
    ("rate", "expected_spans"),
    [(0.0, 0), (1.0, 2)],
)
def test_trace_sampling(monkeypatch, rate, expected_spans):
    exporter = InMemorySpanExporter()

    monkeypatch.setattr(
        "genai_platform.tracing.OTLPSpanExporter",
        lambda **kwargs: exporter,
    )

    provider = create_trace_provider("http://collector:4318/v1/traces", rate)

    try:
        tracer = provider.get_tracer("test")

        with tracer.start_as_current_span("parent"):
            with tracer.start_as_current_span("child"):
                pass

        assert provider.force_flush()
        assert len(exporter.get_finished_spans()) == expected_spans
    finally:
        provider.shutdown()


@pytest.mark.parametrize("rate", [-0.1, 1.1])
def test_invalid_sampling_configuration(rate):
    from pydantic import ValidationError

    from genai_platform.config import Settings

    with pytest.raises(ValidationError):
        Settings(tracing_sample_rate=rate)
