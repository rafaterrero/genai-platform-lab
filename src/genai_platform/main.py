"""FastAPI application factory and resource lifecycle."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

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
from genai_platform.domain.generation_repository import GenerationRepository
from genai_platform.domain.inference import InferenceProvider
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)
from genai_platform.infrastructure.persistence.database import (
    create_database_engine,
)
from genai_platform.infrastructure.persistence.repository import (
    SQLAlchemyGenerationRepository,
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

        async with AsyncExitStack() as resources:
            repository: GenerationRepository | None = None

            if config.persistence_enabled:
                engine = create_database_engine(config)
                resources.push_async_callback(engine.dispose)

                repository = SQLAlchemyGenerationRepository(engine)

            if provider is not None:
                inference_provider = provider
            else:
                client = await resources.enter_async_context(
                    create_inference_client(config)
                )

                inference_provider = create_inference_provider(client, config)

            app.state.inference_provider = inference_provider
            app.state.generation_repository = repository

            app.state.persistence_readiness_timeout_seconds = (
                config.persistence_readiness_timeout_seconds
            )

            app.state.generation_service = GenerationService(
                provider=inference_provider,
                prompt_builder=builder,
                timeout_seconds=config.generation_timeout_seconds,
                repository=repository,
                persistence_timeout_seconds=(config.persistence_timeout_seconds),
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
