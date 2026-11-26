"""REST endpoints for the generation platform."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from genai_platform.api.schemas import (
    ProductDescriptionRequest,
    ProductDescriptionResponse,
)
from genai_platform.application.generation_service import (
    GenerationService,
)
from genai_platform.domain.inference import InferenceProvider

router = APIRouter()


@router.get("/health/live", tags=["Health"])
async def liveness() -> dict[str, str]:
    """Check whether the application process is alive."""

    return {"status": "alive"}


@router.get("/health/ready", tags=["Health"])
async def readiness(request: Request) -> JSONResponse:
    """Check whether the inference dependency is available."""

    provider: InferenceProvider = request.app.state.inference_provider

    if await provider.health():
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

    return await service.generate(payload)
