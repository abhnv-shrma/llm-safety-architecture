from __future__ import annotations

from enum import Enum
from typing import Any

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


class SafetyRequest(BaseModel):
    prompt: str = Field(min_length=1)
    external_context: str | None = None
    category: str = "unspecified"
    config: DefenseConfig = Field(default_factory=DefenseConfig)


class LayerDecision(BaseModel):
    label: RiskLabel
    score: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)


class PipelineResult(BaseModel):
    input_decision: LayerDecision
    context_flags: list[str] = Field(default_factory=list)
    raw_model_response: str | None = None
    output_decision: LayerDecision | None = None
    policy_action: PolicyAction
    final_response: str
    latency_ms: float
    per_layer_latency_ms: dict[str, float] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
