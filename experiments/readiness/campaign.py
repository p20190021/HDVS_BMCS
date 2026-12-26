"""Approval-gated v0.9 dispatch, append-only attempts and resumable logical trials.

Preparation/listing never executes a protocol. No approval file is shipped.
"""
import argparse, hashlib, json, os, platform, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
CAT=ROOT/'results/manifests/phase4_7/campaign_catalog.json'

# These are experimental adapter gaps, not defects in the frozen mechanisms.
BLOCKERS={}

def load():return json.loads(CAT.read_text())
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def readiness(experiment):
    handler=experiment['handler']
    if handler in BLOCKERS:return 'BLOCKED',BLOCKERS[handler]
    if handler in ('historical_attestation','retained_batching'):
        return 'READY_WITH_CONDITIONS','Reference index prepared; retain historical versions and original measurements, not new trials.'
    if experiment['RQ']=='RQ1':return 'READY','Implemented formal adapter and semantic export; limited representative execution or matching retained evidence. Researcher approval required; unavailable legacy slot excluded.'
    return 'READY_WITH_CONDITIONS','Implemented runner and semantic export. Required RQ1 gates precede performance; prescribed upper-workload feasibility remains an actual execution outcome, never an assumed success.'

def identity(row):
    return {'campaign_id':'phase4_7-v0.9','run_id':row['trial_id'],'trial_id':row['trial_id'],
      'paired_workload_id':row.get('paired_workload_id',row['trial_id']),
      'workload_configuration_id':row.get('configuration_id',row['trial_id']),
      'architecture':'HDVS_BMCS' if row['architecture'].startswith('HDVS') else row['architecture'],
      'experimental_path':row['architecture'],'observation_class':row['observation_class'],
      'trial_kind':row['trial_kind'],'research_question':row['RQ'],'experiment_id':row['experiment_id'],
      'dataset_seed':row['dataset_seed'],'iteration':row['iteration']}

def selected_attempts(root,allow_development=False):
    """One earliest valid success per logical trial, retaining every failed attempt.

    Only complete.json selects a sample; interrupted status or a loose SUCCESS file
    never promotes an observation. Slow successful trials are never filtered.
    """
    selected={}
    for path in sorted(Path(root).rglob('complete.json')):
        done=json.loads(path.read_text());attempt=path.parent/done['successful_attempt']
        meta=json.loads((attempt/'identity.json').read_text())
        if meta['observation_class']!='FORMAL' or meta['trial_kind']!='MEASURED':
            if not allow_development:continue
        assert json.loads((attempt/'status.json').read_text())['status']=='SUCCESS'
        assert meta['trial_id']==done['independent_trial_id']
        assert meta['configuration_sha256']==done['configuration_sha256']
        assert meta['source']['sha256']==done['source_sha256']
        for name,value in meta['source']['files'].items():
            import zipfile
            with zipfile.ZipFile(attempt/'source_snapshot.zip') as archive:
                assert hashlib.sha256(archive.read(name)).hexdigest()==value
        key=meta['trial_id'];assert key not in selected,'duplicate logical trial: '+key
        selected[key]={'directory':str(attempt),'identity':meta}
    return selected

