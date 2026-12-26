"""Only v0.9 correctness/accountability and matching-baseline prerequisites."""
import json
from .campaign import ROOT,selected_attempts

def excluded(row):return row['configuration'].get('scenario')=='unavailable'
def requirements(experiment,catalog):
    if experiment['RQ']=='RQ1' or experiment['handler'] in ('historical_attestation','retained_batching'):return []
    return [t['trial_id'] for t in catalog['trials'] if t['RQ']=='RQ1' and t['handler'] not in ('relation','plausible') and not excluded(t)]

def enforce(experiment,catalog,output):
    required=requirements(experiment,catalog)
    if not required:return {'status':'PASS','requires_prior_RQ1':False}
    selected=selected_attempts(output);missing=sorted(set(required)-set(selected))
    if missing:raise RuntimeError('Required RQ1 correctness/accountability trials incomplete: '+str(len(missing))+' logical trials; no dependent performance execution authorized.')
    for key in required:
        item=selected[key];folder=__import__('pathlib').Path(item['directory'])
        result=folder/'scenario_result.json' if (folder/'scenario_result.json').exists() else folder/'execution.json'
        assert json.loads(result.read_text())['status']=='PASS','Failed correctness/accountability result: '+key
    # Baseline parity is established from actual retained endpoint records under
    # unchanged mechanism hashes; each future trial additionally checks its own oracle.
    from .freeze import verify
    verify()
    evidence=json.loads((ROOT/'archive/source_changes/phase4_7/readiness_checks.json').read_text())
    paths=experiment['architectures']
    for path in paths:
        name='legacy_TPV-V' if path=='TPV-V' else 'tpv-6-5' if path=='TPV-D' else 'legacy_MOCV' if path=='MOCV' else 'final_HDVS_instrumentation'
        assert evidence['checks'][name]['status']=='PASS','Missing actual baseline parity evidence: '+name
    return {'status':'PASS','RQ1_required_trials':len(required),'baseline_parity':'retained actual endpoint evidence under unchanged mechanism freeze; per-trial independent numerical assertions remain mandatory'}
