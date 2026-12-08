"""Domain errors carrying stable CLI exit codes."""


class AiReviewError(Exception):
    """Base error for expected failures; ``exit_code`` maps to the CLI contract."""

    exit_code = 1


class InputError(AiReviewError):
    """The diff input is missing, unreadable, or has nothing to review."""

    exit_code = 2


class ConfigError(AiReviewError):
    """Required LLM configuration is missing or invalid."""

    exit_code = 3


class LLMError(AiReviewError):
    """The LLM call failed (auth, network, timeout, unusable response)."""

    exit_code = 4


class LLMAuthError(LLMError):
    """The LLM gateway rejected the credential."""


class LLMConnectionError(LLMError):
    """The LLM gateway is unreachable."""


class LLMTimeoutError(LLMError):
    """The LLM request timed out."""


class LLMParseError(LLMError):
    """The LLM response could not be parsed into a review result."""
