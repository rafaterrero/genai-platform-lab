"""Validate the asynchronous delivery repository contract."""

from inspect import iscoroutinefunction, signature
from types import NoneType
from typing import get_type_hints

from genai_platform.domain.generation_delivery import GenerationDelivery
from genai_platform.domain.generation_delivery_repository import (
    GenerationDeliveryRepository,
)


def test_save_contract():
    method = GenerationDeliveryRepository.save

    assert iscoroutinefunction(method)
    assert list(signature(method).parameters) == [
        "self",
        "delivery",
    ]

    assert get_type_hints(method) == {
        "delivery": GenerationDelivery,
        "return": NoneType,
    }


def test_health_contract():
    method = GenerationDeliveryRepository.health

    assert iscoroutinefunction(method)
    assert list(signature(method).parameters) == ["self"]

    assert get_type_hints(method) == {
        "return": bool,
    }
