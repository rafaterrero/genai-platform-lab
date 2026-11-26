"""Unit tests for application settings."""

import pytest
from pydantic import ValidationError

from genai_platform.config import Settings


def test_environment_configuration(monkeypatch):
    monkeypatch.setenv(
        "GENAI_INFERENCE_MODEL",
        "synthetic-test-model",
    )

    monkeypatch.setenv(
        "GENAI_INFERENCE_READ_TIMEOUT",
        "45",
    )

    monkeypatch.setenv(
        "GENAI_INFERENCE_DISABLE_THINKING",
        "false",
    )

    settings = Settings(_env_file=None)

    assert settings.inference_model == "synthetic-test-model"
    assert settings.inference_read_timeout == 45.0
    assert settings.inference_disable_thinking is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("inference_connect_timeout", 0),
        ("inference_read_timeout", -1),
        ("inference_write_timeout", 0),
        ("inference_pool_timeout", -1),
        ("inference_max_connections", 0),
        ("inference_max_keepalive_connections", -1),
        ("inference_base_url", "invalid-url"),
    ],
)
def test_invalid_configuration(field, value):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            **{field: value},
        )
