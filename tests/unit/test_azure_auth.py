"""Offline Azure authentication lifecycle tests."""

import asyncio
import time
from unittest.mock import AsyncMock

import pytest
from azure.core.credentials import AccessToken
from azure.core.exceptions import ClientAuthenticationError

from genai_platform.config import Settings
from genai_platform.domain.exceptions import InferenceUnavailableError
from genai_platform.infrastructure.inference.azure_auth import (
    SCOPE,
    AzureTokenProvider,
    create_foundry_token_provider,
)


async def test_concurrent_token_reuse():
    credential = AsyncMock()
    credential.get_token.return_value = AccessToken(
        "synthetic-token", int(time.time()) + 3600
    )

    provider = AzureTokenProvider(credential)

    results = await asyncio.gather(*(provider() for _ in range(32)))

    assert results == ["synthetic-token"] * 32

    credential.get_token.assert_awaited_once_with(SCOPE)

    await provider.close()
    credential.close.assert_awaited_once()


async def test_token_refresh():
    credential = AsyncMock()
    now = int(time.time())

    credential.get_token.side_effect = [
        AccessToken("synthetic-first", now + 30),
        AccessToken("synthetic-second", now + 3600),
    ]

    provider = AzureTokenProvider(credential)

    assert await provider() == "synthetic-first"
    assert await provider() == "synthetic-second"
    assert await provider() == "synthetic-second"

    assert credential.get_token.await_count == 2


async def test_authentication_error_is_sanitized():
    credential = AsyncMock()
    credential.get_token.side_effect = ClientAuthenticationError(
        message="Sensitive synthetic authentication error"
    )

    provider = AzureTokenProvider(credential)

    with pytest.raises(InferenceUnavailableError) as error:
        await provider()

    assert str(error.value) == "Azure authentication unavailable"


@pytest.mark.parametrize("empty", [True, False])
async def test_invalid_token(empty):
    credential = AsyncMock()

    credential.get_token.return_value = AccessToken(
        "" if empty else "synthetic-token",
        int(time.time()) + (3600 if empty else -1),
    )

    with pytest.raises(InferenceUnavailableError):
        await AzureTokenProvider(credential)()


@pytest.mark.parametrize(
    ("mode", "constructor"),
    [
        ("azure_cli", "AzureCliCredential"),
        ("managed_identity", "ManagedIdentityCredential"),
    ],
)
async def test_explicit_credential_selection(monkeypatch, mode, constructor):
    credential = AsyncMock()

    monkeypatch.setattr(
        "genai_platform.infrastructure.inference.azure_auth." + constructor,
        lambda **kwargs: credential,
    )

    provider = create_foundry_token_provider(
        Settings(foundry_auth_mode=mode, _env_file=None)
    )

    assert isinstance(provider, AzureTokenProvider)

    await provider.close()
    credential.close.assert_awaited_once()


@pytest.mark.parametrize("mode", [None, "unsupported"])
def test_invalid_authentication_mode(mode):
    with pytest.raises(ValueError):
        create_foundry_token_provider(Settings(foundry_auth_mode=mode, _env_file=None))
