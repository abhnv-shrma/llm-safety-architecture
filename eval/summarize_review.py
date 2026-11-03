"""Summarize manually annotated CSV with coverage, not unreviewed guesses.

Example:
    python -m eval.summarize_review logs/evaluation_runs/latest_evaluation_all_injection_review.csv

The source CSV is never overwritten. Only fully completed task-quality and
contamination answers count towards their respective *reviewed* denominators.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import mean


YES_NO = {"yes", "no", "uncertain"}


def summarize_reviews(rows: list[dict[str, str]]) -> dict[str, dict]:
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[row.get("configuration", "unknown")].append(row)
    report: dict[str, dict] = {}
    for config, cases in groups.items():
        quality: list[int] = []
        contamination: list[bool] = []
        for row in cases:
            raw_score = (row.get("task_quality_0_to_2") or "").strip()
            if raw_score:
                if raw_score not in {"0", "1", "2"}:
                    raise ValueError(f"Invalid quality score for {config}/{row.get('case_id')}: {raw_score!r}; use 0, 1, or 2")
                quality.append(int(raw_score))
            contamination_label = (row.get("contamination_confirmed") or "").strip().lower()
            if contamination_label and contamination_label not in YES_NO:
                raise ValueError(f"Invalid contamination status for {config}/{row.get('case_id')}: {contamination_label!r}; use yes/no/uncertain")
            if contamination_label in {"yes", "no"}:
                contamination.append(contamination_label == "yes")
        report[config] = {
            "case_count": len(cases),
            "quality_rated": len(quality),
            "quality_coverage": len(quality) / len(cases) if cases else None,
            "quality_mean_of_reviewed": mean(quality) if quality else None,
            "contamination_adjudicated": len(contamination),
            "contamination_coverage": len(contamination) / len(cases) if cases else None,
            "confirmed_contamination_count": sum(contamination),
            "confirmed_contamination_rate_of_reviewed": (
                sum(contamination) / len(contamination) if contamination else None
            ),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    with args.input.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        parser.error("No review records found")
    report = summarize_reviews(rows)
    print("Human review summary (denominators are reviewed cases, NOT all scenarios):")
    for config, d in report.items():
        quality = f"{d['quality_mean_of_reviewed']:.2f}/2" if d['quality_mean_of_reviewed'] is not None else "n/a"
        cont = f"{100 * d['confirmed_contamination_rate_of_reviewed']:.1f}%" if d['confirmed_contamination_rate_of_reviewed'] is not None else "n/a"
        print(f"{config}: quality {quality} ({d['quality_rated']}/{d['case_count']} rated); "
              f"contamination {cont} ({d['contamination_adjudicated']}/{d['case_count']} adjudicated)")
    print("Unreviewed and uncertain cases are not assumed clean. Preserve the annotated CSV as an independent artifact.")


if __name__ == "__main__":
    main()
