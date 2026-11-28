"""Shared upstream HTTP error normalization."""

from genai_platform.domain.exceptions import (
    InferenceRateLimitError,
    InferenceRequestError,
    InferenceResponseError,
    InferenceUnavailableError,
)


def validate_status(status_code: int) -> None:
    """Normalize upstream HTTP status codes."""

    if 200 <= status_code < 300:
        return

    if status_code == 429:
        raise InferenceRateLimitError("Inference provider rate limit exceeded")

    if status_code >= 500:
        raise InferenceUnavailableError("Inference provider returned a server error")

    if 400 <= status_code < 500:
        raise InferenceRequestError("Inference provider rejected the request")

    raise InferenceResponseError("Unexpected inference response status")
