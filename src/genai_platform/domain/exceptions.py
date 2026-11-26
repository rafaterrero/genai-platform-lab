"""Provider-independent inference exceptions."""


class InferenceError(Exception):
    """Base exception for inference failures."""


class InferenceTimeoutError(InferenceError):
    """Inference provider exceeded its timeout."""


class InferenceUnavailableError(InferenceError):
    """Inference provider could not be reached."""


class InferenceRateLimitError(InferenceError):
    """Inference provider rejected excessive traffic."""


class InferenceRequestError(InferenceError):
    """Inference provider rejected the request."""


class InferenceResponseError(InferenceError):
    """Inference provider returned an invalid response."""
