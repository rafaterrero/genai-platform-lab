"""Provider-independent generation persistence contracts."""

from typing import Protocol

from genai_platform.domain.generation_record import GenerationRecord


class GenerationRepository(Protocol):
    """Asynchronous durable storage for completed generations."""

    async def save(self, record: GenerationRecord) -> None:
        """Persist a generation and return only after successful commit.

        Implementations must release acquired database resources.
        Ambiguous commit outcomes must not trigger automatic retries.
        """
        ...

    async def health(self) -> bool:
        """Check whether the required persistence dependency is ready."""
        ...
