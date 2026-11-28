"""Versioned cache-aware generation endpoints."""

from fastapi import APIRouter, Request

from genai_platform.api.schemas_v2 import (
    ProductDescriptionRequestV2,
    ProductDescriptionResponseV2,
)
from genai_platform.application.generation_service_v2 import (
    GenerationServiceV2,
)

router_v2 = APIRouter()


@router_v2.post(
    "/v2/descriptions/generate",
    response_model=ProductDescriptionResponseV2,
    tags=["Generation V2"],
)
async def generate_description_v2(
    payload: ProductDescriptionRequestV2,
    request: Request,
) -> ProductDescriptionResponseV2:
    """Generate or reuse content with independent delivery identity."""

    service: GenerationServiceV2 = request.app.state.generation_service_v2

    response = await service.generate(payload)
    telemetry = request.app.state.telemetry

    if telemetry is not None:
        telemetry.record_response("v2", response.metadata.cache_status.value)

    return response
