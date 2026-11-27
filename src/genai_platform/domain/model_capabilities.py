"""Provider-independent text generation capabilities."""

from dataclasses import dataclass

from genai_platform.domain.inference import InferenceRequest


def _positive_integer(value: int) -> bool:
    return type(value) is int and value > 0


@dataclass(frozen=True, slots=True)
class ModelCapabilities:
    """Declared capabilities of an inference deployment."""

    max_context_tokens: int
    max_output_tokens: int
    supports_seed: bool
    supports_system_messages: bool
    temperature_min: float = 0.0
    temperature_max: float = 2.0

    def __post_init__(self) -> None:
        if not _positive_integer(self.max_context_tokens):
            raise ValueError("Invalid context limit")

        if not _positive_integer(self.max_output_tokens):
            raise ValueError("Invalid output limit")

        if self.max_output_tokens > self.max_context_tokens:
            raise ValueError("Output limit exceeds context limit")

        if type(self.supports_seed) is not bool:
            raise ValueError("Invalid seed capability")

        if type(self.supports_system_messages) is not bool:
            raise ValueError("Invalid system message capability")

        for value in (self.temperature_min, self.temperature_max):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not 0 <= value <= 2
            ):
                raise ValueError("Invalid temperature limit")

        if self.temperature_min > self.temperature_max:
            raise ValueError("Invalid temperature range")

    def validate_request(
        self,
        request: InferenceRequest,
        *,
        input_tokens: int | None = None,
    ) -> None:
        """Reject requests incompatible with declared capabilities."""

        if not _positive_integer(request.max_tokens):
            raise ValueError("Invalid requested output limit")

        if request.max_tokens > self.max_output_tokens:
            raise ValueError("Requested output exceeds model capability")

        if not self.temperature_min <= request.temperature <= self.temperature_max:
            raise ValueError("Unsupported generation temperature")

        if request.seed is not None and not self.supports_seed:
            raise ValueError("Model does not support seed")

        if not self.supports_system_messages and any(
            message.role == "system" for message in request.messages
        ):
            raise ValueError("Model does not support system messages")

        if input_tokens is not None:
            if type(input_tokens) is not int or input_tokens < 0:
                raise ValueError("Invalid input token count")

            if input_tokens + request.max_tokens > self.max_context_tokens:
                raise ValueError("Request exceeds model context limit")
