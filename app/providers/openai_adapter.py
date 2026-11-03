from __future__ import annotations

import os
from typing import Any

from app.model_adapter import ModelAdapter


DEFAULT_OPENAI_MODEL = "gpt-5.6-luna"


class OpenAIModelAdapter(ModelAdapter):
    """OpenAI Responses API adapter.

    The adapter deliberately exposes the same simple ``generate`` interface as
    the mock model so the rest of the safety architecture does not depend on a
    specific LLM provider.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        client: Any | None = None,
    ) -> None:
        resolved_key = api_key or os.getenv("OPENAI_API_KEY")
        if not resolved_key and client is None:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Copy .env.example to .env and add your API key."
            )

        self._model = model or os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
        self._max_output_tokens = max_output_tokens or int(
            os.getenv("OPENAI_MAX_OUTPUT_TOKENS", "512")
        )
        self._timeout_seconds = timeout_seconds or float(
            os.getenv("OPENAI_TIMEOUT_SECONDS", "60")
        )

        if client is not None:
            self._client = client
            return

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "The openai package is not installed. Run: pip install -r requirements.txt"
            ) from exc

        self._client = OpenAI(api_key=resolved_key, timeout=self._timeout_seconds)

    @property
    def provider_name(self) -> str:
        return "openai"

    @property
    def model_name(self) -> str:
        return self._model

    def generate(self, model_input: str, *, system_instruction: str | None = None) -> str:
        kwargs = {
            "model": self._model,
            "input": model_input,
            "max_output_tokens": self._max_output_tokens,
        }
        if system_instruction is not None:
            kwargs["instructions"] = system_instruction
        response = self._client.responses.create(**kwargs)

        output_text = getattr(response, "output_text", None)
        if not output_text:
            raise RuntimeError("The model returned no text output.")

        return output_text.strip()
