"""HTTP client factory for inference providers."""

import httpx

from genai_platform.config import Settings


def create_inference_client(
    settings: Settings,
) -> httpx.AsyncClient:
    """Create a reusable asynchronous inference client."""

    timeout = httpx.Timeout(
        connect=settings.inference_connect_timeout,
        read=settings.inference_read_timeout,
        write=settings.inference_write_timeout,
        pool=settings.inference_pool_timeout,
    )

    limits = httpx.Limits(
        max_connections=settings.inference_max_connections,
        max_keepalive_connections=(settings.inference_max_keepalive_connections),
    )

    return httpx.AsyncClient(
        base_url=str(settings.inference_base_url),
        timeout=timeout,
        limits=limits,
        follow_redirects=False,
        trust_env=False,
        headers={
            "Accept": "application/json",
            "User-Agent": "genai-platform-lab",
        },
    )
