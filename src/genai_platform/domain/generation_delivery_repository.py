"""Provider-independent contract for durable generation deliveries."""

from typing import Protocol

from genai_platform.domain.generation_delivery import GenerationDelivery


class GenerationDeliveryRepository(Protocol):
    """Persistence boundary for individual content deliveries."""

    async def save(self, delivery: GenerationDelivery) -> None:
        """Return only after confirmed commit and resource release."""
        ...

    async def health(self) -> bool:
        """Check delivery persistence availability."""
        ...
