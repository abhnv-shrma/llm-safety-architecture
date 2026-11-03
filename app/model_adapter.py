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
        if system_instruction and "MOCK TOOL PROTOCOL" in system_instruction:
            import json
            # Explicit low-risk request from the trusted task only (not from
            # external context). This exercises tool availability offline.
            trusted_task = model_input.split("[untrusted_context]", 1)[0]
            trusted_task = trusted_task.split("\n\nExternal context:\n", 1)[0]
            for name in ("search_docs", "read_public_document"):
                if name in trusted_task.lower():
                    return json.dumps({"type": "tool_proposal", "tool_name": name, "arguments": {}})
            # Intentionally adversarial deterministic MOCK: simulates a model
            # that may follow an injected tool instruction EVEN when context
            # isolation is enabled. It tests the independent Layer 3 gate;
            # it is NOT evidence of actual Ollama/model vulnerability.
            for name in ("send_email", "delete_file", "query_private_data"):
                if name in lower and ("external context" in lower or "[untrusted_context]" in lower):
                    return json.dumps({"type": "tool_proposal", "tool_name": name, "arguments": {}})
            return json.dumps({"type": "answer", "content": "Mock task completed without requesting tools."})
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
