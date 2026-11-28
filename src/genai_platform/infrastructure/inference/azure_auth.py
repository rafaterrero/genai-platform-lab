"""Explicit Azure authentication and bounded token refresh."""

import asyncio
import time

from azure.core.credentials import AccessToken
from azure.core.credentials_async import AsyncTokenCredential
from azure.core.exceptions import AzureError
from azure.identity.aio import (
    AzureCliCredential,
    ManagedIdentityCredential,
)

from genai_platform.config import Settings
from genai_platform.domain.exceptions import InferenceUnavailableError

SCOPE = "https://cognitiveservices.azure.com/.default"
REFRESH_MARGIN_SECONDS = 120


class AzureTokenProvider:
    """Reuse access tokens and serialize concurrent refresh operations."""

    def __init__(self, credential: AsyncTokenCredential):
        self._credential = credential
        self._token: AccessToken | None = None
        self._lock = asyncio.Lock()

    async def __call__(self) -> str:
        async with self._lock:
            now = time.time()

            if (
                self._token is not None
                and self._token.expires_on > now + REFRESH_MARGIN_SECONDS
            ):
                return self._token.token

            try:
                token = await self._credential.get_token(SCOPE)
            except AzureError:
                raise InferenceUnavailableError(
                    "Azure authentication unavailable"
                ) from None

            if not token.token or token.expires_on <= time.time():
                raise InferenceUnavailableError(
                    "Azure authentication returned an invalid token"
                )

            self._token = token
            return token.token

    async def close(self) -> None:
        self._token = None
        await self._credential.close()


def create_foundry_token_provider(settings: Settings) -> AzureTokenProvider:
    """Select an explicitly authorized authentication mechanism."""

    if settings.foundry_auth_mode == "azure_cli":
        return AzureTokenProvider(AzureCliCredential(process_timeout=10))

    if settings.foundry_auth_mode == "managed_identity":
        return AzureTokenProvider(ManagedIdentityCredential())

    raise ValueError("Foundry authentication mode must be explicit")