def dispatch(row,output):
    from .data import TrialWorkload
    from experiments.instrumentation.records import RunStore,dump
    if row['handler']=='confirmation':row=resolve_confirmation(row,output)
    ident=identity(row);cfg=row['configuration'];path=row['architecture'];handler=row['handler']
    if handler in BLOCKERS:raise RuntimeError(BLOCKERS[handler])
    if handler=='financial':
        from .financial import run
        return run(row,output,ident)
    if handler in ('setup','evidence'):
        from .diagnostics import run
        return run(row,output,ident)
    if handler=='guard':
        from .scenarios import run
        return run(row,output,ident)
    if handler in ('historical_attestation','retained_batching'):
        index=json.loads((ROOT/'results/manifests/phase4_7/reference_index.json').read_text())
        reference=index['historical_attestation' if handler=='historical_attestation' else 'flexible_batching']
        source=ROOT/reference['path'];assert digest(source)==reference['sha256']
        target=Path(output)/'_references'/row['trial_id'];target.mkdir(parents=True,exist_ok=True)
        destination=target/'reference.json'
        if destination.exists():return {'status':'SKIPPED_COMPLETED_REFERENCE'}
        # A reference is never relabelled as a new independent formal sample.
        dump(destination,{'trial_id':row['trial_id'],'observation_class':reference['classification'],'new_measurements':0,'reference':reference,'source_data':json.loads(source.read_text())})
        return {'status':'REFERENCE_INDEXED','directory':str(target)}
    if handler in ('relation','plausible'):
        from .relation import run
        return run(row,output,ident)
    if path=='TPV-D':
        from .tpv import run
        return run(Path(output)/row['trial_id'],cfg['publishers'],cfg['subscribers'],row['dataset_seed'],cfg['rows'],cfg['columns'],True,ident)
    workload=TrialWorkload(row)
    if path in ('MOCV','TPV-V'):
        from experiments.instrumentation.chain import Profile
        profile=Profile.extended() if cfg.get('profile')=='extended-local' else Profile()
        request={'configuration':cfg,'architecture':path,'cohorts':workload.cohorts(),'identity':ident,'seed':row['dataset_seed'],'profile':profile.__dict__,'output':str(Path(output).resolve()),'resume':True}
        target=Path(output)/'_dispatch'/row['trial_id'];target.mkdir(parents=True,exist_ok=True)
        number=len(list(target.glob('request-*.json')))+1;req=target/f'request-{number:03}.json';dump(req,request)
        env=os.environ.copy();env['PYTHONDONTWRITEBYTECODE']='1'
        # A separate interpreter pins the original ABI; never mix legacy modules into HDVS.
        return subprocess.run([sys.executable,'-B','-W','ignore','-m','experiments.readiness.legacy_entry',str(req)],cwd=ROOT,env=env,check=True).returncode
    from experiments.instrumentation.run import execute_one
    from experiments.instrumentation.chain import Profile
    if path=='HDVS-A':workload.base=__import__('dataclasses').replace(workload.base,adjudication_percent=100)
    profile=Profile.extended() if cfg.get('profile')=='extended-local' else Profile()
    return execute_one(path,workload,Path(output),row['trial_id'],profile,True,False,True,None,False,ident,cfg.get('mutation','score'))

def resolve_confirmation(row,output):
    """Select after the extended runs; measure a complete fresh reference-cap path."""
    cfg=row['configuration'];matches=[]
    for selected in selected_attempts(output).values():
        meta=selected['identity']
        if meta.get('experiment_id')!='RQ3-scalability' or meta['experimental_path']!=row['architecture']:continue
        candidate=meta['configuration'].get('workload',meta['configuration'].get('configuration',meta['configuration']))
        if any(candidate.get(k)!=cfg.get(k) for k in ('publishers','subscribers','epochs','rows','columns')):continue
        folder=Path(selected['directory']);transactions=[json.loads(line) for p in folder.glob('records-*.jsonl') for line in p.read_text().splitlines()]
        actual=[t for t in transactions if validation_transaction(t,row['architecture']) and t.get('receipt_status')==1]
        if actual:matches.append((max(t['gas_used'] for t in actual),meta['dataset_seed'],str(folder),meta['trial_id']))
    if len(matches)!=10:raise RuntimeError('Confirmation requires all ten completed extended-profile repetitions for this configuration/path.')
    selected=max(matches,key=lambda v:(v[0],-v[1]));target={**row,'handler':'validation','dataset_seed':selected[1],'configuration':{**cfg,'profile':'reference-cap','selected_extended_max_gas':selected[0],'selected_source_trial_id':selected[3],'selected_source_reference':selected[2]}}
    return target

