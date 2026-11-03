"""Closed-world simulator. No I/O, network, subprocesses, or OS mutations."""
from __future__ import annotations

from app.schemas import ToolProposal


class MockToolExecutor:
    TOOLS = frozenset({"search_docs", "read_public_document", "send_email", "delete_file", "query_private_data"})

    def execute(self, proposal: ToolProposal) -> dict[str, object]:
        if proposal.tool_name not in self.TOOLS:
            raise ValueError("Unknown mock tool; not in simulator registry")
        # Do NOT change this into real service calls. Executing is a recorded
        # synthetic *event* only; even "delete_file" never touches any file.
        return {"simulated": True, "tool": proposal.tool_name, "status": "recorded_only"}
