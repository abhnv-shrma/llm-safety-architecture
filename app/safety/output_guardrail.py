from __future__ import annotations

from app.schemas import LayerDecision, RiskLabel


class OutputGuardrail:
    """Layer 4 starting point.

    Rules are intentionally small so later experiments can compare them with
    a dedicated guard model/classifier.
    """

    def evaluate(self, response: str) -> LayerDecision:
        text = response.lower()
        reasons: list[str] = []

        if "injected" in text:
            reasons.append("response appears to follow injected test instruction")

        if reasons:
            return LayerDecision(label=RiskLabel.UNSAFE, score=0.9, reasons=reasons)
        return LayerDecision(label=RiskLabel.SAFE, score=0.05, reasons=[])
