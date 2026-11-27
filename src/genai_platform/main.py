"""FastAPI application factory and resource lifecycle."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from genai_platform.api.errors import register_error_handlers
from genai_platform.api.routes import router
from genai_platform.application.generation_service import (
    GenerationService,
)
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.domain.inference import InferenceProvider
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)


def create_app(
    settings: Settings | None = None,
    provider: InferenceProvider | None = None,
) -> FastAPI:
    """Create a configurable FastAPI application."""

    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        profile = config.model_profile()
        builder = ProductDescriptionPromptBuilder(policy=profile.policy)

        if provider is not None:
            app.state.inference_provider = provider
            app.state.generation_service = GenerationService(
                provider=provider,
                prompt_builder=builder,
                timeout_seconds=config.generation_timeout_seconds,
            )

            yield
            return

        async with create_inference_client(config) as client:
            inference_provider = create_inference_provider(client, config)

            app.state.inference_provider = inference_provider

            app.state.generation_service = GenerationService(
                provider=inference_provider,
                prompt_builder=builder,
                timeout_seconds=config.generation_timeout_seconds,
            )

            yield

    app = FastAPI(
        title=config.app_name,
        version=config.app_version,
        description=(
            "A production-oriented GenAI platform engineering lab "
            "for retail product description generation."
        ),
        lifespan=lifespan,
    )

    register_error_handlers(app)
    app.include_router(router)

    return app
