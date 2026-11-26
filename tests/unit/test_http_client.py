"""Unit tests for the inference HTTP client factory."""

import httpx

from genai_platform.config import Settings
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)


async def test_client_configuration():
    settings = Settings(
        _env_file=None,
        inference_base_url="http://localhost:18000",
        inference_connect_timeout=3.0,
        inference_read_timeout=30.0,
        inference_write_timeout=8.0,
        inference_pool_timeout=4.0,
    )

    async with create_inference_client(settings) as client:
        assert isinstance(client, httpx.AsyncClient)

        assert client.base_url == httpx.URL("http://localhost:18000/")

        assert client.timeout.connect == 3.0
        assert client.timeout.read == 30.0
        assert client.timeout.write == 8.0
        assert client.timeout.pool == 4.0

        assert client.follow_redirects is False
        assert client.trust_env is False

        assert client.headers["Accept"] == "application/json"
        assert client.headers["User-Agent"] == "genai-platform-lab"


async def test_client_lifecycle():
    settings = Settings(_env_file=None)

    client = create_inference_client(settings)

    async with client:
        assert client.is_closed is False

    assert client.is_closed is True


async def test_default_timeouts():
    settings = Settings(
        _env_file=None,
        inference_connect_timeout=5.0,
        inference_read_timeout=60.0,
        inference_write_timeout=10.0,
        inference_pool_timeout=5.0,
    )

    async with create_inference_client(settings) as client:
        assert client.timeout.connect == 5.0
        assert client.timeout.read == 60.0
        assert client.timeout.write == 10.0
        assert client.timeout.pool == 5.0
