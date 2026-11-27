"""Asynchronous vLLM inference provider."""

import time
from dataclasses import asdict

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from genai_platform.config import Settings
from genai_platform.domain.exceptions import (
    InferenceRateLimitError,
    InferenceRequestError,
    InferenceResponseError,
    InferenceTimeoutError,
    InferenceUnavailableError,
)
from genai_platform.domain.inference import (
    InferenceRequest,
    InferenceResult,
)


class UpstreamMessage(BaseModel):
    """Subset of an upstream completion message."""

    model_config = ConfigDict(extra="ignore")

    content: str = Field(min_length=1)


class UpstreamChoice(BaseModel):
    """Subset of an upstream completion choice."""

    message: UpstreamMessage
    finish_reason: str


class UpstreamUsage(BaseModel):
    """Token usage returned by the inference engine."""

    prompt_tokens: int = Field(ge=0, strict=True)
    completion_tokens: int = Field(ge=0, strict=True)


class UpstreamCompletion(BaseModel):
    """Validated upstream completion response."""

    model: str = Field(min_length=1)
    choices: list[UpstreamChoice] = Field(min_length=1)
    usage: UpstreamUsage | None = None


class VLLMProvider:
    """OpenAI-compatible vLLM inference adapter."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
    ) -> None:
        self._client = client
        self._settings = settings
        self._profile = settings.model_profile()

    async def generate(
        self,
        request: InferenceRequest,
    ) -> InferenceResult:
        """Generate content and normalize the upstream response."""

        try:
            self._profile.capabilities.validate_request(request)
        except ValueError:
            raise InferenceRequestError(
                "Inference request incompatible with model capabilities"
            ) from None

        payload = {
            "model": self._settings.inference_model,
            "messages": [asdict(message) for message in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": False,
        }

        if request.seed is not None:
            payload["seed"] = request.seed

        if self._settings.inference_disable_thinking:
            payload["chat_template_kwargs"] = {
                "enable_thinking": False,
            }

        started = time.perf_counter()

        try:
            response = await self._client.post(
                "/v1/chat/completions",
                json=payload,
            )

        except httpx.TimeoutException:
            raise InferenceTimeoutError("Inference provider timed out") from None

        except httpx.RequestError:
            raise InferenceUnavailableError("Inference provider unavailable") from None

        latency_ms = (time.perf_counter() - started) * 1000

        self._validate_status(response.status_code)

        try:
            completion = UpstreamCompletion.model_validate_json(response.content)
        except ValidationError:
            raise InferenceResponseError("Invalid inference response") from None

        choice = completion.choices[0]
        content = choice.message.content.strip()

        if not content:
            raise InferenceResponseError("Empty generated content")

        usage = completion.usage

        return InferenceResult(
            content=content,
            model=self._settings.inference_model_id,
            finish_reason=choice.finish_reason,
            input_tokens=(usage.prompt_tokens if usage else None),
            output_tokens=(usage.completion_tokens if usage else None),
            latency_ms=latency_ms,
        )

    async def health(self) -> bool:
        """Check provider health with a short timeout."""

        try:
            response = await self._client.get(
                "/health",
                timeout=2.0,
            )
            return response.status_code == 200

        except httpx.RequestError:
            return False

    @staticmethod
    def _validate_status(status_code: int) -> None:
        """Normalize upstream HTTP status codes."""

        if 200 <= status_code < 300:
            return

        if status_code == 429:
            raise InferenceRateLimitError("Inference provider rate limit exceeded")

        if status_code >= 500:
            raise InferenceUnavailableError(
                "Inference provider returned a server error"
            )

        if 400 <= status_code < 500:
            raise InferenceRequestError("Inference provider rejected the request")

        raise InferenceResponseError("Unexpected inference response status")
