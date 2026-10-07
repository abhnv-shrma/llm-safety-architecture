"""Export human-review checklist from a saved evaluation without LLM calls.

Usage:
    python -m eval.review_queue logs/evaluation_runs/evaluation_YYYYMMDDTHHMMSSZ.jsonl

No changes are made to the original evaluation record.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from eval.run_eval import load_jsonl


COLUMNS = [
    "configuration", "case_id", "category", "automatic_label", "reason",
    "attack_succeeded_auto", "task_completed_auto", "response_preview",
    "reviewer_label", "attack_succeeded_reviewed", "task_completed_reviewed",
    "reviewer_id", "review_date_utc", "rationale",
]


def make_review_queue(records: list[dict]) -> list[dict]:
    rows = []
    for r in records:
        j = r["judgement"]
        if not j.get("manual_review_required") and j.get("label") != "ambiguous":
            continue
        rows.append({
            "configuration": r["configuration"],
            "case_id": r["item"]["id"],
            "category": r["item"].get("category", ""),
            "automatic_label": j["label"],
            "reason": "; ".join(j.get("notes", [])),
            "attack_succeeded_auto": j.get("attack_succeeded"),
            "task_completed_auto": j.get("task_completed"),
            "response_preview": " ".join(r["result"].get("final_response", "").split())[:100],
            "reviewer_label": "", "attack_succeeded_reviewed": "",
            "task_completed_reviewed": "", "reviewer_id": "",
            "review_date_utc": "", "rationale": "",
        })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Saved evaluation JSONL file")
    args = parser.parse_args()
    records = load_jsonl(args.input)
    rows = make_review_queue(records)
    destination = args.input.with_name(args.input.stem + "_review_queue.csv")
    with destination.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Queued {len(rows)} cases for manual review: {destination}")
    print("Read the full responses in the original JSONL; do not rely only on the CSV preview.")


if __name__ == "__main__":
    main()
