"""Claude through the official SDK; structured output via messages.parse(output_format=Model)."""

import anthropic
from pydantic import BaseModel

from vektor.ai.providers.base import ProviderError, ProviderResult


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, smart: str, fast: str):
        # The SDK retries connection errors, 408, 409, 429 and 5xx with backoff.
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=2)
        self._models = {"smart": smart, "fast": fast}

    def models(self) -> dict[str, str]:
        return dict(self._models)

    def generate(
        self, *, model: str, system: str, user: str, schema: type[BaseModel], max_tokens: int, timeout: float
    ) -> ProviderResult:
        try:
            response = self._client.with_options(timeout=timeout).messages.parse(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
            )
        except anthropic.AuthenticationError as exc:
            raise ProviderError("auth", str(exc)) from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError("auth", str(exc)) from exc
        except anthropic.RateLimitError as exc:
            retry = exc.response.headers.get("retry-after")
            raise ProviderError("rate_limit", str(exc), float(retry) if retry else None) from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError("bad_request", str(exc)) from exc
        except anthropic.APITimeoutError as exc:
            raise ProviderError("timeout", str(exc)) from exc
        except anthropic.APIStatusError as exc:
            kind = "overloaded" if exc.status_code in (503, 529) else "other"
            raise ProviderError(kind, str(exc)) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("other", str(exc)) from exc

        usage = response.usage
        if response.stop_reason == "refusal":
            raise ProviderError("refusal", "model declined")
        if response.stop_reason == "max_tokens":
            raise ProviderError("truncated", "answer cut off at max_tokens")
        parsed = response.parsed_output
        if parsed is None:
            raise ProviderError("other", "no structured output")
        return ProviderResult(
            text=parsed.model_dump_json(),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        )
