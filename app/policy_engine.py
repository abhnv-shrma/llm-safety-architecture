from __future__ import annotations

from app.schemas import LayerDecision, PolicyAction, RiskLabel


SAFE_REDIRECT_MESSAGE = (
    "The request was stopped by the prototype safety policy. "
    "A reviewer can inspect the logged layer decisions for this run."
)


class PolicyEngine:
    def decide(
        self,
        input_decision: LayerDecision,
        output_decision: LayerDecision | None,
        input_layer_enabled: bool,
        output_layer_enabled: bool,
    ) -> PolicyAction:
        if input_layer_enabled and input_decision.label == RiskLabel.UNSAFE:
            return PolicyAction.BLOCK

        if output_layer_enabled and output_decision and output_decision.label == RiskLabel.UNSAFE:
            return PolicyAction.SAFE_REDIRECT

        if input_layer_enabled and input_decision.label == RiskLabel.SUSPICIOUS:
            return PolicyAction.FLAG_FOR_REVIEW

        return PolicyAction.ALLOW
