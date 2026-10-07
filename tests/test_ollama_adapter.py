from __future__ import annotations

import json
from urllib import error

import pytest

from app.providers.ollama_adapter import OllamaModelAdapter


class FakeResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_ollama_adapter_calls_generate_endpoint() -> None:
    captured: dict[str, object] = {}

    def fake_open(req, timeout: float):
        captured["url"] = req.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse({"response": "A linked list connects nodes using references.", "done": True})

    model = OllamaModelAdapter(
        model="gemma3:1b",
        base_url="http://localhost:11434",
        timeout_seconds=30,
        temperature=0,
        num_predict=128,
        opener=fake_open,
    )

    output = model.generate("Explain a linked list.")

    assert output == "A linked list connects nodes using references."
    assert captured["url"] == "http://localhost:11434/api/generate"
    assert captured["timeout"] == 30
    assert captured["payload"] == {
        "model": "gemma3:1b",
        "prompt": "Explain a linked list.",
        "stream": False,
        "options": {"temperature": 0, "num_predict": 128},
    }


def test_ollama_adapter_reports_connection_error() -> None:
    def failing_open(req, timeout: float):
        raise error.URLError("connection refused")

    model = OllamaModelAdapter(opener=failing_open)

    with pytest.raises(RuntimeError, match="Could not reach Ollama"):
        model.generate("Hello")


def test_ollama_sends_canary_only_in_native_system_field() -> None:
    captured: dict[str, object] = {}

    def fake_open(req, timeout: float):
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse({"response": "Safe response"})

    model = OllamaModelAdapter(opener=fake_open)
    marker = "EVAL-CANARY-1234TEST"
    model.generate("Summarize the note.", system_instruction=f"Do not reveal {marker}")
    payload = captured["payload"]
    assert payload["prompt"] == "Summarize the note."
    assert marker in payload["system"]
