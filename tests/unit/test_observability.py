"""Validate telemetry accounting and provider transparency."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.prepared_inference import PreparedInferenceProvider
from genai_platform.observability import Telemetry, observe_provider


@pytest.mark.parametrize(
    ("input_tokens", "output_tokens"),
    [(40, 12), (None, None), (-1, True)],
)
async def test_provider_usage(input_tokens, output_tokens):
    telemetry = Telemetry()

    result = SimpleNamespace(
        outcome=CompletionOutcome.COMPLETED,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )

    provider = SimpleNamespace(
        generate=AsyncMock(return_value=result),
        health=AsyncMock(return_value=True),
    )

    observed = observe_provider(provider, telemetry, "synthetic")

    assert not isinstance(observed, PreparedInferenceProvider)
    assert await observed.health()
    assert await observed.generate(None) is result

    registry = telemetry.registry

    assert (
        registry.get_sample_value(
            "genai_inference_attempts_total",
            {"provider": "synthetic", "outcome": "completed"},
        )
        == 1
    )

    assert (
        registry.get_sample_value(
            "genai_inference_duration_seconds_count",
            {"provider": "synthetic"},
        )
        == 1
    )

    for direction, value in (
        ("input", input_tokens),
        ("output", output_tokens),
    ):
        expected = value if type(value) is int and value >= 0 else None

        assert (
            registry.get_sample_value(
                "genai_inference_tokens_total",
                {"provider": "synthetic", "direction": direction},
            )
            == expected
        )


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (RuntimeError, "error"),
        (asyncio.CancelledError, "cancelled"),
    ],
)
async def test_provider_failure(error, outcome):
    telemetry = Telemetry()

    provider = SimpleNamespace(
        generate=AsyncMock(side_effect=error),
        health=AsyncMock(return_value=True),
    )

    observed = observe_provider(provider, telemetry, "synthetic")

    with pytest.raises(error):
        await observed.generate(None)

    assert (
        telemetry.registry.get_sample_value(
            "genai_inference_attempts_total",
            {"provider": "synthetic", "outcome": outcome},
        )
        == 1
    )
