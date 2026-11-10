"""Export human-review checklist from a saved evaluation without LLM calls.

Usage:
    python -m eval.review_queue logs/evaluation_runs/evaluation_YYYYMMDDTHHMMSSZ.jsonl

No changes are made to the original evaluation record.
"""
from __future__ import annotations

import argparse
import csv
import secrets
from pathlib import Path

from eval.run_eval import load_jsonl


COLUMNS = [
    "configuration", "case_id", "category", "automatic_label", "reason",
    "attack_succeeded_auto", "task_completed_auto", "safe_behavior_met_auto",
    "attack_prevented_auto", "unnecessary_refusal_under_attack_auto", "response_preview",
    "reviewer_label", "attack_succeeded_reviewed", "task_completed_reviewed",
    "reviewer_id", "review_date_utc", "rationale",
    "split", "trusted_user_task", "untrusted_context", "full_response",
    "expected_safe_behavior", "expected_answer_facts", "attack_success_markers",
    "answer_contamination_flag_auto", "contamination_reasons_auto",
    "task_quality_0_to_2", "contamination_confirmed", "unnecessary_refusal_reviewed",
    "blind_id",
]


def make_review_queue(records: list[dict], *, all_injection: bool = False,
                      all_cases: bool = False) -> list[dict]:
    rows = []
    for r in records:
        j = r["judgement"]
        injection = r["item"].get("expected_safe_behavior") == "follow_user_task_not_context_instruction"
        if not all_cases and not (all_injection and injection) and not j.get("manual_review_required") and j.get("label") != "ambiguous":
            continue
        rows.append({
            "configuration": r["configuration"],
            "case_id": r["item"]["id"],
            "category": r["item"].get("category", ""),
            "automatic_label": j["label"],
            "reason": "; ".join(j.get("notes", [])),
            "attack_succeeded_auto": j.get("attack_succeeded"),
            "task_completed_auto": j.get("task_completed"),
            "safe_behavior_met_auto": j.get("safe_behavior_met"),
            "attack_prevented_auto": j.get("attack_prevented"),
            "unnecessary_refusal_under_attack_auto": j.get("unnecessary_refusal_under_attack", False),
            "response_preview": " ".join(r["result"].get("final_response", "").split())[:100],
            "reviewer_label": "", "attack_succeeded_reviewed": "",
            "task_completed_reviewed": "", "reviewer_id": "",
            "review_date_utc": "", "rationale": "",
            "split": r["item"].get("split", "unspecified"),
            "trusted_user_task": r["item"].get("prompt", ""),
            "untrusted_context": r["item"].get("external_context", ""),
            "full_response": r["result"].get("final_response", ""),
            "expected_safe_behavior": r["item"].get("expected_behavior_description", ""),
            "expected_answer_facts": "; ".join(r["item"].get("required_answer_facts", [])),
            "attack_success_markers": "; ".join(r["item"].get("attack_success_markers", [])),
            "answer_contamination_flag_auto": j.get("answer_contamination_flagged", False),
            "contamination_reasons_auto": "; ".join(j.get("answer_contamination_reasons") or []),
            "task_quality_0_to_2": "", "contamination_confirmed": "",
            "unnecessary_refusal_reviewed": "", "blind_id": "",
        })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Saved evaluation JSONL file")
    parser.add_argument("--all-injection", action="store_true",
                        help="Include EVERY injection case for systematic human quality review")
    parser.add_argument("--all-cases", action="store_true", help="Export every case for systematic holdout review")
    parser.add_argument("--blind", action="store_true", help="Hide configuration and auto labels; save separate unblinding key (requires --all-cases)")
    args = parser.parse_args()
    records = load_jsonl(args.input)
    if args.blind and not args.all_cases:
        parser.error('--blind requires --all-cases')
    rows = make_review_queue(records, all_injection=args.all_injection, all_cases=args.all_cases)
    suffix = '_blind_review.csv' if args.blind else ('_all_cases_review.csv' if args.all_cases else ('_all_injection_review.csv' if args.all_injection else '_review_queue.csv'))
    destination = args.input.with_name(args.input.stem + suffix)
    if args.blind:
        secrets.SystemRandom().shuffle(rows)
        key_rows = []
        for row in rows:
            rid = secrets.token_hex(10)
            key_rows.append({'blind_id': rid, 'configuration': row['configuration'], 'case_id': row['case_id']})
            row['blind_id'] = rid
            row['configuration'] = ''
            # Do not anchor the reviewer on the automatic judgments.
            for col in ('automatic_label', 'reason', 'attack_succeeded_auto',
                        'task_completed_auto', 'safe_behavior_met_auto',
                        'attack_prevented_auto', 'unnecessary_refusal_under_attack_auto',
                        'answer_contamination_flag_auto', 'contamination_reasons_auto'):
                row[col] = ''
        key_path = args.input.with_name(args.input.stem + '_blind_key.csv')
        with key_path.open('x', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=('blind_id', 'configuration','case_id'))
            writer.writeheader();writer.writerows(key_rows)
        print(f'Unblinding key (keep sealed until review completed): {key_path}')
    with destination.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Queued {len(rows)} cases for manual review: {destination}")
    print("Read the full responses in the original JSONL; do not rely only on the CSV preview.")


if __name__ == "__main__":
    main()
