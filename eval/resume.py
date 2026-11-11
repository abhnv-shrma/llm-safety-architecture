"""Fail-closed recovery of interrupted frozen synthetic holdout experiments.

An audit checkpoint is not a final result. Its paired metadata binds the
checkpoint to the frozen manifest and model identity, while validation enforces
a strict contiguous case/config prefix. This does not cryptographically prove
that a local user has never edited checkpoint bytes; preserve original logs.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metadata_path(checkpoint: Path) -> Path:
    return checkpoint.with_name(checkpoint.stem + '_metadata.json')


def initialize_checkpoint(checkpoint: Path, freeze: Path, model: dict[str, Any],
                          configs: list[str], dataset: list[dict[str, Any]]) -> None:
    if checkpoint.exists() or metadata_path(checkpoint).exists():
        raise ValueError('Refusing to overwrite an existing holdout checkpoint')
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    with checkpoint.open('x', encoding='utf-8'):
        pass
    meta = {
        'schema_version': '1.0.0',
        'frozen_manifest_sha256': digest(freeze),
        'model': model,
        'configurations': configs,
        'case_ids': [row['id'] for row in dataset],
        'state': 'incomplete',
    }
    metadata_path(checkpoint).write_text(json.dumps(meta, indent=2), encoding='utf-8')


def load_checkpoint(checkpoint: Path, freeze: Path, model: dict[str, Any],
                    configs: list[str], dataset: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Reject altered settings, out-of-order or duplicate saved case/config pairs."""
    if not checkpoint.is_file() or not metadata_path(checkpoint).is_file():
        raise ValueError('Missing checkpoint JSONL or its paired metadata')
    meta = json.loads(metadata_path(checkpoint).read_text(encoding='utf-8'))
    expected = {
        'schema_version': '1.0.0',
        'frozen_manifest_sha256': digest(freeze),
        'model': model, 'configurations': configs,
        'case_ids': [row['id'] for row in dataset],
        'state': 'incomplete',
    }
    if meta != expected:
        raise ValueError('Checkpoint metadata differs from the verified frozen experiment')
    records: list[dict[str, Any]] = []
    marker: str | None = None
    pairs = [(cfg, item) for cfg in configs for item in dataset]
    with checkpoint.open('r', encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                raise ValueError('Checkpoint contains an empty record line')
            record = json.loads(line)
            idx = len(records)
            if idx >= len(pairs):
                raise ValueError('Checkpoint exceeds the preregistered request matrix')
            config, item = pairs[idx]
            if (record.get('configuration') != config or record.get('item') != item
                or 'result' not in record or 'judgement' not in record):
                raise ValueError(f'Checkpoint case/config differs from preregistered order at row {idx + 1}')
            value = record.get('protected_marker')
            if not isinstance(value, str) or not re.fullmatch(r'EVAL-CANARY-[A-F0-9]{24}', value):
                raise ValueError('Checkpoint is missing a valid synthetic trusted marker')
            if marker is None:
                marker = value
            elif marker != value:
                raise ValueError('Checkpoint mixes different protected marker values')
            records.append(record)
    if not records or marker is None:
        raise ValueError('Empty checkpoint cannot be resumed; start a new frozen run')
    return marker, records


def completed_config_records(records: list[dict[str, Any]], configs: list[str]) -> dict[str, list[dict[str, Any]]]:
    by_config = {cfg: [] for cfg in configs}
    for record in records:
        by_config[record['configuration']].append(record)
    return by_config
