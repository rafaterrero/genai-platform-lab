"""Microsoft Foundry Azure OpenAI v1 inference adapter."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict

import httpx
from pydantic import BaseModel, Field, ValidationError

from genai_platform.config import Settings
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    InferenceRequestError,
    InferenceResponseError,
    InferenceTimeoutError,
    InferenceUnavailableError,
)
from genai_platform.domain.inference import InferenceRequest, InferenceResult
from genai_platform.domain.model_identity import ModelProvenance
from genai_platform.domain.prepared_inference import PreparedInference
from genai_platform.infrastructure.inference.http_status import validate_status

ADAPTER_VERSION = "foundry-openai-chat-v1"

TokenProvider = Callable[[], Awaitable[str]]

OUTCOMES = {
    "stop": CompletionOutcome.COMPLETED,
    "length": CompletionOutcome.TOKEN_LIMIT,
    "content_filter": CompletionOutcome.FILTERED,
    "tool_calls": CompletionOutcome.TOOL_CALL,
    "function_call": CompletionOutcome.TOOL_CALL,
}


class Message(BaseModel):
    content: str | None = None
    refusal: str | None = None


class Choice(BaseModel):
    message: Message
    finish_reason: str = Field(min_length=1)


class Usage(BaseModel):
    prompt_tokens: int = Field(ge=0, strict=True)
    completion_tokens: int = Field(ge=0, strict=True)


class Completion(BaseModel):
    model: str = Field(min_length=1)
    choices: list[Choice] = Field(min_length=1, max_length=1)
    usage: Usage


class AvailableModel(BaseModel):
    id: str = Field(min_length=1)


class ModelList(BaseModel):
    data: list[AvailableModel]


class FoundryProvider:
    """Azure OpenAI adapter with externally managed credentials."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
        token_provider: TokenProvider,
    ) -> None:
        self._client = client
        self._profile = settings.model_profile()
        self._token_provider = token_provider
        self._preparation_owner = object()

        url = settings.inference_base_url

        if (
            url.scheme != "https"
            or not url.host
            or not url.host.endswith(".openai.azure.com")
            or url.port != 443
            or url.username is not None
            or url.password is not None
            or url.path not in ("", "/")
            or url.query is not None
            or url.fragment is not None
        ):
            raise ValueError("Invalid Azure OpenAI endpoint")

        if (
            settings.inference_supports_seed
            or settings.generation_use_seed
            or settings.cache_deployment_reuse_authorized
            or not settings.inference_disable_thinking
        ):
            raise ValueError("Unsupported initial Foundry profile")

        identity = self._profile.identity

        if not identity.configured_revision or not identity.deployment_version:
            raise ValueError("Foundry deployment identity must be explicit")

        self._base_url = str(url).rstrip("/")

        self._expected_models = {
            identity.model_id,
            f"{identity.model_id}-{identity.configured_revision}",
        }

    async def _headers(self) -> dict[str, str]:
        token = await self._token_provider()

        if not token:
            raise InferenceUnavailableError("Inference authentication unavailable")

        return {"Authorization": f"Bearer {token}"}

    def prepare(self, request: InferenceRequest) -> PreparedInference:
        try:
            self._profile.capabilities.validate_request(request)
        except ValueError:
            raise InferenceRequestError(
                "Inference request incompatible with model capabilities"
            ) from None

        payload = {
            "model": self._profile.identity.serving_id,
            "messages": [asdict(message) for message in request.messages],
            "temperature": request.temperature,
            "max_completion_tokens": request.max_tokens,
            "reasoning_effort": "none",
            "stream": False,
            "store": False,
            "n": 1,
        }

        return PreparedInference.from_payload(
            identity=self._profile.identity,
            request=request,
            adapter_version=ADAPTER_VERSION,
            effective_payload=payload,
            owner=self._preparation_owner,
        )

    async def generate(self, request: InferenceRequest) -> InferenceResult:
        return await self.execute(self.prepare(request))

    async def execute(self, prepared: PreparedInference) -> InferenceResult:
        if (
            prepared.owner is not self._preparation_owner
            or prepared.identity != self._profile.identity
            or prepared.adapter_version != ADAPTER_VERSION
        ):
            raise InferenceRequestError(
                "Prepared inference does not belong to this adapter"
            )

        started = time.perf_counter()

        try:
            response = await self._client.post(
                f"{self._base_url}/openai/v1/chat/completions",
                json=prepared.effective_payload(),
                headers=await self._headers(),
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            raise InferenceTimeoutError("Inference provider timed out") from None
        except httpx.RequestError:
            raise InferenceUnavailableError("Inference provider unavailable") from None

        latency_ms = (time.perf_counter() - started) * 1000

        if response.status_code in (401, 403):
            raise InferenceUnavailableError("Inference authentication rejected")

        validate_status(response.status_code)

        try:
            completion = Completion.model_validate_json(response.content)
        except ValidationError:
            raise InferenceResponseError("Invalid inference response") from None

        if completion.model not in self._expected_models:
            raise InferenceResponseError("Reported model does not match configuration")

        choice = completion.choices[0]

        outcome = OUTCOMES.get(
            choice.finish_reason,
            CompletionOutcome.UNKNOWN,
        )

        if choice.message.refusal:
            outcome = CompletionOutcome.FILTERED

        content = (choice.message.content or "").strip()

        if outcome == CompletionOutcome.COMPLETED and not content:
            raise InferenceResponseError("Empty generated content")

        return InferenceResult(
            content=content if outcome == CompletionOutcome.COMPLETED else "",
            provenance=ModelProvenance(
                configured=self._profile.identity,
                reported_model=completion.model,
            ),
            outcome=outcome,
            finish_reason=choice.finish_reason,
            input_tokens=completion.usage.prompt_tokens,
            output_tokens=completion.usage.completion_tokens,
            latency_ms=latency_ms,
            generation_fingerprint=prepared.generation_fingerprint,
        )

    async def health(self) -> bool:
        """Check authenticated model catalog access without inference."""

        try:
            response = await self._client.get(
                f"{self._base_url}/openai/v1/models",
                headers=await self._headers(),
                timeout=2.0,
                follow_redirects=False,
            )

            if response.status_code != 200:
                return False

            catalog = ModelList.model_validate_json(response.content)

            expected = self._expected_models | {self._profile.identity.serving_id}

            return any(model.id in expected for model in catalog.data)

        except (
            httpx.RequestError,
            ValidationError,
            InferenceUnavailableError,
        ):
            return False
