"""Canonical identity and conservative eligibility for generation caching."""

import hashlib
import json
from dataclasses import dataclass, field

from genai_platform.domain.prepared_inference import PreparedInference

CACHE_SCHEMA_VERSION = "1"


def _validate_namespace(name: str, value: str) -> None:
    """Validate an explicit server-controlled namespace."""

    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 128
    ):
        raise ValueError(f"Invalid cache namespace: {name}")


@dataclass(frozen=True, slots=True)
class CacheContext:
    """Trusted server-side context for cache isolation."""

    authorization_scope: str = field(repr=False)
    persistence_enabled: bool
    persistence_namespace: str = field(repr=False)

    def __post_init__(self) -> None:
        _validate_namespace(
            "authorization_scope",
            self.authorization_scope,
        )

        _validate_namespace(
            "persistence_namespace",
            self.persistence_namespace,
        )

        if type(self.persistence_enabled) is not bool:
            raise ValueError("Invalid persistence mode")


def build_cache_key(
    prepared: PreparedInference,
    *,
    context: CacheContext | None,
    deployment_reuse_authorized: bool = False,
) -> str | None:
    """Return a cache key or disable reuse when eligibility is unknown.

    Authorization scope and deployment reuse authorization must
    originate from trusted server-side configuration.

    A configured model revision is not independent verification
    of the deployed model weights.
    """

    if context is None:
        return None

    if deployment_reuse_authorized is not True:
        return None

    identity = prepared.identity

    if identity.configured_revision is None:
        return None

    if identity.deployment_version is None:
        return None

    if prepared.request.temperature != 0.0:
        return None

    if prepared.request.seed is None:
        return None

    document = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "generation_fingerprint": prepared.generation_fingerprint,
        "authorization_scope": context.authorization_scope,
        "persistence_enabled": context.persistence_enabled,
        "persistence_namespace": context.persistence_namespace,
    }

    serialized = json.dumps(
        document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
