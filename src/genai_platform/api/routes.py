"""REST endpoints for the generation platform."""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from genai_platform.api.schemas import (
    ProductDescriptionRequest,
    ProductDescriptionResponse,
)
from genai_platform.application.generation_service import (
    GenerationService,
)
from genai_platform.domain.generation_repository import GenerationRepository
from genai_platform.domain.inference import InferenceProvider

router = APIRouter()


@router.get("/health/live", tags=["Health"])
async def liveness() -> dict[str, str]:
    """Check whether the application process is alive."""

    return {"status": "alive"}


@router.get("/health/ready", tags=["Health"])
async def readiness(request: Request) -> JSONResponse:
    """Check whether required application dependencies are available."""

    provider: InferenceProvider = request.app.state.inference_provider

    repository: GenerationRepository | None = request.app.state.generation_repository

    ready = await provider.health()

    if ready and repository is not None:
        try:
            async with asyncio.timeout(
                request.app.state.persistence_readiness_timeout_seconds
            ):
                ready = await repository.health()

                delivery = request.app.state.delivery_repository

                if ready and delivery is not None:
                    ready = await delivery.health()

        except TimeoutError:
            ready = False

    if ready:
        return JSONResponse(
            status_code=200,
            content={"status": "ready"},
        )

    return JSONResponse(
        status_code=503,
        content={"status": "not_ready"},
    )


@router.post(
    "/v1/descriptions/generate",
    response_model=ProductDescriptionResponse,
    tags=["Generation"],
    summary="Generate a retail product description",
)
async def generate_description(
    payload: ProductDescriptionRequest,
    request: Request,
) -> ProductDescriptionResponse:
    """Generate a description from structured product attributes."""

    service: GenerationService = request.app.state.generation_service

    response = await service.generate(payload)
    telemetry = request.app.state.telemetry

    if telemetry is not None:
        telemetry.record_response("v1", response.metadata.cache_status.value)

    return response
