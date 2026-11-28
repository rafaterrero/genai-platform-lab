"""Asynchronous Ollama native chat inference adapter."""

import time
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

ADAPTER_VERSION = "ollama-native-chat-v1"

OUTCOMES = {
    "stop": CompletionOutcome.COMPLETED,
    "length": CompletionOutcome.TOKEN_LIMIT,
}


class OllamaMessage(BaseModel):
    content: str


class OllamaCompletion(BaseModel):
    model: str
    message: OllamaMessage
    done: bool = Field(strict=True)
    done_reason: str = Field(min_length=1)
    prompt_eval_count: int | None = Field(default=None, ge=0, strict=True)
    eval_count: int | None = Field(default=None, ge=0, strict=True)


class OllamaModel(BaseModel):
    name: str
    digest: str


class OllamaModelList(BaseModel):
    models: list[OllamaModel]


class OllamaProvider:
    """Provider-independent inference through Ollama's native API."""

    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self._client = client
        self._settings = settings
        self._profile = settings.model_profile()
        self._owner = object()

    def prepare(self, request: InferenceRequest) -> PreparedInference:
        try:
            self._profile.capabilities.validate_request(request)
        except ValueError:
            raise InferenceRequestError(
                "Inference request incompatible with model capabilities"
            ) from None

        options = {
            "temperature": request.temperature,
            "num_predict": request.max_tokens,
            "num_ctx": self._profile.capabilities.max_context_tokens,
        }

        if request.seed is not None:
            options["seed"] = request.seed

        payload = {
            "model": self._profile.identity.serving_id,
            "messages": [asdict(message) for message in request.messages],
            "options": options,
            "stream": False,
        }

        if self._settings.inference_disable_thinking:
            payload["think"] = False

        return PreparedInference.from_payload(
            identity=self._profile.identity,
            request=request,
            adapter_version=ADAPTER_VERSION,
            effective_payload=payload,
            owner=self._owner,
        )

    async def generate(self, request: InferenceRequest) -> InferenceResult:
        return await self.execute(self.prepare(request))

    async def execute(self, prepared: PreparedInference) -> InferenceResult:
        if (
            prepared.owner is not self._owner
            or prepared.identity != self._profile.identity
            or prepared.adapter_version != ADAPTER_VERSION
        ):
            raise InferenceRequestError(
                "Prepared inference does not belong to this adapter"
            )

        started = time.perf_counter()

        try:
            response = await self._client.post(
                "/api/chat",
                json=prepared.effective_payload(),
            )
        except httpx.TimeoutException:
            raise InferenceTimeoutError("Inference provider timed out") from None
        except httpx.RequestError:
            raise InferenceUnavailableError("Inference provider unavailable") from None

        latency = (time.perf_counter() - started) * 1000

        validate_status(response.status_code)

        try:
            completion = OllamaCompletion.model_validate_json(response.content)
        except ValidationError:
            raise InferenceResponseError("Invalid inference response") from None

        if completion.model != self._profile.identity.serving_id:
            raise InferenceResponseError("Reported model identity mismatch")

        content = completion.message.content.strip()

        if not completion.done or not content:
            raise InferenceResponseError("Incomplete inference response")

        return InferenceResult(
            content=content,
            provenance=ModelProvenance(
                configured=self._profile.identity,
                reported_model=completion.model,
            ),
            outcome=OUTCOMES.get(
                completion.done_reason,
                CompletionOutcome.UNKNOWN,
            ),
            finish_reason=completion.done_reason,
            input_tokens=completion.prompt_eval_count,
            output_tokens=completion.eval_count,
            latency_ms=latency,
            generation_fingerprint=prepared.generation_fingerprint,
        )

    async def health(self) -> bool:
        try:
            response = await self._client.get("/api/tags", timeout=2.0)

            if response.status_code != 200:
                return False

            listing = OllamaModelList.model_validate_json(response.content)
        except (httpx.RequestError, ValidationError):
            return False

        identity = self._profile.identity

        for model in listing.models:
            if model.name == identity.serving_id and (
                identity.configured_revision is None
                or model.digest == identity.configured_revision
            ):
                return True

        return False
