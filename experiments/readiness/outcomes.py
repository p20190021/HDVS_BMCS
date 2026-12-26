"""Retain actual gas-limit failures without converting them to successful trials."""
import json
from pathlib import Path

def failure_class(exc,folder):
    actual=[json.loads(line) for p in Path(folder).glob('records-*.jsonl') for line in p.read_text().splitlines()]
    tx=[r for r in actual if r['kind']=='transaction']
    if tx and tx[-1].get('failure_class')=='gas_exhaustion':return 'gas_limit'
    if any(s in str(exc).lower() for s in ('out of gas','exceeds block gas limit','gas required exceeds allowance')):return 'gas_limit'
    return 'execution_failure'

def reference_failure(row,output,source_hash,catalog_hash):
    from .campaign import identity
    ident=identity(row);trial=Path(output)/ident['architecture']/ident['experimental_path']/ident['run_id'];attempts=sorted(trial.glob('attempt-*'))
    if not attempts:return None
    attempt=attempts[-1];failure=attempt/'failure.json'
    if not failure.exists() or json.loads(failure.read_text()).get('failure_class')!='gas_limit':return None
    meta=json.loads((attempt/'identity.json').read_text())
    result={'status':'OBSERVED_INFEASIBLE_REFERENCE_CAP','independent_trial_id':row['trial_id'],'failed_attempt':attempt.name,'failure_class':'gas_limit','source_sha256':source_hash,'catalog_sha256':catalog_hash,'dataset_seed':meta['dataset_seed'],'raw_reference':str(failure),'counts_as_successful_protocol_trial':False}
    (trial/'reference_failure_complete.json').write_text(json.dumps(result,indent=2));return result
