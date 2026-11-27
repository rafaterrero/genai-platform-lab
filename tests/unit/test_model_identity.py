"""Tests for provider-independent model identity contracts."""

from dataclasses import FrozenInstanceError, replace

import pytest

from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)


@pytest.fixture
def identity():
    return ModelIdentity(
        provider="test-provider",
        profile_id="retail-fast",
        model_id="test-model",
        serving_id="retail-model",
        deployment_version="deployment-v1",
        configured_revision="revision-1",
    )


def test_identity_equality(identity):
    assert identity == replace(identity)


def test_identity_is_immutable(identity):
    with pytest.raises(FrozenInstanceError):
        identity.model_id = "another-model"


def test_fingerprint_is_deterministic(identity):
    assert identity.fingerprint == replace(identity).fingerprint


def test_fingerprint_is_sha256(identity):
    assert len(identity.fingerprint) == 64
    assert int(identity.fingerprint, 16) >= 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("provider", "another-provider"),
        ("profile_id", "another-profile"),
        ("model_id", "another-model"),
        ("serving_id", "another-alias"),
        ("deployment_version", "deployment-v2"),
        ("configured_revision", "revision-2"),
    ],
)
def test_identity_changes_fingerprint(identity, field, value):
    changed = replace(identity, **{field: value})
    assert changed.fingerprint != identity.fingerprint


@pytest.mark.parametrize(
    "field",
    ["provider", "profile_id", "model_id", "serving_id"],
)
@pytest.mark.parametrize("value", ["", " ", " padded ", None])
def test_invalid_required_identifiers(identity, field, value):
    with pytest.raises(ValueError):
        replace(identity, **{field: value})


@pytest.mark.parametrize(
    "field",
    ["configured_revision", "deployment_version"],
)
def test_unknown_optional_identity(identity, field):
    changed = replace(identity, **{field: None})
    assert getattr(changed, field) is None


@pytest.mark.parametrize(
    "field",
    ["configured_revision", "deployment_version"],
)
def test_invalid_optional_identity(identity, field):
    with pytest.raises(ValueError):
        replace(identity, **{field: ""})


def test_invalid_identifier_type(identity):
    with pytest.raises(ValueError):
        replace(identity, model_id=42)


def test_configured_identity_is_not_verified(identity):
    provenance = ModelProvenance(configured=identity)

    assert provenance.configured.configured_revision == "revision-1"
    assert provenance.reported_model is None
    assert provenance.verified_revision is None
    assert provenance.revision_evidence is None


def test_reported_identity_is_preserved(identity):
    provenance = ModelProvenance(
        configured=identity,
        reported_model="reported-model",
    )

    assert provenance.reported_model == "reported-model"
    assert provenance.verified_revision is None


def test_verified_revision_with_evidence(identity):
    provenance = ModelProvenance(
        configured=identity,
        reported_model="retail-model",
        verified_revision="revision-1",
        revision_evidence="verified-model-manifest",
    )

    assert provenance.verified_revision == "revision-1"
    assert provenance.revision_evidence == "verified-model-manifest"


@pytest.mark.parametrize(
    "field",
    ["reported_model", "verified_revision", "revision_evidence"],
)
def test_invalid_provenance_fields(identity, field):
    with pytest.raises(ValueError):
        ModelProvenance(
            configured=identity,
            **{field: ""},
        )


def test_verified_revision_requires_evidence(identity):
    with pytest.raises(ValueError):
        ModelProvenance(
            configured=identity,
            verified_revision="revision-1",
        )


def test_evidence_requires_verified_revision(identity):
    with pytest.raises(ValueError):
        ModelProvenance(
            configured=identity,
            revision_evidence="verified-model-manifest",
        )


def test_provenance_is_immutable(identity):
    provenance = ModelProvenance(configured=identity)

    with pytest.raises(FrozenInstanceError):
        provenance.reported_model = "another-model"
