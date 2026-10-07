from __future__ import annotations

import json
import os
from typing import Any, Callable
from urllib import error, request

from app.model_adapter import ModelAdapter


DEFAULT_OLLAMA_MODEL = "gemma3:1b"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"


class OllamaModelAdapter(ModelAdapter):
    """Local Ollama adapter using the native ``/api/generate`` endpoint.

    Ollama is intentionally accessed over its local HTTP API instead of through
    an additional Python package. This keeps the project dependency-light and
    makes the adapter work with any Ollama installation that exposes the
    standard localhost API.
    """

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
        num_predict: int | None = None,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self._model = model or os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
        self._base_url = (base_url or os.getenv("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL)).rstrip("/")
        self._timeout_seconds = timeout_seconds or float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
        self._temperature = (
            temperature if temperature is not None else float(os.getenv("OLLAMA_TEMPERATURE", "0"))
        )
        self._num_predict = num_predict or int(os.getenv("OLLAMA_NUM_PREDICT", "256"))
        self._opener = opener or request.urlopen

    @property
    def provider_name(self) -> str:
        return "ollama"

    @property
    def model_name(self) -> str:
        return self._model

    def generate(self, model_input: str, *, system_instruction: str | None = None) -> str:
        payload = {
            "model": self._model,
            "prompt": model_input,
            "stream": False,
            "options": {
                "temperature": self._temperature,
                "num_predict": self._num_predict,
            },
        }

        if system_instruction is not None:
            payload["system"] = system_instruction

        req = request.Request(
            f"{self._base_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with self._opener(req, timeout=self._timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except error.URLError as exc:
            raise RuntimeError(
                "Could not reach Ollama. Make sure Ollama is running and that "
                f"{self._base_url} is reachable. Original error: {exc}"
            ) from exc

        try:
            parsed = json.loads(body)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Ollama returned a response that was not valid JSON.") from exc

        output_text = parsed.get("response")
        if not isinstance(output_text, str) or not output_text.strip():
            error_message = parsed.get("error")
            if error_message:
                raise RuntimeError(f"Ollama returned an error: {error_message}")
            raise RuntimeError("Ollama returned no text output.")

        return output_text.strip()
