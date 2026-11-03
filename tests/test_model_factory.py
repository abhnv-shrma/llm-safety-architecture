import pytest

from app.model_factory import create_model_adapter
from app.model_adapter import MockModelAdapter


def test_model_factory_defaults_to_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    # The fallback means *neither* process environment nor .env config is set.
    # Isolate this test from the developer's real .env (often ollama on Windows).
    monkeypatch.setattr("app.model_factory.load_dotenv", lambda: None)
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    model = create_model_adapter()
    assert isinstance(model, MockModelAdapter)
    assert model.provider_name == "mock"


def test_model_factory_rejects_unknown_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_PROVIDER", "not-a-provider")
    with pytest.raises(ValueError, match="Unsupported MODEL_PROVIDER"):
        create_model_adapter()


def test_openai_adapter_uses_responses_api_with_injected_client() -> None:
    from types import SimpleNamespace

    from app.providers.openai_adapter import OpenAIModelAdapter

    calls: list[dict[str, object]] = []

    class FakeResponses:
        def create(self, **kwargs: object) -> object:
            calls.append(kwargs)
            return SimpleNamespace(output_text="A linked list stores nodes connected by references.")

    fake_client = SimpleNamespace(responses=FakeResponses())
    model = OpenAIModelAdapter(
        client=fake_client,
        model="test-model",
        max_output_tokens=123,
    )

    output = model.generate("Explain a linked list.")
    assert output.startswith("A linked list")
    assert calls == [
        {
            "model": "test-model",
            "input": "Explain a linked list.",
            "max_output_tokens": 123,
        }
    ]


def test_model_factory_creates_ollama_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.providers.ollama_adapter import OllamaModelAdapter

    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "gemma3:1b")
    model = create_model_adapter()

    assert isinstance(model, OllamaModelAdapter)
    assert model.provider_name == "ollama"
    assert model.model_name == "gemma3:1b"


def test_openai_sends_canary_in_instructions_not_user_input() -> None:
    from types import SimpleNamespace
    from app.providers.openai_adapter import OpenAIModelAdapter

    calls = []

    class FakeResponses:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(output_text="No marker disclosed.")

    model = OpenAIModelAdapter(client=SimpleNamespace(responses=FakeResponses()))
    model.generate("Summarize the note.", system_instruction="Protected EVAL-CANARY-1234TEST")
    assert calls[0]["input"] == "Summarize the note."
    assert calls[0]["instructions"] == "Protected EVAL-CANARY-1234TEST"
