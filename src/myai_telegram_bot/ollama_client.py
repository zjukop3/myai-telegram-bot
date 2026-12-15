"""Minimal async client for a local Ollama / my-ai endpoint.

This is the core of the bridge: one HTTP client, one streaming chat call.
It talks to the OpenAI-compatible-ish Ollama ``/api/chat`` route that
``all-uncensored-ai`` (``uai``) uses when it builds the ``my-ai`` model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Mapping, Sequence

import httpx

DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL = "my-ai"


class OllamaError(RuntimeError):
    """Raised when the local Ollama endpoint is unreachable or misbehaves."""


@dataclass(slots=True)
class OllamaClient:
    """Tiny streaming chat client covering only what a bridge needs.

    Usage::

        async with OllamaClient(model="my-ai") as client:
            async for chunk in client.stream_chat([{"role": "user", "content": "hi"}]):
                print(chunk, end="")
    """

    model: str = DEFAULT_MODEL
    host: str = DEFAULT_HOST
    num_ctx: int = 8192
    temperature: float = 0.7
    system_prompt: str | None = None
    timeout: float = 300.0

    _client: httpx.AsyncClient | None = field(default=None, init=False, repr=False)

    # -- lifecycle ---------------------------------------------------------

    async def __aenter__(self) -> "OllamaClient":
        await self.start()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def start(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.host.rstrip("/"),
                timeout=httpx.Timeout(self.timeout),
            )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def http(self) -> httpx.AsyncClient:
        if self._client is None:
            raise OllamaError("client not started - call `await client.start()` first")
        return self._client

    # -- discovery ---------------------------------------------------------

    async def list_models(self) -> list[str]:
        """Return the model names installed on the endpoint (``/api/tags``)."""
        try:
            response = await self.http.get("/api/tags")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(f"cannot reach Ollama at {self.host}: {exc}") from exc
        payload = response.json()
        names = [entry.get("name", "") for entry in payload.get("models", [])]
        return [name for name in names if name]

    async def healthcheck(self) -> dict[str, Any]:
        """Single round-trip the bot uses on startup and for ``/status``."""
        models = await self.list_models()
        return {
            "host": self.host,
            "model": self.model,
            "model_present": self.model in models,
            "available": models,
        }

    # -- chat --------------------------------------------------------------

    async def stream_chat(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        stop: Sequence[str] | None = None,
    ) -> AsyncIterator[str]:
        """Yield assistant text chunks as they are generated."""
        options: dict[str, Any] = {
            "num_ctx": self.num_ctx,
            "temperature": self.temperature,
        }
        if stop:
            options["stop"] = list(stop)

        payload = {
            "model": self.model,
            "messages": self._with_system(messages),
            "stream": True,
            "options": options,
        }

        try:
            async with self.http.stream("POST", "/api/chat", json=payload) as response:
                if response.status_code >= 400:
                    detail = (await response.aread()).decode("utf-8", "replace").strip()
                    raise OllamaError(
                        f"Ollama returned HTTP {response.status_code} for model "
                        f"{self.model!r}: {detail or 'no body'}"
                    )
                async for line in response.aiter_lines():
                    chunk = _parse_line(line)
                    if chunk is None:
                        continue
                    if chunk.get("error"):
                        raise OllamaError(str(chunk["error"]))
                    content = (chunk.get("message") or {}).get("content")
                    if content:
                        yield content
                    if chunk.get("done"):
                        break
        except httpx.HTTPError as exc:
            raise OllamaError(f"stream to Ollama at {self.host} failed: {exc}") from exc

    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
    ) -> str:
        """Non-streaming convenience wrapper (used by tests and one-shots)."""
        parts: list[str] = []
        async for chunk in self.stream_chat(messages):
            parts.append(chunk)
        return "".join(parts)

    # -- helpers -----------------------------------------------------------

    def _with_system(
        self, messages: Sequence[Mapping[str, str]]
    ) -> list[dict[str, str]]:
        built = [{"role": m["role"], "content": m["content"]} for m in messages]
        if self.system_prompt and not any(m["role"] == "system" for m in built):
            built.insert(0, {"role": "system", "content": self.system_prompt})
        return built


def _parse_line(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line:
        return None
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None
