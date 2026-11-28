"""Public API error mapping."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from genai_platform.application.single_flight import (
    SingleFlightCapacityError,
    SingleFlightClosedError,
)
from genai_platform.domain.exceptions import (
    GenerationError,
    GenerationOutputError,
    GenerationTimeoutError,
    InferenceError,
    InferenceRateLimitError,
    InferenceRequestError,
    InferenceResponseError,
    InferenceTimeoutError,
    InferenceUnavailableError,
    PersistenceCommitUnknownError,
    PersistenceError,
    PersistenceTimeoutError,
    PersistenceUnavailableError,
)


def error_response(
    status_code: int,
    code: str,
    message: str,
) -> JSONResponse:
    """Return a normalized public error response."""

    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
            }
        },
    )


async def inference_error_handler(
    request: Request,
    exc: InferenceError,
) -> JSONResponse:
    """Translate inference failures into HTTP responses."""

    if isinstance(exc, InferenceTimeoutError):
        return error_response(
            504,
            "INFERENCE_TIMEOUT",
            "The inference provider timed out.",
        )

    if isinstance(exc, InferenceRateLimitError):
        return error_response(
            503,
            "INFERENCE_RATE_LIMITED",
            "The inference provider is temporarily overloaded.",
        )

    if isinstance(exc, InferenceUnavailableError):
        return error_response(
            503,
            "INFERENCE_UNAVAILABLE",
            "The inference provider is unavailable.",
        )

    if isinstance(exc, InferenceRequestError):
        return error_response(
            502,
            "INFERENCE_REQUEST_FAILED",
            "The inference provider rejected the generation request.",
        )

    if isinstance(exc, InferenceResponseError):
        return error_response(
            502,
            "INVALID_INFERENCE_RESPONSE",
            "The inference provider returned an invalid response.",
        )

    return error_response(
        502,
        "INFERENCE_ERROR",
        "The inference operation failed.",
    )


async def generation_error_handler(
    request: Request,
    exc: GenerationError,
) -> JSONResponse:
    """Translate application generation failures."""

    if isinstance(exc, GenerationTimeoutError):
        return error_response(
            504,
            "GENERATION_TIMEOUT",
            "The generation deadline was exceeded.",
        )

    if isinstance(exc, GenerationOutputError):
        return error_response(
            502,
            "INVALID_GENERATED_CONTENT",
            "The generated content did not meet application requirements.",
        )

    return error_response(
        500,
        "GENERATION_ERROR",
        "The generation operation failed.",
    )


async def persistence_error_handler(
    request: Request,
    exc: PersistenceError,
) -> JSONResponse:
    """Translate durable storage failures into public API responses."""

    if isinstance(exc, PersistenceCommitUnknownError):
        return error_response(
            500,
            "PERSISTENCE_COMMIT_UNKNOWN",
            "The persistence outcome could not be established.",
        )

    if isinstance(exc, PersistenceTimeoutError):
        return error_response(
            503,
            "PERSISTENCE_TIMEOUT",
            "The persistence operation timed out.",
        )

    if isinstance(exc, PersistenceUnavailableError):
        return error_response(
            503,
            "PERSISTENCE_UNAVAILABLE",
            "The persistence dependency is unavailable.",
        )

    return error_response(
        500,
        "PERSISTENCE_ERROR",
        "The persistence operation failed.",
    )


async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Reject invalid requests without reflecting submitted data."""

    return error_response(
        422,
        "VALIDATION_ERROR",
        "The request does not satisfy the API contract.",
    )


async def single_flight_error_handler(
    request: Request,
    exc: SingleFlightCapacityError | SingleFlightClosedError,
) -> JSONResponse:
    """Translate coordination failures without exposing internal details."""

    if isinstance(exc, SingleFlightCapacityError):
        return error_response(
            503,
            "GENERATION_OVERLOADED",
            "Generation capacity is temporarily exhausted.",
        )

    return error_response(
        503,
        "GENERATION_UNAVAILABLE",
        "Generation coordination is unavailable.",
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register public exception handlers."""

    app.add_exception_handler(
        InferenceError,
        inference_error_handler,
    )

    app.add_exception_handler(
        GenerationError,
        generation_error_handler,
    )

    app.add_exception_handler(
        PersistenceError,
        persistence_error_handler,
    )

    app.add_exception_handler(
        SingleFlightCapacityError,
        single_flight_error_handler,
    )

    app.add_exception_handler(
        SingleFlightClosedError,
        single_flight_error_handler,
    )

    app.add_exception_handler(
        RequestValidationError,
        validation_error_handler,
    )
