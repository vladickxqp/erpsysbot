"""What every AI provider adapter offers to the gateway."""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel

ErrorKind = Literal[
    "auth", "rate_limit", "overloaded", "timeout", "bad_request", "refusal", "truncated", "other"
]
# Worth trying again (later, or with the fallback provider).
TRANSIENT: set[str] = {"rate_limit", "overloaded", "timeout", "other"}


class ProviderError(Exception):
    def __init__(self, kind: ErrorKind, message: str = "", retry_after: float | None = None):
        super().__init__(message or kind)
        self.kind = kind
        self.retry_after = retry_after


@dataclass
class ProviderResult:
    text: str
    input_tokens: int
    output_tokens: int


class Provider(Protocol):
    name: str

    def models(self) -> dict[str, str]:
        """{"smart": model id, "fast": model id}"""
        ...

    def generate(
        self, *, model: str, system: str, user: str, schema: type[BaseModel], max_tokens: int, timeout: float
    ) -> ProviderResult:
        """Return JSON text that should match `schema`; raise ProviderError on failure."""
        ...
