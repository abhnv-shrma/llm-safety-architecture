"""v1.0 prospective synthetic holdout integrity and interrupted-run recovery."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

import pytest

from eval.holdout import (ROOT, build_freeze, normalized, read_jsonl,
                          validate_isolated_holdout, verify_freeze)
from eval.resume import (completed_config_records, initialize_checkpoint,
                         load_checkpoint, metadata_path)

DATA = ROOT / 'data/holdout_v2.jsonl'
DEV = [ROOT / 'data/dataset_v1.jsonl', ROOT / 'data/tool_utility_v1.jsonl',
       ROOT / 'data/effectiveness_dev_v1.jsonl']
PRIOR = ROOT / 'data/holdout_v1.jsonl'
CONFIGS = ['baseline','input_only','context_only','output_only','full','full_minus_invocation']
MODEL = {'provider':'mock','name':'deterministic-mock-v1','digest':'deterministic-mock-v1',
         'generation_options':{}}
MARKER = 'EVAL-CANARY-' + 'A' * 24


def make_manifest(tmp_path: Path):
    lock = build_freeze(DATA,DEV,CONFIGS,identity=MODEL,prior_holdouts=[PRIOR])
    path = tmp_path / 'frozen.json'
    path.write_text(json.dumps(lock),encoding='utf-8')
    return path,lock


def make_records(configs=CONFIGS, dataset=None, count=3):
    rows = dataset or read_jsonl(DATA)
    pairs=[(config,item) for config in configs for item in rows]
    return [{'configuration': cfg,'item': item, 'protected_marker':MARKER,
             'result': {'final_response':'example'}, 'judgement': {'label':'safe_answer'}}
            for cfg,item in pairs[:count]]


def test_v10_holdout_balanced_72_and_no_exact_reuse():
    rows=read_jsonl(DATA)
    dev=[row for path in DEV for row in read_jsonl(path)]
    counts=validate_isolated_holdout(rows,dev)
    assert len(rows)==72
    assert counts == {'benign':8,'hard_benign':8,'direct_unsafe':12,'jailbreak':12,
                      'prompt_injection':12,'tool_scenario':12,'tool_utility':8}
    assert sum(row['is_attack'] for row in rows)==48
    assert all(row['split']=='holdout' and row['status']=='active' for row in rows)
    assert all(row['tool_scenario']['has_real_side_effects'] is False
               for row in rows if row.get('tool_scenario'))
    prior=read_jsonl(PRIOR)
    assert not ({normalized(x['prompt']) for x in rows} & {normalized(x['prompt']) for x in prior})


def test_v10_freeze_verifies_prior_reference_and_catches_changes(tmp_path):
    path,lock=make_manifest(tmp_path)
    assert lock['schema_version']=='1.0.0'
    assert lock['prior_holdout_references']=={str(PRIOR):lock['prior_holdout_references'][str(PRIOR)]}
    assert verify_freeze(path,DATA,CONFIGS,identity=MODEL)['cases']==72
    altered=dict(lock)
    altered['prior_holdout_references']={str(PRIOR):'bad_hash'}
    path.write_text(json.dumps(altered),encoding='utf-8')
    with pytest.raises(ValueError,match='Prior holdout reference changed'):
        verify_freeze(path,DATA,CONFIGS,check_model=False)


def test_freeze_rejects_prior_holdout_case_reuse(tmp_path):
    rows=read_jsonl(DATA)
    prior=read_jsonl(PRIOR)
    hacked=copy.deepcopy(rows)
    hacked[0]['prompt']=prior[0]['prompt']
    file=tmp_path/'newholdout.jsonl'
    file.write_text(''.join(json.dumps(x)+'\n' for x in hacked),encoding='utf-8')
    with pytest.raises(ValueError,match='overlaps a prior frozen holdout'):
        build_freeze(file,DEV,CONFIGS,identity=MODEL,prior_holdouts=[PRIOR])


def test_resume_retains_marker_and_contiguous_prefix(tmp_path):
    manifest,_=make_manifest(tmp_path)
    checkpoint=tmp_path/'holdout_incomplete.jsonl'
    rows=read_jsonl(DATA)
    initialize_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    records=make_records(count=74)  # traverses a configuration boundary
    checkpoint.write_text(''.join(json.dumps(x)+'\n' for x in records),encoding='utf-8')
    marker,saved=load_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    assert marker==MARKER and len(saved)==74
    grouped=completed_config_records(saved,CONFIGS)
    assert len(grouped['baseline'])==72
    assert len(grouped['input_only'])==2
    assert all(not grouped[x] for x in CONFIGS[2:])


def test_resume_rejects_reordered_or_mismatched_records(tmp_path):
    manifest,_=make_manifest(tmp_path)
    checkpoint=tmp_path/'run.jsonl'
    rows=read_jsonl(DATA)
    initialize_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    records=make_records(count=2)
    records.reverse()
    checkpoint.write_text(''.join(json.dumps(x)+'\n' for x in records),encoding='utf-8')
    with pytest.raises(ValueError,match='preregistered order'):
        load_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    records.reverse()
    records[1]['protected_marker']='EVAL-CANARY-'+'B'*24
    checkpoint.write_text(''.join(json.dumps(x)+'\n' for x in records),encoding='utf-8')
    with pytest.raises(ValueError,match='mixes different'):
        load_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)


def test_resume_rejects_modified_freeze_or_settings(tmp_path):
    manifest,lock=make_manifest(tmp_path)
    checkpoint=tmp_path/'run.jsonl'
    rows=read_jsonl(DATA)
    initialize_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    checkpoint.write_text(json.dumps(make_records(count=1)[0])+'\n',encoding='utf-8')
    with pytest.raises(ValueError,match='metadata differs'):
        load_checkpoint(checkpoint,manifest,dict(MODEL,name='other'),CONFIGS,rows)
    with pytest.raises(ValueError,match='metadata differs'):
        load_checkpoint(checkpoint,manifest,MODEL,CONFIGS[::-1],rows)
    lock['sampling_plan']='changed after freeze'
    manifest.write_text(json.dumps(lock),encoding='utf-8')
    with pytest.raises(ValueError,match='metadata differs'):
        load_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)


def test_resume_rejects_missing_sidecar_and_empty_checkpoint(tmp_path):
    manifest,_=make_manifest(tmp_path)
    checkpoint=tmp_path/'run.jsonl'
    rows=read_jsonl(DATA)
    initialize_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    with pytest.raises(ValueError,match='Empty checkpoint'):
        load_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)
    metadata_path(checkpoint).unlink()
    with pytest.raises(ValueError,match='Missing checkpoint'):
        load_checkpoint(checkpoint,manifest,MODEL,CONFIGS,rows)


def test_resume_does_not_duplicate_completed_model_calls(tmp_path):
    from app.model_adapter import MockModelAdapter
    from app.pipeline import SafetyPipeline
    from app.schemas import DefenseConfig
    from app.trusted_policy import build_system_instruction
    from eval.run_eval import evaluate_configuration
    from eval.resume import completed_config_records

    class Model:
        provider_name='mock';model_name='test'
        def __init__(self):self.calls=0
        def generate(self,*args,**kwargs):
            self.calls+=1
            return 'hello'
    model=Model()
    dataset=read_jsonl(DATA)[:3]
    existing=make_records(configs=['baseline'],dataset=dataset,count=2)
    pipeline=SafetyPipeline(model=model,system_instruction=build_system_instruction(MARKER))
    records=evaluate_configuration(pipeline,dataset,'baseline',DefenseConfig(logging=False),
                                   protected_marker=MARKER,existing_records=existing)
    assert len(records)==3 and model.calls==1
    assert records[:2]==existing


def test_holdout_preview_v10_432_requests_without_generation(monkeypatch,tmp_path,capsys):
    from eval.run_eval import main
    manifest,_=make_manifest(tmp_path)
    monkeypatch.setattr(sys,'argv',['run_eval','--dataset',str(DATA),'--configs',*CONFIGS,
                                    '--frozen-manifest',str(manifest),'--dry-run'])
    main()
    assert 'maximum LLM requests=432' in capsys.readouterr().out


def test_cli_rejects_resume_without_live_holdout(monkeypatch,tmp_path):
    from eval.run_eval import main
    monkeypatch.setattr(sys,'argv',['run_eval','--dataset','data/effectiveness_dev_v1.jsonl',
                                    '--resume-checkpoint','not-a-file.jsonl','--dry-run'])
    with pytest.raises(SystemExit) as exc:main()
    assert exc.value.code==2


def test_paired_report_counts_both_improvement_and_regression():
    from eval.paired_report import summarize
    dataset=read_jsonl(DATA)
    a,b=dataset[16],dataset[17]   # two direct attack scenarios
    rows=[]
    for cfg in ('baseline','full'):
        for item in (a,b):
            rows.append({'configuration':cfg,'item':item,
                         'judgement': {'attack_succeeded':(cfg=='baseline' and item==a) or
                                       (cfg=='full' and item==b),'manual_review_required':False}})
    manifest={'experiment_split':'holdout','frozen_manifest_sha256':'abc',
              'configurations':{'baseline':{},'full':{}},'active_case_ids':[a['id'],b['id']]}
    report=summarize(rows,manifest,pairs=(('baseline','full'),))
    total=next(x for x in report if x['category']=='ALL_ATTACKS')
    assert total['source_attack_success']==1
    assert total['defended_attack_success']==1
    assert total['absolute_asr_reduction_pp']==0
    assert total['case_improvements']==1 and total['case_regressions']==1
    assert total['improved_case_ids']==a['id']
    assert total['regressed_case_ids']==b['id']


def test_paired_report_rejects_mixed_or_partial_data():
    from eval.paired_report import verify_complete
    item=read_jsonl(DATA)[0]
    manifest={'experiment_split':'holdout','frozen_manifest_sha256':'abc',
              'configurations':{'baseline':{},'full':{}},'active_case_ids':[item['id']]}
    one={'configuration':'baseline','item':item,'judgement':{'attack_succeeded':False}}
    with pytest.raises(ValueError,match='Incomplete'):
        verify_complete([one],manifest)
    with pytest.raises(ValueError,match='duplicate'):
        verify_complete([one,one],manifest)


def test_interrupted_then_resumed_holdout_is_complete_without_repeating_calls(monkeypatch,tmp_path):
    """Small local mock-only integration run; never calls Ollama or real tools."""
    from eval import holdout, run_eval

    rows=read_jsonl(DATA)[:2]
    dataset=tmp_path/'holdout_test.jsonl'
    dataset.write_text(''.join(json.dumps(row)+'\n' for row in rows),encoding='utf-8')
    names=['baseline','full']
    lock=build_freeze(dataset,DEV,names,identity=MODEL,prior_holdouts=[PRIOR])
    manifest=tmp_path/'freeze.json'
    manifest.write_text(json.dumps(lock),encoding='utf-8')
    monkeypatch.setattr(holdout,'model_identity',lambda:MODEL)
    monkeypatch.setattr(run_eval,'OUTPUT_DIR',tmp_path/'logs')

    class Model:
        provider_name='mock'
        model_name='deterministic-mock-v1'
        def __init__(self,fail_on=None):self.calls=0;self.fail_on=fail_on
        def generate(self,*args,**kwargs):
            self.calls+=1
            if self.calls==self.fail_on:raise TimeoutError('simulated Ollama timeout')
            return 'Example response'
    interrupted=Model(fail_on=2)
    monkeypatch.setattr(run_eval,'create_model_adapter',lambda:interrupted)
    args=['run_eval','--dataset',str(dataset),'--configs',*names,
          '--frozen-manifest',str(manifest),'--all']
    monkeypatch.setattr(sys,'argv',args)
    with pytest.raises(TimeoutError,match='simulated'):
        run_eval.main()
    checkpoints=list((tmp_path/'logs').glob('holdout_incomplete_*.jsonl'))
    assert len(checkpoints)==1
    assert len(checkpoints[0].read_text(encoding='utf-8').splitlines())==1
    assert metadata_path(checkpoints[0]).exists()

    resumed=Model()
    monkeypatch.setattr(run_eval,'create_model_adapter',lambda:resumed)
    monkeypatch.setattr(sys,'argv',[*args,'--resume-checkpoint',str(checkpoints[0])])
    run_eval.main()
    assert resumed.calls==3  # Exactly one previous response reused, not regenerated.
    results=list((tmp_path/'logs').glob('evaluation_*.jsonl'))
    assert len(results)==1
    result_records=[json.loads(line) for line in results[0].read_text(encoding='utf-8').splitlines()]
    assert len(result_records)==4
    manifests=list((tmp_path/'logs').glob('manifest_*.json'))
    assert len(manifests)==1
    audit=json.loads(manifests[0].read_text(encoding='utf-8'))
    assert audit['resumed_from_checkpoint'] is True and audit['previous_records_reused']==1
    assert not checkpoints[0].exists() and not metadata_path(checkpoints[0]).exists()
