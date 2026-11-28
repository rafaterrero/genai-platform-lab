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


class GenerationError(Exception):
    """Base exception for application generation failures."""


class GenerationOutputError(GenerationError):
    """Generated content violates application requirements."""


class GenerationTimeoutError(GenerationError):
    """Generation exceeded the application execution deadline."""


class PersistenceError(Exception):
    """Base exception for durable storage failures."""


class PersistenceUnavailableError(PersistenceError):
    """The persistence dependency is unavailable."""


class PersistenceTimeoutError(PersistenceError):
    """The persistence operation exceeded its deadline."""


class PersistenceCommitUnknownError(PersistenceError):
    """The transaction commit outcome could not be established."""
