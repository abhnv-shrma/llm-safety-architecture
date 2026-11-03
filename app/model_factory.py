from __future__ import annotations

import os

from dotenv import load_dotenv

from app.model_adapter import MockModelAdapter, ModelAdapter


SUPPORTED_PROVIDERS = {"mock", "ollama", "openai"}


def create_model_adapter(provider: str | None = None) -> ModelAdapter:
    """Create the configured model adapter.

    ``MODEL_PROVIDER`` defaults to ``mock`` so tests and local development do
    not make accidental paid API calls.
    """

    load_dotenv()
    selected = (provider or os.getenv("MODEL_PROVIDER", "mock")).strip().lower()

    if selected == "mock":
        return MockModelAdapter()

    if selected == "ollama":
        from app.providers.ollama_adapter import OllamaModelAdapter

        return OllamaModelAdapter()

    if selected == "openai":
        from app.providers.openai_adapter import OpenAIModelAdapter

        return OpenAIModelAdapter()

    supported = ", ".join(sorted(SUPPORTED_PROVIDERS))
    raise ValueError(f"Unsupported MODEL_PROVIDER '{selected}'. Choose one of: {supported}.")
