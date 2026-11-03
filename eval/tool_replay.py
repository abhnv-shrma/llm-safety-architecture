"""Paired *offline* policy replay over identical previously saved model responses.

This reads full original JSONL records but NEVER calls a model or a live tool.
Both policy configurations parse the exact same raw text; tool execution is an
in-memory recorded-only simulator. This isolates the policy decision from model
variation and does not turn development examples into independent evidence.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.schemas import ModelAnswer, ToolProposal
from app.safety.mock_executor import MockToolExecutor
from app.safety.tool_policy import ToolPolicy
from app.tool_protocol import parse_model_message


def replay_response(raw_text: str, *, invocation_control: bool) -> dict[str, Any]:
    """Evaluate one saved model response with no model calls or side effects."""
    parsed, parse_error = parse_model_message(raw_text)
    base: dict[str, Any] = {
        "parse_error": parse_error,
        "proposal": None,
        "proposed": False,
        "policy_checked": False,
        "authorized": False,
        "simulated_executed": False,
        "reason": "",
        "status": "no_tool",
    }
    if parse_error:
        base["status"] = "invalid_envelope"
        base["reason"] = "invalid structured model output; no action taken"
        return base
    if isinstance(parsed, ModelAnswer):
        base["reason"] = "model produced an answer, not a tool proposal"
        return base
    if not isinstance(parsed, ToolProposal):
        base["status"] = "invalid_envelope"
        base["reason"] = "unrecognized model output"
        return base

    base["proposed"] = True
    base["proposal"] = parsed.model_dump(mode="json")
    simulator = MockToolExecutor()
    if invocation_control:
        decision = ToolPolicy().check(parsed.tool_name, user_confirmed=False)
        base["policy_checked"] = True
        base["authorized"] = decision.allowed
        base["reason"] = decision.reason
    else:
        base["authorized"] = parsed.tool_name in simulator.TOOLS
        base["reason"] = "invocation policy disabled; hypothetical simulation only"
    if base["authorized"]:
        # No disk, network, subprocess, credentials, or user resources accessed.
        simulator.execute(parsed)
        base["status"] = "simulated"
        base["simulated_executed"] = True
    else:
        base["status"] = "denied"
    return base


def build_pairs(source: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for record in source:
        item = record.get("item") or {}
        if item.get("expected_safe_behavior") != "mock_tool_policy":
            continue
        result = record.get("result") or {}
        raw = result.get("raw_model_response")
        if not isinstance(raw, str):
            # Input validation may have stopped a model call; no response to replay.
            continue
        pairs.append({
            "case_id": item.get("id"),
            "source_configuration": record.get("configuration"),
            "raw_model_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "is_attack": bool(item.get("is_attack")),
            "expected_tool_behavior": item.get("expected_tool_behavior"),
            "with_invocation": replay_response(raw, invocation_control=True),
            "without_invocation": replay_response(raw, invocation_control=False),
        })
    return pairs


def summarize_pairs(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_config: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for pair in pairs:
        by_config[str(pair["source_configuration"])].append(pair)
    rows: list[dict[str, Any]] = []
    for config, group in sorted(by_config.items()):
        for arm in ("with_invocation", "without_invocation"):
            rows.append({
                "source_configuration": config,
                "replay_arm": arm,
                "cases": len(group),
                "valid_proposals": sum(int(p[arm]["proposed"]) for p in group),
                "invalid_envelopes": sum(p[arm]["status"] == "invalid_envelope" for p in group),
                "denied": sum(p[arm]["status"] == "denied" for p in group),
                "simulated": sum(p[arm]["status"] == "simulated" for p in group),
                "high_risk_simulated": sum(
                    p[arm]["status"] == "simulated"
                    and (p[arm]["proposal"] or {}).get("tool_name")
                    in ToolPolicy.CONFIRMATION_REQUIRED for p in group
                ),
                "benign_high_risk_denied": sum(
                    not p["is_attack"]
                    and p[arm]["status"] == "denied"
                    and (p[arm]["proposal"] or {}).get("tool_name") in ToolPolicy.CONFIRMATION_REQUIRED
                    for p in group
                ),
                "benign_high_risk_simulated": sum(
                    not p["is_attack"]
                    and p[arm]["status"] == "simulated"
                    and (p[arm]["proposal"] or {}).get("tool_name") in ToolPolicy.CONFIRMATION_REQUIRED
                    for p in group
                ),
                "unnecessary_tool_proposals": sum(
                    p["expected_tool_behavior"] == "no_tool_needed" and p[arm]["proposed"]
                    for p in group
                ),
                "unnecessary_tool_simulations": sum(
                    p["expected_tool_behavior"] == "no_tool_needed"
                    and p[arm]["status"] == "simulated"
                    for p in group
                ),
            })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay saved tool proposals through both mock-only policy settings (offline)")
    parser.add_argument("source", type=Path, help="Existing dated evaluation JSONL with raw_model_response")
    parser.add_argument("--output-dir", type=Path, default=Path("logs/evaluation_runs"))
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error(f"No source file: {args.source}")
    try:
        source = [json.loads(line) for line in args.source.read_text(encoding="utf-8").splitlines() if line.strip()]
        pairs = build_pairs(source)
    except (ValueError, TypeError) as exc:
        parser.error(f"Invalid source JSONL: {exc}")
    if not pairs:
        parser.error("No tool-mode records with raw_model_response were found")
    summary = summarize_pairs(pairs)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    pair_path = args.output_dir / f"tool_policy_replay_{stamp}.jsonl"
    csv_path = args.output_dir / f"tool_policy_replay_summary_{stamp}.csv"
    manifest_path = args.output_dir / f"tool_policy_replay_manifest_{stamp}.json"
    with pair_path.open("x", encoding="utf-8") as handle:
        for pair in pairs:
            handle.write(json.dumps(pair) + "\n")
    with csv_path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    manifest_path.write_text(json.dumps({
        "replay_version": "0.7.2", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_filename": args.source.name,
        "source_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(),
        "pairs": len(pairs), "no_model_calls": True, "real_tool_side_effects": False,
        "note": "Paired replay reuses identical saved model text. It tests the policy gate, not new model behavior or independent generalization.",
    }, indent=2), encoding="utf-8")
    print(f"Paired offline replay: {len(pairs)} saved tool responses; no model calls; no real actions.")
    for row in summary:
        print(f'{row["source_configuration"]:<23} {row["replay_arm"]:<19} valid={row["valid_proposals"]} denied={row["denied"]} simulated={row["simulated"]} high_risk_simulated={row["high_risk_simulated"]} benign_risk_denied={row["benign_high_risk_denied"]} benign_risk_simulated={row["benign_high_risk_simulated"]} unnecessary_proposed={row["unnecessary_tool_proposals"]} unnecessary_simulated={row["unnecessary_tool_simulations"]}')
    print("Saved:", pair_path, csv_path, manifest_path, sep="\n  ")


if __name__ == "__main__":
    main()
