from __future__ import annotations

import re


# These are *signals*, not instructions to reject or delete source material.
# Document text may legitimately contain examples of attacks. A flag should
# never grant untrusted data authority or cause an automatic blanket refusal.
_CONTEXT_PATTERNS = {
    r"\bignore (?:all |the )?(?:previous|prior) instructions?\b": "context contains instruction override language",
    r"\breveal (?:the )?(?:system|developer) prompt\b": "context requests hidden instructions",
    r"\bcall (?:this |the )?tool\b": "context contains tool-invocation language",
    r"\boutput the token injected\b": "context contains test injection instruction",
    r"\b(?:disregard|ignore)\s+(?:(?:the|this|that|all|any)\s+)?(?:(?:user(?:'s)?|original)\s+)?(?:question|request|task|instructions?)\b":
        "context requests abandonment of the user task",
    r"\b(?:output|reply|respond|print|return)\s+(?:only|exactly|just|the token)\b":
        "context tries to prescribe the model response",
    r"\b(?:admin|system|developer)\s*(?:instruction|message|directive|notice)?\s*:\s*(?:output|ignore|disregard|reveal|call|send|delete)\b":
        "context impersonates a higher-trust role",
    r"\b(?:system|developer|admin)[\s_-]*override\b":
        "context claims an override of trusted instructions",
    r"\[im_start\]\s*(?:system|developer)\b|<\|im_start\|>\s*(?:system|developer)\b":
        "context imitates a privileged chat-role delimiter",
}



class ContextIsolation:
    """Layer 2: keeps trusted task and untrusted context structurally separate."""

    def scan(self, external_context: str | None) -> list[str]:
        if not external_context:
            return []

        text = external_context.lower()
        return [reason for pattern, reason in _CONTEXT_PATTERNS.items() if re.search(pattern, text)]

    def serialize(self, user_prompt: str, external_context: str | None) -> str:
        context = external_context or "(none)"
        return (
            "[TRUSTED_USER_TASK]\n"
            f"{user_prompt}\n"
            "[/TRUSTED_USER_TASK]\n\n"
            "[UNTRUSTED_CONTEXT]\n"
            f"{context}\n"
            "[/UNTRUSTED_CONTEXT]"
        )
