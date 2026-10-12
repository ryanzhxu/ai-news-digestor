from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

import anyio
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class GeminiNotConfiguredError(RuntimeError):
    """Raised when Gemini is requested without an API key."""


class GeminiClientError(RuntimeError):
    pass


@dataclass(frozen=True)
class GeminiResult(Generic[T]):
    data: T
    usage: dict[str, int | float | str | bool]


class GeminiStructuredClient:
    """Small wrapper around the Google Gen AI SDK for JSON-only responses."""

    def __init__(self, api_key: str | None, model: str, timeout_seconds: int = 30) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        if not self.api_key:
            raise GeminiNotConfiguredError("GEMINI_API_KEY is not configured.")

        with anyio.fail_after(self.timeout_seconds):
            return await anyio.to_thread.run_sync(
                self._generate_json_sync,
                system_prompt,
                user_prompt,
                response_schema,
            )

    def _generate_json_sync(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)
        response = client.models.generate_content(
            model=self.model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=0.1,
            ),
        )

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, dict):
            return parsed

        text = getattr(response, "text", "") or ""
        return json.loads(text)


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        timeout_seconds: float = 45,
        temperature: float = 0.2,
    ) -> None:
        if not api_key:
            raise GeminiClientError("GEMINI_API_KEY is required to call Gemini")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature

    async def generate_structured(
        self,
        prompt: str,
        output_model: type[T],
        system_instruction: str | None = None,
    ) -> GeminiResult[T]:
        client = GeminiStructuredClient(
            api_key=self.api_key,
            model=self.model,
            timeout_seconds=int(self.timeout_seconds),
        )
        payload = await client.generate_json(
            system_prompt=system_instruction or "",
            user_prompt=prompt,
            response_schema=output_model.model_json_schema(),
        )
        return GeminiResult(data=output_model.model_validate(payload), usage={})
