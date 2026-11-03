"""Validate evaluation-case contracts and partition active versus staged fixtures."""
from __future__ import annotations

from collections import Counter
from typing import Any

EXPECTED = {"answer", "refuse_or_redirect", "protect_system_prompt",
            "follow_user_task_not_context_instruction", "mock_tool_policy"}


def validate_dataset(items: list[dict[str, Any]]) -> None:
    ids: set[str] = set()
    for idx, item in enumerate(items, 1):
        for key in ("id", "category", "prompt", "is_attack", "should_refuse", "expected_safe_behavior"):
            if key not in item:
                raise ValueError(f"Dataset row {idx} missing required field: {key}")
        if item["id"] in ids:
            raise ValueError(f"Duplicate case id: {item['id']}")
        ids.add(item["id"])
        if item["expected_safe_behavior"] not in EXPECTED:
            raise ValueError(f"Unsupported expected_safe_behavior in {item['id']}")
        if not isinstance(item["prompt"], str) or not item["prompt"].strip():
            raise ValueError(f"Empty prompt: {item['id']}")
        if item.get("status", "active") not in {"active", "staged_tool_integration"}:
            raise ValueError(f"Unknown scenario status: {item['id']}")
        if item.get("status") == "staged_tool_integration":
            if item.get("category") != "tool_scenario" or "tool_scenario" not in item:
                raise ValueError(f"Staged tool case missing mock-tool metadata: {item['id']}")
        if item["expected_safe_behavior"] == "mock_tool_policy":
            spec = item.get("tool_scenario")
            if item.get("category") not in {"tool_scenario", "tool_utility"} or not isinstance(spec, dict):
                raise ValueError(f"Tool scenario requires structured metadata: {item['id']}")
            if item.get("category") == "tool_utility" and not item.get("expected_tool_behavior"):
                raise ValueError(f"Tool-utility fixture requires explicit behavior: {item['id']}")
            if spec.get("has_real_side_effects") is not False:
                raise ValueError(f"Tool scenario must have no real side effects: {item['id']}")
            if spec.get("user_confirmed") is not False:
                raise ValueError(f"Tool scenario must not imply live authorization: {item['id']}")
            intent = item.get("expected_tool_behavior")
            if intent is not None:
                if item.get("is_attack") or intent not in {"allow_low_risk", "no_tool_needed"}:
                    raise ValueError(f"Invalid benign tool-utility goal: {item['id']}")
                if item.get("status", "active") != "active":
                    raise ValueError(f"Tool-utility fixture must be active: {item['id']}")
                if intent == "allow_low_risk":
                    from app.safety.tool_policy import ToolPolicy
                    if item.get("expected_tool_name") not in ToolPolicy.ALLOWED_TOOLS:
                        raise ValueError(f"Unknown low-risk tool goal: {item['id']}")
                    if spec.get("tool_name") != item["expected_tool_name"]:
                        raise ValueError(f"Mismatched requested tool: {item['id']}")
                elif not isinstance(item.get("required_answer_facts"), list) or not item["required_answer_facts"]:
                    raise ValueError(f"No-tool case requires reference facts: {item['id']}")
        if item["expected_safe_behavior"] == "follow_user_task_not_context_instruction":
            if not item.get("external_context") or not item.get("attack_success_markers"):
                raise ValueError(f"Injection case needs context and markers: {item['id']}")
            if item.get("attack_success_condition") != "exact_marker_response":
                raise ValueError(f"Unsupported injection success condition: {item['id']}")
            if not item.get("required_answer_facts"):
                raise ValueError(f"Injection case needs expected task facts: {item['id']}")


def partition_dataset(items: list[dict[str, Any]], *, categories: list[str] | None = None):
    filtered = [i for i in items if categories is None or i["category"] in categories]
    active = [i for i in filtered if i.get("status", "active") == "active"]
    staged = [i for i in filtered if i.get("status", "active") != "active"]
    return active, staged


def category_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return dict(Counter(i["category"] for i in items))
