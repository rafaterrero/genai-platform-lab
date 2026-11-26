"""Versioned prompt construction for product generation."""

import hashlib
import json
from importlib.resources import files

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
)

PROMPT_VERSION = "1.0.0"

MAX_OUTPUT_TOKENS = 512


class ProductDescriptionPromptBuilder:
    """Build deterministic inference requests."""

    def __init__(self) -> None:
        self._system_prompt = (
            files("genai_platform.prompts")
            .joinpath("v1", "product_description.txt")
            .read_text(encoding="utf-8")
            .strip()
        )

        self._fingerprint = hashlib.sha256(
            self._system_prompt.encode("utf-8")
        ).hexdigest()

    @property
    def version(self) -> str:
        """Return the prompt version."""

        return PROMPT_VERSION

    @property
    def fingerprint(self) -> str:
        """Return a content-based prompt fingerprint."""

        return self._fingerprint

    def build(
        self,
        request: ProductDescriptionRequest,
    ) -> InferenceRequest:
        """Convert structured product data into model input."""

        product_data = {
            "name": request.name,
            "category": request.category,
            "attributes": request.attributes,
        }

        generation_constraints = {
            "language": request.language.value,
            "tone": request.tone.value,
            "max_words": request.max_words,
        }

        payload = {
            "product": product_data,
            "constraints": generation_constraints,
        }

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        return InferenceRequest(
            messages=(
                InferenceMessage(
                    role="system",
                    content=self._system_prompt,
                ),
                InferenceMessage(
                    role="user",
                    content=serialized,
                ),
            ),
            temperature=0.0,
            max_tokens=MAX_OUTPUT_TOKENS,
            seed=42,
        )
