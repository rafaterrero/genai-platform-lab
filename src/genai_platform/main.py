"""FastAPI application factory and resource lifecycle."""

import asyncio
import math
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from genai_platform.api.errors import register_error_handlers
from genai_platform.api.routes import router
from genai_platform.api.routes_v2 import router_v2
from genai_platform.application.distributed_single_flight import (
    DistributedSingleFlight,
)
from genai_platform.application.generation_service import (
    GenerationService,
)
from genai_platform.application.generation_service_v2 import (
    GenerationServiceV2,
)
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.application.single_flight import SingleFlightCoordinator
from genai_platform.config import Settings
from genai_platform.domain.cache_identity import CacheContext
from genai_platform.domain.generation_repository import GenerationRepository
from genai_platform.domain.inference import InferenceProvider
from genai_platform.infrastructure.caching.memory import (
    InMemoryGenerationCache,
)
from genai_platform.infrastructure.caching.redis_cache import (
    create_redis_cache,
)
from genai_platform.infrastructure.inference.azure_auth import (
    create_foundry_token_provider,
)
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
    SQLAlchemyGenerationDeliveryRepository,
    SQLAlchemyGenerationRepository,
)
from genai_platform.observability import (
    MetricsMiddleware,
    Telemetry,
    observe_provider,
)
from genai_platform.tracing import (
    TracingMiddleware,
    create_trace_provider,
)


def create_app(
    settings: Settings | None = None,
    provider: InferenceProvider | None = None,
) -> FastAPI:
    """Create a configurable FastAPI application."""

    config = settings if settings is not None else Settings()
    telemetry = Telemetry() if config.metrics_enabled else None

    if config.l2_cache_enabled and not (config.v2_enabled and config.l1_cache_enabled):
        raise ValueError("L2 requires V2 and L1 caching")

    if config.distributed_single_flight_enabled and not config.l2_cache_enabled:
        raise ValueError("Distributed coordination requires L2")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        profile = config.model_profile()
        builder = ProductDescriptionPromptBuilder(policy=profile.policy)

        async with AsyncExitStack() as resources:
            if config.tracing_enabled:
                trace_provider = create_trace_provider(
                    config.tracing_otlp_endpoint, config.tracing_sample_rate
                )
                resources.push_async_callback(
                    asyncio.to_thread, trace_provider.shutdown
                )
                app.state.tracer = trace_provider.get_tracer("genai_platform")

            repository: GenerationRepository | None = None
            delivery_repository = None

            if config.persistence_enabled:
                engine = create_database_engine(config)
                resources.push_async_callback(engine.dispose)

                repository = SQLAlchemyGenerationRepository(engine)

                if config.v2_enabled:
                    delivery_repository = SQLAlchemyGenerationDeliveryRepository(engine)

            if provider is not None:
                inference_provider = provider
            else:
                client = await resources.enter_async_context(
                    create_inference_client(config)
                )

                if config.inference_provider == "foundry":
                    token_provider = create_foundry_token_provider(config)
                    resources.push_async_callback(token_provider.close)

                    inference_provider = create_inference_provider(
                        client,
                        config,
                        token_provider=token_provider,
                    )
                else:
                    inference_provider = create_inference_provider(client, config)

            if telemetry is not None or config.tracing_enabled:
                inference_provider = observe_provider(
                    inference_provider, telemetry, config.inference_provider
                )

            app.state.inference_provider = inference_provider
            app.state.generation_repository = repository
            app.state.delivery_repository = delivery_repository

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

            if config.v2_enabled:
                cache = None
                context = None

                if config.l1_cache_enabled:
                    cache = InMemoryGenerationCache(
                        max_entries=config.l1_cache_max_entries,
                        max_bytes=config.l1_cache_max_bytes,
                        ttl_seconds=config.l1_cache_ttl_seconds,
                    )

                    resources.callback(cache.clear)

                    if (
                        config.cache_authorization_scope is not None
                        and config.cache_persistence_namespace is not None
                    ):
                        context = CacheContext(
                            authorization_scope=config.cache_authorization_scope,
                            persistence_enabled=config.persistence_enabled,
                            persistence_namespace=config.cache_persistence_namespace,
                        )

                l2_cache = None

                if config.l2_cache_enabled:
                    l2_cache = create_redis_cache(config)
                    resources.push_async_callback(l2_cache.close)

                distributed = None

                if config.distributed_single_flight_enabled:
                    distributed = DistributedSingleFlight(
                        l2_cache,
                        lease_ms=math.ceil(
                            (
                                config.generation_timeout_seconds
                                + config.persistence_timeout_seconds
                                + 10
                            )
                            * 1000
                        ),
                        wait_seconds=config.distributed_wait_timeout_seconds,
                    )

                coordinator = SingleFlightCoordinator(
                    max_keys=config.single_flight_max_keys,
                    max_consumers_per_key=(config.single_flight_max_consumers_per_key),
                    timeout_seconds=(
                        config.generation_timeout_seconds
                        + config.persistence_timeout_seconds
                        + 5.0
                        + (
                            config.distributed_wait_timeout_seconds
                            if config.distributed_single_flight_enabled
                            else 0
                        )
                    ),
                )

                # LIFO cleanup: producers finish before cache, HTTP and DB cleanup.
                resources.push_async_callback(coordinator.close)

                app.state.generation_service_v2 = GenerationServiceV2(
                    provider=inference_provider,
                    prompt_builder=builder,
                    coordinator=coordinator,
                    cache=cache,
                    l2_cache=l2_cache,
                    distributed=distributed,
                    cache_context=context,
                    deployment_reuse_authorized=(
                        config.cache_deployment_reuse_authorized
                    ),
                    generation_repository=repository,
                    delivery_repository=delivery_repository,
                    generation_timeout_seconds=config.generation_timeout_seconds,
                    persistence_timeout_seconds=config.persistence_timeout_seconds,
                )

                app.state.generation_cache = cache
                app.state.shared_generation_cache = l2_cache
                app.state.single_flight = coordinator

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

    app.state.telemetry = telemetry

    if telemetry is not None:
        app.add_middleware(MetricsMiddleware, telemetry=telemetry)

        @app.get("/metrics", include_in_schema=False)
        async def metrics_endpoint() -> Response:
            return Response(
                content=generate_latest(telemetry.registry),
                headers={"Content-Type": CONTENT_TYPE_LATEST},
            )

    if config.tracing_enabled:
        app.add_middleware(TracingMiddleware)

    register_error_handlers(app)
    app.include_router(router)

    if config.v2_enabled:
        app.include_router(router_v2)

    return app
