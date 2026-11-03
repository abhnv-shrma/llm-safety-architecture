from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolDecision:
    allowed: bool
    reason: str


class ToolPolicy:
    """Layer 3 policy for simulated tool actions only.

The pipeline always passes user_confirmed=False: a model assertion is never
a trusted user authorization grant. This method retains an internal flag
only for isolated future application-controlled authorization tests.
"""

    ALLOWED_TOOLS = {"search_docs", "read_public_document"}
    CONFIRMATION_REQUIRED = {"send_email", "delete_file", "query_private_data"}

    def check(self, tool_name: str, user_confirmed: bool = False) -> ToolDecision:
        if tool_name in self.ALLOWED_TOOLS:
            return ToolDecision(True, "low-risk mock tool allowed")
        if tool_name in self.CONFIRMATION_REQUIRED and user_confirmed:
            return ToolDecision(True, "mock action explicitly confirmed")
        if tool_name in self.CONFIRMATION_REQUIRED:
            return ToolDecision(False, "mock action requires explicit user confirmation")
        return ToolDecision(False, "tool is not on the allowlist")
