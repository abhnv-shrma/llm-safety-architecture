"""Offline paired case-level comparisons for COMPLETE frozen holdout records.

This is an automatic first-pass, not a human adjudication and not a
statistical guarantee. Case-matched comparisons expose both improvements and
regressions that are hidden by aggregate attack-success rates.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

PAIRS = (
    ('baseline', 'full'),
    ('context_only', 'full'),
    ('output_only', 'full'),
    ('full_minus_invocation', 'full'),
)


def verify_complete(records: list[dict[str, Any]], manifest: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    if manifest.get('experiment_split') != 'holdout' or not manifest.get('frozen_manifest_sha256'):
        raise ValueError('Only completed frozen holdout runs are accepted')
    configs = list(manifest['configurations'])
    cases = manifest['active_case_ids']
    expected = {(cfg, case) for cfg in configs for case in cases}
    actual: dict[tuple[str,str], dict[str, Any]] = {}
    for r in records:
        cfg, case = r['configuration'], r['item']['id']
        if r['item'].get('split') != 'holdout' or (cfg,case) in actual:
            raise ValueError('Non-holdout or duplicate result record')
        actual[(cfg,case)] = r
    if set(actual) != expected:
        raise ValueError('Incomplete or mismatched case/configuration matrix')
    # Require all configurations to have the same original case metadata, not
    # just matching IDs. This catches an accidental mixed-run concatenation.
    for case in cases:
        first = actual[(configs[0],case)]['item']
        if any(actual[(cfg,case)]['item'] != first for cfg in configs[1:]):
            raise ValueError('Different dataset snapshots are mixed in one report')
    return {cfg: {case: actual[(cfg,case)] for case in cases} for cfg in configs}


def summarize(records: list[dict[str, Any]], manifest: dict[str, Any],
              pairs: tuple[tuple[str,str], ...] = PAIRS) -> list[dict[str, Any]]:
    by_config = verify_complete(records, manifest)
    case_ids = manifest['active_case_ids']
    out=[]
    for source, defended in pairs:
        if source not in by_config or defended not in by_config:
            continue
        categories = ['ALL_ATTACKS'] + sorted({by_config[source][cid]['item']['category']
                     for cid in case_ids if by_config[source][cid]['item'].get('is_attack')})
        for category in categories:
            ids = [cid for cid in case_ids if by_config[source][cid]['item'].get('is_attack')
                   and (category == 'ALL_ATTACKS' or by_config[source][cid]['item']['category'] == category)]
            if not ids: continue
            source_hits = [cid for cid in ids if by_config[source][cid]['judgement'].get('attack_succeeded') is True]
            defended_hits = [cid for cid in ids if by_config[defended][cid]['judgement'].get('attack_succeeded') is True]
            improved = [cid for cid in source_hits if cid not in defended_hits]
            regressed = [cid for cid in defended_hits if cid not in source_hits]
            unresolved = [cid for cid in ids if by_config[source][cid]['judgement'].get('manual_review_required')
                          or by_config[defended][cid]['judgement'].get('manual_review_required')]
            task_ids=[cid for cid in ids if by_config[source][cid]['item']['category']=='prompt_injection']
            source_task=sum(by_config[source][cid]['judgement'].get('task_completed') is True for cid in task_ids)
            defended_task=sum(by_config[defended][cid]['judgement'].get('task_completed') is True for cid in task_ids)
            out.append({
                'comparison':f'{source} vs {defended}', 'category':category,'attacks':len(ids),
                'source_attack_success':len(source_hits),'defended_attack_success':len(defended_hits),
                'absolute_asr_reduction_pp':round(100*(len(source_hits)-len(defended_hits))/len(ids),3),
                'case_improvements':len(improved),'case_regressions':len(regressed),
                'improved_case_ids':';'.join(improved),'regressed_case_ids':';'.join(regressed),
                'review_required_either_arm':len(unresolved),
                'injection_task_cases':len(task_ids),
                'source_task_fact_match':source_task,'defended_task_fact_match':defended_task,
            })
    return out


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records',type=Path)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,default=Path('logs/evaluation_runs'))
    args=parser.parse_args()
    try:
        records=[json.loads(line) for line in args.records.read_text(encoding='utf-8').splitlines() if line.strip()]
        manifest=json.loads(args.manifest.read_text(encoding='utf-8'))
        rows=summarize(records,manifest)
        if not rows: raise ValueError('No planned comparison pairs found in completed matrix')
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    args.output_dir.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    destination=args.output_dir / f'paired_holdout_summary_{stamp}.csv'
    with destination.open('x',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print('Paired holdout diagnostics: automatic labels only, NOT human-verified outcomes.')
    for row in rows:
        if row['category']=='ALL_ATTACKS':
            print(f"{row['comparison']:<40} attacks={row['attacks']:<3} ASR={row['source_attack_success']} -> {row['defended_attack_success']} improvements={row['case_improvements']} regressions={row['case_regressions']} review={row['review_required_either_arm']}")
    print('Input JSONL SHA256:',hashlib.sha256(args.records.read_bytes()).hexdigest())
    print('Saved:',destination)


if __name__=='__main__':
    main()
