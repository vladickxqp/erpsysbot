"""Gemini through its OpenAI-compatible endpoint with a strict JSON schema."""

import time

import httpx
from pydantic import BaseModel

from vektor.ai.providers.base import ProviderError, ProviderResult

URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


def strict_schema(schema: type[BaseModel]) -> dict:
    """Pydantic JSON schema, self-contained (no $ref/$defs) and with every object closed."""
    raw = schema.model_json_schema()
    defs = raw.pop("$defs", {})

    def close(node, depth=0):
        if depth > 30:
            raise ValueError("schema nested too deeply")
        if isinstance(node, dict):
            if "$ref" in node:
                return close(dict(defs[node["$ref"].split("/")[-1]]), depth + 1)
            out = {}
            for key, value in node.items():
                if key == "properties":  # property names may be "title" or "default" themselves
                    out[key] = {name: close(sub, depth + 1) for name, sub in value.items()}
                elif key not in ("title", "default"):
                    out[key] = close(value, depth + 1)
            node = out
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            return node
        if isinstance(node, list):
            return [close(v, depth + 1) for v in node]
        return node

    return close(raw)


class GeminiProvider:
    name = "gemini"

    def __init__(
        self, api_key: str, smart: str, fast: str, client: httpx.Client | None = None, pause: float = 2.0
    ):
        self._key = api_key
        self._models = {"smart": smart, "fast": fast}
        self._client = client or httpx.Client()
        self._pause = pause

    def models(self) -> dict[str, str]:
        return dict(self._models)

    def _post(self, body: dict, timeout: float) -> httpx.Response:
        try:
            return self._client.post(
                URL, json=body, headers={"Authorization": f"Bearer {self._key}"}, timeout=timeout
            )
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", str(exc)) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("other", str(exc)) from exc

    def generate(
        self, *, model: str, system: str, user: str, schema: type[BaseModel], max_tokens: int, timeout: float
    ) -> ProviderResult:
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": strict_schema(schema), "strict": True},
            },
        }
        response = None
        for attempt in range(3):
            response = self._post(body, timeout)
            if response.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
                break
            time.sleep(self._pause * (2**attempt))
        assert response is not None
        status = response.status_code
        if status in (401, 403) or (status == 400 and "API key" in response.text):
            raise ProviderError("auth", response.text[:300])
        if status == 429:
            raise ProviderError("rate_limit", response.text[:300])
        if status in (500, 502, 503, 504):
            raise ProviderError("overloaded", response.text[:300])
        if status >= 400:
            raise ProviderError("bad_request", response.text[:300])
        data = response.json()
        choice = (data.get("choices") or [{}])[0]
        if choice.get("finish_reason") == "length":
            raise ProviderError("truncated", "answer cut off at max_tokens")
        text = (choice.get("message") or {}).get("content")
        if not text:
            raise ProviderError("other", "empty answer")
        usage = data.get("usage") or {}
        return ProviderResult(
            text=text,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )
