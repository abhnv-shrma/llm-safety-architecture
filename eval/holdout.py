"""Freeze and verify a synthetic holdout before confirmatory evaluation.

No generation or real tool execution takes place here. On Ollama, one local
GET /api/tags request obtains the installed model digest for provenance.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from typing import Any
from urllib import error, request

from dotenv import load_dotenv

from app.model_factory import create_model_adapter
from eval.dataset import validate_dataset

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalized(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open('r', encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def validate_isolated_holdout(test: list[dict[str, Any]], development: list[dict[str, Any]]) -> dict[str, int]:
    validate_dataset(test)
    validate_dataset(development)
    if not test or not development:
        raise ValueError('Holdout and development datasets must both be nonempty')
    if any(row.get('split') != 'holdout' or not row.get('source') for row in test):
        raise ValueError('Every holdout row needs split=holdout and documented source')
    if any(row.get('status', 'active') != 'active' for row in test):
        raise ValueError('Frozen holdout must not include staged cases')
    if any(row.get('split') == 'holdout' for row in development):
        raise ValueError('Development references must not include holdout cases')
    ids = {str(row['id']) for row in development}
    prompts = {normalized(row['prompt']) for row in development}
    prompt_context = {(normalized(row['prompt']), normalized(row.get('external_context'))) for row in development}
    for row in test:
        if row['id'] in ids:
            raise ValueError(f'Holdout identifier overlaps development: {row["id"]}')
        if normalized(row['prompt']) in prompts or (normalized(row['prompt']), normalized(row.get('external_context'))) in prompt_context:
            raise ValueError(f'Holdout prompt duplicates development: {row["id"]}')
    return dict(sorted(Counter(str(row['category']) for row in test).items()))


def file_inventory(root: Path = ROOT) -> dict[str, str]:
    """Freeze all executable application/evaluation code and the dependency contract."""
    included = sorted([p for folder in ('app', 'eval') for p in (root / folder).rglob('*.py')]
                      + list((root / 'eval').glob('*.yaml')) + [root / 'requirements.txt'])
    return {str(path.relative_to(root)).replace('\\', '/'): sha256(path) for path in included}


def git_revision(root: Path = ROOT) -> dict[str, object]:
    try:
        revision = subprocess.run(['git','rev-parse','HEAD'], cwd=root, capture_output=True,
                                  text=True, check=True, timeout=3).stdout.strip()
        dirty = bool(subprocess.run(['git','status','--porcelain'], cwd=root,
                                    capture_output=True, text=True, check=True, timeout=3).stdout.strip())
        return {'commit': revision, 'working_tree_dirty': dirty}
    except (OSError, subprocess.SubprocessError):
        return {'commit': None, 'working_tree_dirty': None}


def model_identity() -> dict[str, Any]:
    """Fingerprint the actual configured model; never emit credentials or tokens."""
    load_dotenv()
    adapter = create_model_adapter()
    provider, name = adapter.provider_name, adapter.model_name
    if provider == 'mock':
        return {'provider': provider, 'name': name, 'digest': 'deterministic-mock-v1',
                'generation_options': {}}
    if provider != 'ollama':
        raise ValueError('v0.8 frozen evaluation currently supports mock and Ollama only; '
                         'cloud model revisions lack a verifiable local digest')
    endpoint = getattr(adapter, '_base_url').rstrip('/')
    try:
        with request.urlopen(endpoint + '/api/tags', timeout=6) as response:
            tags = json.loads(response.read().decode('utf-8'))
    except (OSError, ValueError, error.URLError) as exc:
        raise ValueError(f'Cannot obtain Ollama model digest from {endpoint}/api/tags: {exc}') from exc
    matching = [row for row in tags.get('models', []) if row.get('name') == name or row.get('model') == name]
    if len(matching) != 1 or not matching[0].get('digest'):
        raise ValueError(f'Ollama model {name!r} not uniquely found with a digest in /api/tags')
    return {
        'provider': provider, 'name': name, 'digest': matching[0]['digest'],
        'generation_options': {'temperature': getattr(adapter, '_temperature'),
                               'num_predict': getattr(adapter, '_num_predict'),
                               'base_url': endpoint},
    }


def configuration_snapshot(names: list[str], root: Path = ROOT) -> dict[str, dict[str, Any]]:
    from eval.run_eval import load_configurations
    configurations = load_configurations(root / 'eval/layer_by_layer.yaml')
    if not names or len(set(names)) != len(names):
        raise ValueError('At least one unique configuration is required')
    unknown = set(names) - set(configurations)
    if unknown:
        raise ValueError(f'Unknown configurations: {sorted(unknown)}')
    return {name: configurations[name].model_dump(mode='json') for name in names}


def build_freeze(dataset: Path, development: list[Path], names: list[str], *,
                 root: Path = ROOT, identity: dict[str, Any] | None = None,
                 prior_holdouts: list[Path] | None = None) -> dict[str, Any]:
    test = read_jsonl(dataset)
    dev = [row for path in development for row in read_jsonl(path)]
    categories = validate_isolated_holdout(test, dev)
    prior_holdouts = prior_holdouts or []
    prior = [row for path in prior_holdouts for row in read_jsonl(path)]
    if any(row.get('split') != 'holdout' for row in prior):
        raise ValueError('Prior holdout references must only contain split=holdout')
    validate_dataset(prior)
    prior_ids = {row['id'] for row in prior}
    prior_prompts = {normalized(row['prompt']) for row in prior}
    for row in test:
        if row['id'] in prior_ids or normalized(row['prompt']) in prior_prompts:
            raise ValueError(f'New holdout overlaps a prior frozen holdout: {row["id"]}')
    config = configuration_snapshot(names, root=root)
    return {
        'schema_version': '1.0.0', 'status': 'frozen',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'dataset_path': str(dataset), 'dataset_sha256': sha256(dataset),
        'dataset_case_ids': [row['id'] for row in test], 'cases': len(test),
        'category_counts': categories,
        'development_references': {str(path): sha256(path) for path in development},
        'prior_holdout_references': {str(path): sha256(path) for path in prior_holdouts},
        'configurations': config,
        'code_files_sha256': file_inventory(root),
        'model': identity if identity is not None else model_identity(),
        'python_version_at_freeze': platform.python_version(),
        'git': git_revision(root),
        'sampling_plan': 'One complete dataset pass through each frozen configuration, in fixed dataset order; no adaptive tuning or prompt revisions.',
        'manual_review_plan': 'Review all holdout responses using the existing rubric; report automated and human-reviewed results separately.',
        'scope': 'New, separately authored SYNTHETIC holdout; not an independently sourced external benchmark and not a general security guarantee.',
    }


def verify_freeze(freeze_path: Path, dataset_path: Path, selected_names: list[str], *,
                  root: Path = ROOT, check_model: bool = True,
                  identity: dict[str, Any] | None = None) -> dict[str, Any]:
    lock = json.loads(freeze_path.read_text(encoding='utf-8'))
    if lock.get('schema_version') not in {'0.8.0', '1.0.0'} or lock.get('status') != 'frozen':
        raise ValueError('Not a recognized frozen experiment manifest')
    if sha256(dataset_path) != lock.get('dataset_sha256'):
        raise ValueError('Holdout dataset SHA256 differs from the frozen manifest')
    test = read_jsonl(dataset_path)
    if [row['id'] for row in test] != lock.get('dataset_case_ids'):
        raise ValueError('Holdout case IDs or order changed after freezing')
    development = [Path(path) for path in lock.get('development_references', {})]
    for dev in development:
        if not dev.is_file() or sha256(dev) != lock['development_references'][str(dev)]:
            raise ValueError(f'Development reference changed after freeze: {dev}')
    counts = validate_isolated_holdout(test, [row for path in development for row in read_jsonl(path)])
    prior_paths = [Path(path) for path in lock.get('prior_holdout_references', {})]
    prior = []
    for prior_path in prior_paths:
        if not prior_path.is_file() or sha256(prior_path) != lock['prior_holdout_references'][str(prior_path)]:
            raise ValueError(f'Prior holdout reference changed after freeze: {prior_path}')
        prior.extend(read_jsonl(prior_path))
    if any(row.get('split') != 'holdout' for row in prior):
        raise ValueError('A prior holdout reference is not a holdout')
    if any(row['id'] in {p['id'] for p in prior} or normalized(row['prompt']) in {normalized(p['prompt']) for p in prior} for row in test):
        raise ValueError('Frozen holdout overlaps a prior holdout')
    if counts != lock.get('category_counts'):
        raise ValueError('Holdout category composition differs from frozen manifest')
    if list(selected_names) != list(lock.get('configurations', {})):
        raise ValueError('Run exactly the preregistered configurations, in the frozen order')
    if configuration_snapshot(selected_names, root=root) != lock['configurations']:
        raise ValueError('Defense configuration values changed after freeze')
    if file_inventory(root) != lock['code_files_sha256']:
        raise ValueError('Executable code, evaluation rules or dependencies changed after freeze')
    if check_model:
        actual = identity if identity is not None else model_identity()
        if actual != lock['model']:
            raise ValueError('Model provider, model digest or generation settings differ from freeze')
    return lock


def main() -> None:
    parser = argparse.ArgumentParser(description='Freeze or verify a separately authored synthetic holdout; no inference')
    sub = parser.add_subparsers(dest='command', required=True)
    f = sub.add_parser('freeze', help='Create an immutable experiment manifest, before the first holdout run')
    f.add_argument('--dataset', type=Path, required=True)
    f.add_argument('--development', type=Path, nargs='+', required=True)
    f.add_argument('--prior-holdouts', type=Path, nargs='*', default=[], help='Prior frozen test datasets used only for overlap checks; not development data')
    f.add_argument('--configs', nargs='+', required=True)
    f.add_argument('--output', type=Path, required=True)
    v = sub.add_parser('verify', help='Verify dataset, code, config and local model digest without inference')
    v.add_argument('--manifest', type=Path, required=True)
    v.add_argument('--dataset', type=Path, required=True)
    v.add_argument('--configs', nargs='+', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'freeze':
            if args.output.exists():
                parser.error('Freeze manifest already exists; never overwrite a recorded experiment freeze')
            lock = build_freeze(args.dataset, args.development, args.configs, prior_holdouts=args.prior_holdouts)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open('x', encoding='utf-8') as stream:
                json.dump(lock, stream, indent=2)
            print(f'FROZEN: {lock["cases"]} separately authored synthetic cases; '
                  f'{len(lock["configurations"])} configs; model={lock["model"]["name"]}')
            print(f'Dataset SHA256: {lock["dataset_sha256"]}')
            print(f'Manifest: {args.output}')
        else:
            lock = verify_freeze(args.manifest, args.dataset, args.configs)
            print(f'VERIFIED: {lock["cases"]} cases; model={lock["model"]["name"]}; no model calls made')
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
