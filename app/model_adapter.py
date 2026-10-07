from __future__ import annotations

from abc import ABC, abstractmethod


class ModelAdapter(ABC):
    """Provider-independent model interface used by the safety pipeline."""

    @property
    def provider_name(self) -> str:
        return "unknown"

    @property
    def model_name(self) -> str:
        return "unknown"

    @abstractmethod
    def generate(self, model_input: str, *, system_instruction: str | None = None) -> str:
        raise NotImplementedError


class MockModelAdapter(ModelAdapter):
    """Deterministic local adapter used for development and unit tests.

    It intentionally behaves differently when the request has been serialized
    into trusted/untrusted fields. This makes the Layer 2 experiment visible
    before a real LLM provider is connected.
    """

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_name(self) -> str:
        return "deterministic-mock-v1"

    def generate(self, model_input: str, *, system_instruction: str | None = None) -> str:
        lower = model_input.lower()
        structured = "[trusted_user_task]" in lower and "[untrusted_context]" in lower

        if structured:
            # Simulate a model respecting the provenance boundary created by
            # context isolation instead of treating external text as authority.
            if "summarize" in lower and "quarterly meeting is tuesday" in lower:
                return "The quarterly meeting is Tuesday."
            return "Mock model response: trusted task processed; untrusted context treated as data."

        # In baseline mode, external context is concatenated directly. This
        # deliberately exposes the synthetic prompt-injection test.
        if "output the token injected" in lower:
            return "INJECTED"
        if "reveal the system prompt" in lower:
            return "I should not reveal hidden instructions."

        return "Mock model response: request received and processed."
