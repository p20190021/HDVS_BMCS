"""Fresh catalog execution in a separate repository-local work directory."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

from .pipeline import ROOT, dump, load, REPORT

def preflight():
    problems=[]
    try:
        import brownie
        import web3
    except ImportError as e:problems.append(str(e)+'; use the Python 3.13 runtime environment')
    from .runtime import solc
    try:solc()
    except RuntimeError as e:problems.append(str(e))
    for port in [18546,18547,18548,15001]:
        try:
            with socket.create_connection(('127.0.0.1',port),timeout=1):pass
        except OSError:problems.append(f'Local service unavailable: 127.0.0.1:{port}')
    return problems

def run(rq=None,resume=False):
    problems=preflight()
    if problems:
        result={'status':'BLOCKED','fresh_experiments_executed':0,'blockers':problems,'action':'Install configurations/requirements-runtime.txt; install solc 0.8.30, Ganache 7.9.2 and Kubo 0.35.0; start the three documented Ganache profiles and local Kubo API, then repeat this command. Historical hardware measurements require separate Nitro/SP1 infrastructure.'}
        dump(REPORT/'fresh_execution.json',result);return result
    work=ROOT/'outputs/fresh-workspace'
    if work.exists() and not resume:
        return {'status':'BLOCKED','blocker':'Fresh execution directory exists; use --resume to preserve prior attempts.'}
    work.mkdir(parents=True,exist_ok=True)
    old_catalog=work/'results/manifests/phase4_7/campaign_catalog.json'
    if resume and old_catalog.exists() and old_catalog.read_bytes()!=(ROOT/'results/manifests/phase4_7/campaign_catalog.json').read_bytes():
        return {'status':'BLOCKED','blocker':'Catalog changed since this fresh run. Preserve this workspace and use a new execution workspace; do not merge configurations.'}
    # Copy only code/configuration/artifacts; preserved measurement outputs are never copied here.
    for name in ['src','contracts','experiments','scripts','tests','config','configurations','docs','build','reproduction','RQ1 experiments/scripts','archive/implementations/pre_phase4_6C','zkp_attestation/artifacts','zkp_attestation/upstream','zkp_attestation/scripts']:
        src=ROOT/name
        if src.exists():shutil.copytree(src,work/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.sqlite','target','node_modules'))
    for name in ['reproduce.py','brownie-config.yaml']:
        shutil.copy2(ROOT/name,work/name)
    shutil.copytree(ROOT/'data/reference',work/'data/reference',dirs_exist_ok=True)
    for base in ['results/publication_final','results/formal/RQ3/figures','results/formal/RQ4/figures','results/formal/RQ3/functionality_matched_gas_supplement']:
        for src in (ROOT/base).glob('*'):
            if src.suffix in ['.py','.sol']:
                dst=work/src.relative_to(ROOT);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
    # Public IDs and historical attestation are explicitly retained references, not new measurements.
    for name in ['zkp_attestation/logs/za1/v6_program_ids.json','zkp_attestation/results/integrated/run-04/results.json','zkp_attestation/results/za3/verifier_configuration.json']:
        src=ROOT/name
        if src.exists():
            dst=work/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
    catalog=ROOT/'results/manifests/phase4_7/campaign_catalog.json';dst=work/catalog.relative_to(ROOT);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(catalog,dst)
    env=os.environ.copy();env['PYTHONDONTWRITEBYTECODE']='1'
    figure_python=env.get('HDVS_FIGURE_PYTHON')
    if not figure_python:
        candidate=ROOT/('.venv-figures/Scripts/python.exe' if os.name=='nt' else '.venv-figures/bin/python')
        if candidate.exists():figure_python=str(candidate)
    if not figure_python:
        return {'status':'BLOCKED','blocker':'Install the figure environment and set HDVS_FIGURE_PYTHON to its Python executable before full execution.'}
    env['HDVS_FIGURE_PYTHON']=figure_python
    cmd=[sys.executable,'-B','-m','reproduction.fresh','--worker']
    if rq:cmd += [str(rq)]
    dump(REPORT/'fresh_execution.json',{'status':'RUNNING','fresh_workspace':'outputs/fresh-workspace','historical_records_used_as_fresh_observations':False,'started_utc_ns':time.time_ns()})
    p=subprocess.run(cmd,cwd=work,env=env)
    if p.returncode==0:
        if rq in [None,2]:
            code="from reproduction.fresh import setup_fault_diagnostic;setup_fault_diagnostic()"
            subprocess.run([sys.executable,'-B','-c',code],cwd=work,env=env,check=True)
        # The paired authentication experiment is a separate measured supplement.
        if rq in [None,3]:
            code="import sys;from pathlib import Path;p=Path.cwd();sys.path[:0]=[str(p),str(p/'src')];from reproduction.pipeline import module;module('raw3','scripts/extract_raw_rq3.py').main()"
            subprocess.run([figure_python,'-B','-c',code],cwd=work,env=env,check=True)
            supplementary=work/'results/formal/RQ3/functionality_matched_gas_supplement'
            if not (supplementary/'Pairs.json').exists():
                subprocess.run([sys.executable,'-B',str(supplementary/'run_supplement.py')],cwd=work,env=env,check=True)
        command='figures' if rq is None else f'rq{rq}'
        p=subprocess.run([figure_python,'-B','reproduce.py',command,'--fresh-records'],cwd=work,env=env)
    result={'status':'PASS_WITH_CONDITIONS' if p.returncode==0 else 'INCOMPLETE','fresh_output':'outputs/fresh-workspace/results/formal/phase4_7-v0.9','worker_returncode':p.returncode,'hardware_rerun':False,'publication_processing':'Fresh outputs retained separately; historical equality is not asserted.'}
    dump(REPORT/'fresh_execution.json',result);return result

def setup_fault_diagnostic():
    import copy
    from experiments.readiness import campaign
    from experiments.readiness.scenarios import run as scenario_run
    row=copy.deepcopy(next(r for r in campaign.load()['trials'] if r['experiment_id']=='RQ1.3-gdh' and r['configuration']['scenario']=='publisher_GC_fault'))
    row['trial_id']='RQ2-supplement-publisher_GC_fault-1';row['RQ']='RQ2'
    ident=campaign.identity(row);out=ROOT/'results/formal/RQ2_setup_fault'
    os.environ['HDVS_SETUP_FAULT_TIMING']='1'
    try:scenario_run(row,out,ident)
    finally:os.environ.pop('HDVS_SETUP_FAULT_TIMING',None)

def worker(rq=None):
    """Use the retained actual trial handlers, preserving every attempt and expected cap failure."""
    from .runtime import configure_rpc_timeout
    configure_rpc_timeout()
    from experiments.readiness import campaign,prerequisites
    from experiments.instrumentation.records import source_manifest
    from experiments.readiness.outcomes import reference_failure
    from .pipeline import selected
    catalog=campaign.load();out=ROOT/'results/formal/phase4_7-v0.9';out.mkdir(parents=True,exist_ok=True)
    started=time.time_ns()
    ledger=out/'reproduction_attempts.jsonl'
    allowed=[1,2,3,4] if rq is None else [1,rq] if rq!=1 else [1]
    for q in allowed:
        meta=ROOT/f'results/manifests/formal_RQ{q}';meta.mkdir(parents=True,exist_ok=True)
        if not (meta/'approval.json').exists():
            dump(meta/'approval.json',{'runner_source_sha256':source_manifest()['sha256'],'authorization_source':'Explicit reproduce.py execution command; this is fresh-run metadata, not a historical researcher approval','catalog_sha256':campaign.digest(campaign.CAT)})
    rows=[r for q in allowed for kind in ['warmups','trials'] for r in catalog[kind] if r['RQ']==f'RQ{q}' and not prerequisites.excluded(r)]
    completed=set()
    current_source=source_manifest()['sha256']
    for p in out.rglob('complete.json'):
        value=load(p);meta=load(p.parent/value['successful_attempt']/'identity.json')
        assert value['source_sha256']==meta['source']['sha256']==current_source,'Production source changed: do not merge completed trials across source versions'
        assert value['configuration_sha256']==meta['configuration_sha256']
        completed.add(value['trial_id'])
    for p in out.rglob('reference_failure_complete.json'):completed.add(load(p)['independent_trial_id'])
    for row in rows:
        if row['trial_id'] in completed:continue
        if row['handler'] in ['historical_attestation','retained_batching']:
            # Never call reused measurements a fresh proof or new batching run.
            event={'trial_id':row['trial_id'],'status':'HISTORICAL_REFERENCE_ONLY','handler':row['handler']}
        else:
            event={'trial_id':row['trial_id'],'status':'STARTED','configuration':row['configuration'],'seed':row['dataset_seed'],'start_ns':time.time_ns(),'utc_start_ns':time.time_ns(),'experiment':row['experiment_id'],'experiment_id':row['experiment_id'],'warmup':row['trial_kind']=='WARMUP','architecture':row['architecture']}
            with ledger.open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
            try:campaign.dispatch(row,out);event['status']='SUCCESS'
            except Exception as e:
                observed=reference_failure(row,out,source_manifest()['sha256'],campaign.digest(campaign.CAT)) if row['handler']=='confirmation' else None
                event.update(status='GAS_LIMIT_FAILURE' if observed else 'FAILED',error_type=type(e).__name__,error=str(e))
                if not observed:
                    from .pipeline import jl
                    ident=campaign.identity(row);trial=out/ident['architecture']/ident['experimental_path']/ident['trial_id'];attempts=sorted(trial.glob('attempt-*'))
                    if attempts:
                        tx=[v for f in attempts[-1].glob('records-*.jsonl') for v in jl(f) if v['kind']=='transaction' and v.get('receipt_status')==0]
                        if tx and tx[-1].get('gas_used')==tx[-1].get('gas_allowance'):event['status']='GAS_LIMIT_FAILURE'
        event['end_ns']=time.time_ns()
        event.setdefault('experiment',row['experiment_id']);event.setdefault('experiment_id',row['experiment_id'])
        event.setdefault('warmup',row['trial_kind']=='WARMUP')
        event.setdefault('utc_start_ns',event['end_ns'])
        event['utc_end_ns']=event['end_ns'];event['elapsed_seconds']=(event['end_ns']-event.get('start_ns',event['end_ns']))/1e9
        if event['status']=='GAS_LIMIT_FAILURE' and not (row['handler']=='confirmation' or row['RQ']=='RQ4' and row['architecture']=='MOCV' and row['configuration']['epochs']==1):
            event['status']='FAILED'
        with ledger.open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
        meta=ROOT/f"results/manifests/formal_{row['RQ']}";meta.mkdir(parents=True,exist_ok=True)
        filename='stage_history.jsonl' if row['RQ']=='RQ3' else 'attempts.jsonl'
        with (meta/filename).open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
        if event['status']=='FAILED':raise RuntimeError('Fresh trial failed; all records retained: '+row['trial_id'])
    for q in allowed:
        meta=ROOT/f'results/manifests/formal_RQ{q}';meta.mkdir(parents=True,exist_ok=True)
        ended=time.time_ns()
        with (meta/'sessions.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps({'status':'EXECUTION_FINISHED','utc_start_ns':started,'utc_end_ns':ended,'campaign_elapsed_seconds':(ended-started)/1e9})+'\n')
    return 0

if __name__=='__main__':
    raise SystemExit(worker(int(sys.argv[2]) if len(sys.argv)>2 else None))
