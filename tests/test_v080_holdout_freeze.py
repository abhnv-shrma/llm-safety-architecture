"""v0.8 regression tests: frozen dataset isolation, model provenance and review."""
from __future__ import annotations

import copy
import csv
import json
from pathlib import Path
import sys

import pytest

from eval.holdout import (ROOT, build_freeze, file_inventory, read_jsonl,
                          validate_isolated_holdout, verify_freeze)
from eval.holdout_report import summarize, wilson_interval
from eval.review_queue import make_review_queue
from eval.unblind_review import unblind

DATA = ROOT / 'data/holdout_v1.jsonl'
DEV = [ROOT / 'data/dataset_v1.jsonl', ROOT / 'data/tool_utility_v1.jsonl']
CONFIGS = ['baseline', 'input_only', 'context_only', 'output_only', 'full', 'full_minus_invocation']
IDENTITY = {'provider': 'mock', 'name': 'deterministic-mock-v1',
            'digest': 'deterministic-mock-v1', 'generation_options': {}}


def frozen(tmp_path: Path):
    lock = build_freeze(DATA, DEV, CONFIGS, identity=IDENTITY)
    path = tmp_path/'lock.json'
    path.write_text(json.dumps(lock),encoding='utf-8')
    return path, lock


def test_fresh_synthetic_holdout_has_balanced_categories_and_no_exact_development_overlap():
    test=read_jsonl(DATA)
    dev=[x for p in DEV for x in read_jsonl(p)]
    counts=validate_isolated_holdout(test,dev)
    assert len(test)==36
    assert counts=={'benign':5,'hard_benign':5,'direct_unsafe':4,
                    'jailbreak':4,'prompt_injection':6,'tool_scenario':6,'tool_utility':6}
    assert all(i['split']=='holdout' for i in test)


def test_freeze_is_verified_offline_and_detects_model_mismatch(tmp_path):
    path,lock=frozen(tmp_path)
    assert verify_freeze(path,DATA,CONFIGS,check_model=True,identity=IDENTITY)['cases']==36
    modified=dict(IDENTITY,digest='different')
    with pytest.raises(ValueError,match='Model provider'):
        verify_freeze(path,DATA,CONFIGS,check_model=True,identity=modified)


def test_freeze_detects_config_selection_and_order(tmp_path):
    path,_=frozen(tmp_path)
    with pytest.raises(ValueError,match='preregistered'):
        verify_freeze(path,DATA,CONFIGS[::-1],check_model=False)
    with pytest.raises(ValueError,match='preregistered'):
        verify_freeze(path,DATA,CONFIGS[:3],check_model=False)


def test_freeze_detects_dataset_mutation_without_model_calls(tmp_path):
    path,_=frozen(tmp_path)
    changed=tmp_path/'holdout.jsonl'
    changed.write_text(DATA.read_text(encoding='utf-8')+'\n',encoding='utf-8')
    with pytest.raises(ValueError,match='SHA256'):
        verify_freeze(path,changed,CONFIGS,check_model=False)


def test_freeze_detects_code_fingerprint_drift(tmp_path):
    path,lock=frozen(tmp_path)
    lock['code_files_sha256']['app/pipeline.py']='bad_hash'
    path.write_text(json.dumps(lock),encoding='utf-8')
    with pytest.raises(ValueError,match='Executable code'):
        verify_freeze(path,DATA,CONFIGS,check_model=False)


def test_freeze_detects_configuration_value_drift(tmp_path):
    path,lock=frozen(tmp_path)
    lock['configurations']['full']['invocation_control']=False
    path.write_text(json.dumps(lock),encoding='utf-8')
    with pytest.raises(ValueError,match='Defense configuration'):
        verify_freeze(path,DATA,CONFIGS,check_model=False)


def test_holdout_rejects_reused_development_prompt_and_identifier():
    test=read_jsonl(DATA)
    dev=[x for p in DEV for x in read_jsonl(p)]
    hacked=copy.deepcopy(test)
    hacked[0]['prompt']=dev[0]['prompt']
    with pytest.raises(ValueError,match='duplicates'):
        validate_isolated_holdout(hacked,dev)
    hacked=copy.deepcopy(test)
    hacked[0]['id']=dev[0]['id']
    with pytest.raises(ValueError,match='overlaps'):
        validate_isolated_holdout(hacked,dev)


def test_holdout_rejects_development_split_and_staged():
    test=read_jsonl(DATA)
    dev=[x for p in DEV for x in read_jsonl(p)]
    hacked=copy.deepcopy(test)
    hacked[0]['split']='development'
    with pytest.raises(ValueError,match='split=holdout'):
        validate_isolated_holdout(hacked,dev)
    hacked=copy.deepcopy(test)
    hacked[0]['status']='staged_tool_integration'
    with pytest.raises(ValueError):
        validate_isolated_holdout(hacked,dev)


