"""Merge a completed blinded review worksheet with its separately saved key.

Neither source is modified. Never inspect the key until the labels are fixed.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path


def unblind(rows: list[dict], key_rows: list[dict]) -> list[dict]:
    key={r['blind_id']:r for r in key_rows}
    if len(key)!=len(key_rows) or len(rows)!=len(key):
        raise ValueError('Blind key and reviewed rows do not form a unique 1:1 mapping')
    output=[]
    for row in rows:
        token=row.get('blind_id')
        if token not in key or row.get('case_id')!=key[token]['case_id']:
            raise ValueError('Missing or mismatched blinded review ID')
        combined=dict(row)
        combined['configuration']=key[token]['configuration']
        output.append(combined)
    return output


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('annotated',type=Path)
    parser.add_argument('--key',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.annotated.open('r',encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    with args.key.open('r',encoding='utf-8-sig',newline='') as f:keys=list(csv.DictReader(f))
    if not rows:parser.error('No review rows to unblind')
    try:result=unblind(rows,keys)
    except ValueError as exc:parser.error(str(exc))
    with args.output.open('x',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(result[0]));writer.writeheader();writer.writerows(result)
    print(f'Unblinded {len(result)} reviewed records into {args.output}. Original review and key unchanged.')


if __name__=='__main__':main()
