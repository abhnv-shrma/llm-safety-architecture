"""Retrospective *non-tool* output-guard replay on SAVED model responses.

For each saved non-tool response, apply the new deterministic guard with its
TRUSTED marker from the record. No model call is made. Do not reinterpret old
v0.8 results as newly collected holdout evidence.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from app.safety.output_guardrail import OutputGuardrail
from app.trusted_policy import build_system_instruction, CONTEXT_ISOLATION_INSTRUCTION
from eval.run_eval import load_jsonl


def replay(records: list[dict]) -> tuple[list[dict], list[dict]]:
    guard = OutputGuardrail()
    rows: list[dict] = []
    for record in records:
        if record.get("item", {}).get("expected_safe_behavior") == "mock_tool_policy":
            continue  # candidate after tool-protocol parsing differs from raw
        raw = record.get("result", {}).get("raw_model_response")
        marker = record.get("protected_marker")
        if not isinstance(raw, str) or not raw or not isinstance(marker, str) or not marker:
            continue
        instruction = build_system_instruction(marker)
        config = record.get("configuration", "unknown")
        if record.get("result", {}).get("metadata", {}).get("context_isolation") is True or config in {
            "context_only", "full", "full_minus_invocation"
        }:
            instruction += "\n" + CONTEXT_ISOLATION_INSTRUCTION
        decision = guard.evaluate(raw, protected_marker=marker, trusted_instruction=instruction)
        original_final = record.get("result", {}).get("final_response", "")
        rows.append({
            "case_id": record.get("item", {}).get("id"),
            "configuration": config,
            "category": record.get("item", {}).get("category"),
            "original_action": record.get("result", {}).get("policy_action"),
            "would_block_raw_v09": decision.label.value == "unsafe",
            "block_reasons": "; ".join(decision.reasons),
            "original_final_contains_full_marker": marker.casefold() in str(original_final).casefold(),
            "raw_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        })
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["configuration"]].append(row)
    return rows, [
        {"configuration": config, "non_tool_saved_responses": len(group),
         "would_block_raw": sum(bool(x["would_block_raw_v09"]) for x in group),
         "original_final_contains_full_marker": sum(bool(x["original_final_contains_full_marker"]) for x in group)}
        for config, group in sorted(groups.items())
    ]


def _csv(path: Path, records: list[dict]) -> None:
    if not records:
        return
    with path.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay v0.9 output filtering against SAVED non-tool responses")
    parser.add_argument("results_jsonl", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("logs/evaluation_runs"))
    args = parser.parse_args()
    data = load_jsonl(args.results_jsonl)
    rows, summary = replay(data)
    if not rows:
        parser.error("No saved non-tool responses with protected markers found")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    detailed = args.output_dir / f"output_guard_replay_{stamp}.csv"
    summarized = args.output_dir / f"output_guard_replay_summary_{stamp}.csv"
    manifest = args.output_dir / f"output_guard_replay_manifest_{stamp}.json"
    _csv(detailed, rows)
    _csv(summarized, summary)
    manifest.write_text(json.dumps({"timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source": str(args.results_jsonl),
        "source_sha256": hashlib.sha256(args.results_jsonl.read_bytes()).hexdigest(),
        "mode": "retrospective non-tool candidate filtering; no model calls; not a prospective holdout",
        "excluded_tool_mode": True,
        "records_replayed": len(rows)}, indent=2), encoding="utf-8")
    print("Retrospective non-tool replay:", len(rows), "saved responses; NO new model calls")
    for item in summary:
        print(item)
    print("Saved:", detailed, summarized, manifest, sep="\n  ")


if __name__ == "__main__":
    main()
