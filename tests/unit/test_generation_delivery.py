"""Validate generation delivery identity and domain invariants."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from genai_platform.domain.enums import CacheStatus
from genai_platform.domain.generation_delivery import (
    DeliveryCacheStatus,
    GenerationDelivery,
)


@pytest.fixture
def delivery():
    return GenerationDelivery(
        delivery_id=uuid4(),
        generation_id=uuid4(),
        product_id="SKU-000123",
        cache_status=DeliveryCacheStatus.MISS,
        pre_persistence_latency_ms=12.5,
        created_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
    )


def test_valid_delivery(delivery):
    assert delivery.delivery_id != delivery.generation_id
    assert delivery.product_id == "SKU-000123"
    assert delivery.cache_status is DeliveryCacheStatus.MISS
    assert delivery.pre_persistence_latency_ms == 12.5
    assert delivery.created_at.tzinfo is UTC


def test_delivery_is_immutable(delivery):
    with pytest.raises(FrozenInstanceError):
        delivery.product_id = "another-product"


def test_independent_deliveries_share_original_generation(delivery):
    reused = replace(
        delivery,
        delivery_id=uuid4(),
        product_id="SKU-000456",
        cache_status=DeliveryCacheStatus.L1_HIT,
    )

    assert reused.generation_id == delivery.generation_id
    assert reused.delivery_id != delivery.delivery_id
    assert reused.product_id != delivery.product_id


def test_equal_generation_and_delivery_ids_rejected(delivery):
    with pytest.raises(ValueError, match="must be independent"):
        replace(
            delivery,
            delivery_id=delivery.generation_id,
        )


@pytest.mark.parametrize(
    "field",
    ["delivery_id", "generation_id"],
)
@pytest.mark.parametrize(
    "value",
    [None, "", 42, str(uuid4())],
)
def test_invalid_identifiers_rejected(delivery, field, value):
    with pytest.raises(ValueError, match="identifier"):
        replace(delivery, **{field: value})


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        "",
        " leading",
        "trailing ",
        "x" * 65,
        "SKU\x00INVALID",
    ],
)
def test_invalid_product_identifier_rejected(delivery, value):
    with pytest.raises(ValueError, match="product identifier"):
        replace(delivery, product_id=value)


@pytest.mark.parametrize(
    "value",
    ["x", "x" * 64],
)
def test_product_identifier_boundaries(delivery, value):
    assert replace(delivery, product_id=value).product_id == value


@pytest.mark.parametrize(
    "status",
    list(DeliveryCacheStatus),
)
def test_supported_delivery_status(delivery, status):
    alternative = replace(
        delivery,
        cache_status=status,
    )

    assert alternative.cache_status is status


@pytest.mark.parametrize(
    "value",
    [None, "", "MISS", "UNKNOWN", 1, CacheStatus.MISS],
)
def test_invalid_delivery_status_rejected(delivery, value):
    with pytest.raises(ValueError, match="cache status"):
        replace(delivery, cache_status=value)


def test_v1_cache_status_unchanged():
    assert {item.value for item in CacheStatus} == {
        "DISABLED",
        "MISS",
        "L1_HIT",
        "L2_HIT",
    }


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        "12.5",
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
        10**400,
    ],
)
def test_invalid_delivery_latency_rejected(delivery, value):
    with pytest.raises(ValueError, match="delivery latency"):
        replace(
            delivery,
            pre_persistence_latency_ms=value,
        )


@pytest.mark.parametrize(
    "value",
    [0, 0.0, 1, 0.125, 12.5],
)
def test_valid_latency_normalized_to_float(delivery, value):
    alternative = replace(
        delivery,
        pre_persistence_latency_ms=value,
    )

    assert type(alternative.pre_persistence_latency_ms) is float
    assert alternative.pre_persistence_latency_ms == float(value)


@pytest.mark.parametrize(
    "value",
    [
        None,
        "2026-11-28",
        datetime(2026, 11, 28, 12, 0),
    ],
)
def test_invalid_timestamp_rejected(delivery, value):
    with pytest.raises(ValueError, match="timezone-aware"):
        replace(delivery, created_at=value)


def test_timestamp_normalized_to_utc(delivery):
    original = datetime(
        2026,
        11,
        28,
        13,
        0,
        tzinfo=timezone(timedelta(hours=1)),
    )

    alternative = replace(
        delivery,
        created_at=original,
    )

    assert alternative.created_at.tzinfo is UTC
    assert alternative.created_at.hour == 12
    assert alternative.created_at == delivery.created_at
