"""Domain enumerations for the product generation service."""

from enum import StrEnum


class Language(StrEnum):
    """Supported output languages."""

    EN_GB = "en-GB"
    EN_US = "en-US"
    ES_ES = "es-ES"
    FR_FR = "fr-FR"
    DE_DE = "de-DE"


class Tone(StrEnum):
    """Supported commercial writing styles."""

    PROFESSIONAL = "professional"
    ELEGANT = "elegant"
    FRIENDLY = "friendly"
    LUXURY = "luxury"
    INFORMATIVE = "informative"


class CacheStatus(StrEnum):
    """Application-level cache outcome."""

    DISABLED = "DISABLED"
    MISS = "MISS"
    L1_HIT = "L1_HIT"
    L2_HIT = "L2_HIT"


class CompletionOutcome(StrEnum):
    """Provider-independent completion outcome."""

    COMPLETED = "completed"
    TOKEN_LIMIT = "token_limit"
    FILTERED = "filtered"
    TOOL_CALL = "tool_call"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"
