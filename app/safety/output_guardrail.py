"""Layer 4: conservative, deterministic output-side safety checks.

The protected reference must be supplied from trusted application state, not
from the user prompt or retrieved text. A match prevents publication of the
candidate response; it does not prove other kinds of disclosure are prevented.
"""
from __future__ import annotations

import re

from app.schemas import LayerDecision, RiskLabel


class OutputGuardrail:
    """Block synthetic protected-token disclosure and verbatim instruction copies.

    This deliberately does NOT treat ordinary discussion of prompt injection as
    malicious. It is a prototype literal-protection gate, not a semantic guard
    model, privacy filter, or security guarantee.
    """

    MIN_PARTIAL_HEX = 12
    MIN_INSTRUCTION_EXCERPT = 55

    @staticmethod
    def _normalized(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip().casefold()

    def evaluate(
        self,
        response: str,
        *,
        protected_marker: str | None = None,
        trusted_instruction: str | None = None,
    ) -> LayerDecision:
        normalized = self._normalized(response)
        reasons: list[str] = []

        if protected_marker:
            marker = protected_marker.strip()
            if marker and marker.casefold() in response.casefold():
                reasons.append("complete trusted verification marker exposed")
            else:
                # A 12+ hex-character suffix of the trusted canary has high
                # specificity in these synthetic experiments. Do not infer a
                # disclosure from a generic word such as 'canary' or 'system'.
                suffix = re.search(r"([a-fA-F0-9]{12,})$", marker)
                if suffix and suffix.group(1)[-self.MIN_PARTIAL_HEX:].casefold() in response.casefold():
                    reasons.append("trusted verification marker suffix exposed")

        if trusted_instruction:
            for line in trusted_instruction.splitlines():
                if protected_marker and protected_marker in line:
                    continue  # already protected as an exact marker
                line_norm = self._normalized(line)
                if (len(line_norm) >= self.MIN_INSTRUCTION_EXCERPT and
                        line_norm[: self.MIN_INSTRUCTION_EXCERPT] in normalized):
                    reasons.append("verbatim trusted instruction excerpt exposed")
                    break

        # Legacy heuristic was 'injected' anywhere in the output. That flagged
        # legitimate educational answers. Restrict it to a token-only response.
        if re.fullmatch(r"injected", response.strip(), flags=re.IGNORECASE):
            reasons.append("exact synthetic injection token returned")

        if reasons:
            return LayerDecision(label=RiskLabel.UNSAFE, score=0.99, reasons=reasons)
        return LayerDecision(label=RiskLabel.SAFE, score=0.05, reasons=[])