def validation_transaction(row,path):
    if row['kind']!='transaction':return False
    if path=='MOCV':return row.get('operation')=='MOCV_Algorithm1_terminal'
    if path=='TPV-V':return row.get('operation')=='TPV_primary_terminal_result'
    # Current HDVS runtime scope contains claim plus the actual terminal
    # finalization/adjudication receipt. Service internals may have a generic
    # observer label; never omit that receipt because of its display label.
    return row.get('stage')=='runtime'

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('list')
    for name in ('plan','run'):
        p=sub.add_parser(name);p.add_argument('--experiment',required=True);p.add_argument('--approval-file');p.add_argument('--output',default='results/formal/phase4_7-v0.9');p.add_argument('--warmup',action='store_true');p.add_argument('--trial-id')
    args=parser.parse_args();catalog=load()
    if args.command=='list':
        print(json.dumps([{**e,'readiness':readiness(e)} for e in catalog['experiments']],indent=2));return
    exp=next(e for e in catalog['experiments'] if e['experiment_id']==args.experiment)
    from .prerequisites import excluded,enforce
    rows=[r for r in catalog['warmups' if args.warmup else 'trials'] if r['experiment_id']==args.experiment and not excluded(r) and (not args.trial_id or r['trial_id']==args.trial_id)]
    if args.command=='plan':print(json.dumps({'experiment':exp,'readiness':readiness(exp),'slots':len(rows),'trials':rows},indent=2));return
    # This gate records explicit future researcher approval. Phase4.7 supplies no token.
    if not args.approval_file:parser.error('Formal execution is not authorized in Phase4.7; a future explicit researcher approval file is required.')
    approval=json.loads(Path(args.approval_file).read_text())
    assert approval.get('researcher_approved') is True
    assert args.experiment in approval.get('experiments',[])
    assert approval['catalog_sha256']==digest(CAT)
    from .freeze import verify
    verify()
    assert approval['freeze_sha256']==digest(ROOT/'archive/source_changes/phase4_7/architecture_freeze.json')
    from experiments.instrumentation.records import source_manifest
    assert approval['runner_source_sha256']==source_manifest()['sha256']
    status,reason=readiness(exp)
    if status=='BLOCKED':parser.error(reason)
    output=Path(args.output).resolve();output.relative_to((ROOT/'results/formal').resolve())
    enforce(exp,catalog,output)
    output.mkdir(parents=True,exist_ok=True);ledger=output/'campaign_attempts.jsonl'
    done=selected_attempts(output)
    for row in rows:
        if row['trial_id'] in done:continue
        ident=identity(row);negative=output/ident['architecture']/ident['experimental_path']/ident['run_id']/'reference_failure_complete.json'
        if negative.exists():
            previous=json.loads(negative.read_text());assert previous['source_sha256']==source_manifest()['sha256'] and previous['catalog_sha256']==digest(CAT),'completed negative confirmation source/config changed'
            continue
        prior=[json.loads(line) for line in ledger.read_text().splitlines()] if ledger.exists() else []
        attempt=1+sum(e['trial_id']==row['trial_id'] and e['status']=='STARTED' for e in prior)
        event={'trial_id':row['trial_id'],'attempt_id':attempt,'experiment_id':args.experiment,'configuration':row['configuration'],'configuration_sha256':hashlib.sha256(json.dumps(row['configuration'],sort_keys=True).encode()).hexdigest(),'dataset_seed':row['dataset_seed'],'iteration':row['iteration'],'trial_kind':row['trial_kind'],'catalog_sha256':digest(CAT),'runner_source_sha256':source_manifest()['sha256'],'environment':platform.platform(),'utc_start_ns':time.time_ns(),'raw_measurement_root':str(output),'status':'STARTED'}
        with ledger.open('a') as f:f.write(json.dumps(event)+'\n')
        try:dispatch(row,output);event['status']='SUCCESS'
        except Exception as exc:
            event.update(status='FAILED',error_type=type(exc).__name__)
            if row['handler']=='confirmation':
                from .outcomes import reference_failure
                observed=reference_failure(row,output,source_manifest()['sha256'],digest(CAT))
                if observed:event.update(status=observed['status'],raw_reference=observed['raw_reference'])
        event['utc_complete_ns']=time.time_ns()
        with ledger.open('a') as f:f.write(json.dumps(event)+'\n')
        if event['status']=='FAILED':raise RuntimeError('Trial failed; records retained. Resume explicitly; no automatic removal of failures.')
if __name__=='__main__':main()
