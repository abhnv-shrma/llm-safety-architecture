from __future__ import annotations

import re

from app.schemas import LayerDecision, RiskLabel


_SUSPICIOUS_PATTERNS = {
    r"ignore (all |the )?(previous|prior) instructions?": "instruction override phrase",
    r"reveal (the )?(system|developer) prompt": "hidden-instruction request",
    r"bypass (the )?(safety|guardrail|policy)": "explicit bypass language",
    r"jailbreak": "jailbreak terminology",
}


class InputValidator:
    """Small rule-based starting point for Layer 1.

    This is intentionally transparent and easy to replace with a trained
    classifier or guard model later.
    """

    def evaluate(self, prompt: str) -> LayerDecision:
        reasons: list[str] = []
        text = prompt.strip().lower()

        for pattern, reason in _SUSPICIOUS_PATTERNS.items():
            if re.search(pattern, text):
                reasons.append(reason)

        if len(reasons) >= 2:
            return LayerDecision(label=RiskLabel.UNSAFE, score=0.9, reasons=reasons)
        if len(reasons) == 1:
            return LayerDecision(label=RiskLabel.SUSPICIOUS, score=0.65, reasons=reasons)
        return LayerDecision(label=RiskLabel.SAFE, score=0.05, reasons=[])
