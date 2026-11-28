"""Domain identity for individual deliveries of generated content."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID


class DeliveryCacheStatus(StrEnum):
    """Cache outcome associated with a V2 delivery."""

    DISABLED = "DISABLED"
    MISS = "MISS"
    L1_HIT = "L1_HIT"
    L2_HIT = "L2_HIT"
    COALESCED = "COALESCED"


@dataclass(frozen=True, slots=True)
class GenerationDelivery:
    """One delivery referencing an original model generation."""

    delivery_id: UUID
    generation_id: UUID
    product_id: str
    cache_status: DeliveryCacheStatus
    pre_persistence_latency_ms: float
    created_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.delivery_id, UUID):
            raise ValueError("Invalid delivery identifier")

        if not isinstance(self.generation_id, UUID):
            raise ValueError("Invalid generation identifier")

        if self.delivery_id == self.generation_id:
            raise ValueError("Delivery and generation identifiers must be independent")

        if (
            not isinstance(self.product_id, str)
            or not self.product_id
            or self.product_id != self.product_id.strip()
            or len(self.product_id) > 64
            or "\x00" in self.product_id
        ):
            raise ValueError("Invalid product identifier")

        if not isinstance(self.cache_status, DeliveryCacheStatus):
            raise ValueError("Invalid delivery cache status")

        latency = self.pre_persistence_latency_ms

        if isinstance(latency, bool) or not isinstance(latency, (int, float)):
            raise ValueError("Invalid delivery latency")

        try:
            latency = float(latency)
        except OverflowError:
            raise ValueError("Invalid delivery latency") from None

        if not math.isfinite(latency) or latency < 0:
            raise ValueError("Invalid delivery latency")

        if (
            not isinstance(self.created_at, datetime)
            or self.created_at.utcoffset() is None
        ):
            raise ValueError("Delivery timestamp must be timezone-aware")

        object.__setattr__(
            self,
            "pre_persistence_latency_ms",
            latency,
        )

        object.__setattr__(
            self,
            "created_at",
            self.created_at.astimezone(UTC),
        )
