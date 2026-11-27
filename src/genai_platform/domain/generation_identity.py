"""Deterministic identity of an effective inference request."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict

from genai_platform.domain.inference import InferenceRequest
from genai_platform.domain.model_identity import ModelIdentity

GENERATION_IDENTITY_SCHEMA_VERSION = "1"


def build_generation_fingerprint(
    identity: ModelIdentity,
    request: InferenceRequest,
    *,
    adapter_version: str,
    effective_payload: Mapping[str, object],
) -> str:
    """Fingerprint a configured inference target and outbound request.

    This fingerprint does not independently verify model weights
    and must not be used alone as an authorization-aware cache key.
    """

    document = {
        "schema_version": GENERATION_IDENTITY_SCHEMA_VERSION,
        "model_identity": identity.fingerprint,
        "request": asdict(request),
        "adapter_version": adapter_version,
        "effective_payload": dict(effective_payload),
    }

    serialized = json.dumps(
        document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