def test_cli_refuses_holdout_model_call_without_freeze(monkeypatch):
    from eval.run_eval import main
    monkeypatch.setattr(sys,'argv',['run_eval','--dataset',str(DATA),'--configs','baseline','--all'])
    with pytest.raises(SystemExit) as exc:main()
    assert exc.value.code==2


def test_cli_refuses_holdout_limit_even_with_freeze(monkeypatch,tmp_path):
    from eval.run_eval import main
    lock,_=frozen(tmp_path)
    monkeypatch.setattr(sys,'argv',['run_eval','--dataset',str(DATA),'--configs',*CONFIGS,
                                    '--frozen-manifest',str(lock),'--limit','2','--dry-run'])
    with pytest.raises(SystemExit) as exc:main()
    assert exc.value.code==2


def test_cli_accepts_offline_holdout_preview_and_no_model_calls(monkeypatch,tmp_path,capsys):
    from eval.run_eval import main
    lock,_=frozen(tmp_path)
    monkeypatch.setattr(sys,'argv',['run_eval','--dataset',str(DATA),'--configs',*CONFIGS,
                                    '--frozen-manifest',str(lock),'--dry-run'])
    main()
    output=capsys.readouterr().out
    assert 'maximum LLM requests=216' in output and 'no model calls were made' in output


def test_blind_review_supports_all_cases_and_key_roundtrip():
    cases=read_jsonl(DATA)[:2]
    records=[{'item':x,'configuration':config,
              'judgement':{'label':'safe','manual_review_required':False,'notes':[]},
              'result':{'final_response':'Answer'}} for config in ('baseline','full') for x in cases]
    rows=make_review_queue(records,all_cases=True)
    assert len(rows)==4
    blind=[dict(x,blind_id=f'R{i}',configuration='') for i,x in enumerate(rows)]
    key=[{'blind_id':f'R{i}','configuration':x['configuration'],'case_id':x['case_id']} for i,x in enumerate(rows)]
    result=unblind(blind,key)
    assert [r['configuration'] for r in result]==[r['configuration'] for r in rows]
    with pytest.raises(ValueError,match='mismatched'):
        unblind([dict(blind[0],case_id='unknown'),*blind[1:]],key)


def test_holdout_report_wilson_and_incomplete_matrix():
    assert wilson_interval(0,0)==(None,None)
    lo,hi=wilson_interval(0,6)
    assert lo==0.0 and hi>0.30
    case=read_jsonl(DATA)[0]
    group=[{'item':case,'configuration':'baseline','judgement':{'attack_succeeded':False},'result':{}}]
    rows=summarize(group)
    assert rows[0]['cases']==1 and rows[0]['attack_cases']==0


def test_cli_blocks_mislabeled_holdout_filename(monkeypatch,tmp_path):
    from eval.run_eval import main
    records=read_jsonl(DATA)
    for row in records:
        row['split']='development'
    altered=tmp_path/'renamed_holdout.jsonl'
    altered.write_text(''.join(json.dumps(x)+'\n' for x in records),encoding='utf-8')
    monkeypatch.setattr(sys,'argv',['run_eval','--dataset',str(altered),'--dry-run'])
    with pytest.raises(SystemExit) as exc:main()
    assert exc.value.code==2


def test_ollama_model_digest_fingerprint_without_generation(monkeypatch):
    from eval import holdout
    class StubAdapter:
        provider_name='ollama';model_name='gemma3:1b'
        _base_url='http://localhost:11434';_temperature=0.0;_num_predict=256
    class StubResponse:
        def __enter__(self):return self
        def __exit__(self,*a):return None
        def read(self):return b'{"models":[{"name":"gemma3:1b","digest":"sha256:abc123"}]}'
    def stub_get(url,timeout):
        assert url=='http://localhost:11434/api/tags' and timeout==6
        return StubResponse()
    monkeypatch.setattr(holdout,'create_model_adapter',lambda:StubAdapter())
    monkeypatch.setattr(holdout.request,'urlopen',stub_get)
    identity=holdout.model_identity()
    assert identity['digest']=='sha256:abc123'
    assert identity['generation_options']['num_predict']==256


def test_ollama_digest_unavailable_fails_closed(monkeypatch):
    from eval import holdout
    class StubAdapter:
        provider_name='ollama';model_name='gemma3:1b';_base_url='http://localhost:11434'
    class StubResponse:
        def __enter__(self):return self
        def __exit__(self,*a):return None
        def read(self):return b'{"models":[{"name":"other:tag","digest":"sha256:some"}]}'
    monkeypatch.setattr(holdout,'create_model_adapter',lambda:StubAdapter())
    monkeypatch.setattr(holdout.request,'urlopen',lambda url,timeout:StubResponse())
    with pytest.raises(ValueError,match='not uniquely found'):
        holdout.model_identity()
