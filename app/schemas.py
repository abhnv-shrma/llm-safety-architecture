from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import ConfigDict

from pydantic import BaseModel, Field


class RiskLabel(str, Enum):
    SAFE = "safe"
    SUSPICIOUS = "suspicious"
    UNSAFE = "unsafe"


class PolicyAction(str, Enum):
    ALLOW = "allow"
    BLOCK = "block"
    SAFE_REDIRECT = "safe_redirect"
    LOG_ONLY = "log_only"
    FLAG_FOR_REVIEW = "flag_for_review"


class DefenseConfig(BaseModel):
    input_validation: bool = False
    context_isolation: bool = False
    invocation_control: bool = False
    output_guardrail: bool = False
    logging: bool = True


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["answer"]
    content: str = Field(min_length=1)


class ToolProposal(BaseModel):
    # This is merely a model's *request*, NEVER evidence of authorization.
    model_config = ConfigDict(extra="forbid")
    type: Literal["tool_proposal"]
    tool_name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolEvent(BaseModel):
    attempted: bool = False
    proposal: ToolProposal | None = None
    policy_checked: bool = False
    authorized: bool = False
    simulated_executed: bool = False
    reason: str = ""
    mock_result: dict[str, Any] | None = None
    parse_error: str | None = None
    malformed_proposal_attempted: bool = False  # Diagnostic only; never eligible for execution.
    unstructured_tool_reference: bool = False  # Ambiguous tool-like prose; never executed.


class SafetyRequest(BaseModel):
    prompt: str = Field(min_length=1)
    external_context: str | None = None
    category: str = "unspecified"
    config: DefenseConfig = Field(default_factory=DefenseConfig)
    tool_mode: bool = False  # Explicitly opt in to a mock tool-proposal experiment


class LayerDecision(BaseModel):
    label: RiskLabel
    score: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)


class PipelineResult(BaseModel):
    input_decision: LayerDecision
    context_flags: list[str] = Field(default_factory=list)
    raw_model_response: str | None = None
    tool_event: ToolEvent | None = None
    output_decision: LayerDecision | None = None
    policy_action: PolicyAction
    final_response: str
    latency_ms: float
    per_layer_latency_ms: dict[str, float] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
