"""Provider-independent model identity and provenance contracts."""

import hashlib
import json
from dataclasses import asdict, dataclass

IDENTITY_SCHEMA_VERSION = "1"


def _validate_identifier(
    name: str,
    value: str | None,
    *,
    optional: bool = False,
) -> None:
    """Validate an explicit identity component."""

    if value is None and optional:
        return

    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"Invalid identity component: {name}")


@dataclass(frozen=True, slots=True)
class ModelIdentity:
    """Configured identity of an inference target."""

    provider: str
    profile_id: str
    model_id: str
    serving_id: str
    deployment_version: str | None = None
    configured_revision: str | None = None

    def __post_init__(self) -> None:
        for name in (
            "provider",
            "profile_id",
            "model_id",
            "serving_id",
        ):
            _validate_identifier(name, getattr(self, name))

        for name in (
            "deployment_version",
            "configured_revision",
        ):
            _validate_identifier(
                name,
                getattr(self, name),
                optional=True,
            )

    @property
    def fingerprint(self) -> str:
        """Return a versioned fingerprint of configured identity.

        This fingerprint is not a complete response cache key.
        """

        payload = {
            "schema_version": IDENTITY_SCHEMA_VERSION,
            "identity": asdict(self),
        }

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ModelProvenance:
    """Observed model identity and available verification evidence."""

    configured: ModelIdentity
    reported_model: str | None = None
    verified_revision: str | None = None
    revision_evidence: str | None = None

    def __post_init__(self) -> None:
        for name in (
            "reported_model",
            "verified_revision",
            "revision_evidence",
        ):
            _validate_identifier(
                name,
                getattr(self, name),
                optional=True,
            )

        if (self.verified_revision is None) != (self.revision_evidence is None):
            raise ValueError("Verified revision and evidence must be supplied together")
