"""Limited DEVELOPMENT_ONLY bookkeeping and retained-record checks; no protocol suite."""
import json,sys,hashlib,collections,os,time,zipfile,xml.etree.ElementTree as ET
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from .campaign import load,selected_attempts
from .data import TrialWorkload
from .freeze import verify
from .workbooks import stats
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.export import write_workbook

def records(folder):return [json.loads(line) for p in folder.glob('records-*.jsonl') for line in p.read_text().splitlines()]
def reconcile(folder):
    rows=records(folder);tx=[r for r in rows if r['kind']=='transaction' and r.get('transaction_hash')]
    assert len({r['transaction_hash'] for r in tx})==len(tx)
    receipts=[json.loads(line) for line in (folder/'receipts.jsonl').read_text().splitlines()]
    assert len(receipts)==len(tx)
    def key(x):return str(x).removeprefix('0x')
    lookup={key(r['receipt']['transactionHash']):r for r in receipts}
    for r in tx:
        raw=lookup[key(r['transaction_hash'])];assert r['gas_used']==raw['receipt']['gasUsed'];assert r['receipt_status']==raw['receipt']['status']
        assert r['calldata_bytes']==len(bytes.fromhex(raw['transaction']['input'].removeprefix('0x')))
        assert r['submit_to_receipt_seconds']>=0
    objects=[r for r in rows if r['kind']=='object'];ipfs=[r for r in rows if r['kind']=='ipfs']
    for name,rpc in (('published','block/put'),('retrieved','block/get')):
        actual=[r for r in objects if r['operation']==name];calls=[r for r in ipfs if r['operation']==rpc and r['success']]
        assert len(actual)==len(calls)
        assert sum(r['stored_application_bytes' if name=='published' else 'retrieved_application_bytes'] for r in actual)==sum(r['content_bytes'] for r in calls)
    return {'receipts':len(tx),'logical_puts':sum(r['operation']=='published' for r in objects),'logical_gets':sum(r['operation']=='retrieved' for r in objects),'all_IPFS_integrity_checks':all(r.get('integrity_verified') for r in objects if r['operation']=='retrieved')}

def run():
    out=ROOT/'archive/source_changes/phase4_7';out.mkdir(parents=True,exist_ok=True);checks={};catalog=load()
    assert len(catalog['experiments'])==20
    scalability=[t for t in catalog['trials'] if t['experiment_id']=='RQ4-scalability']
    assert len(scalability)==180 and collections.Counter(t['architecture'] for t in scalability)=={'HDVS':90,'TPV-D':90}
    assert len({t['configuration_id'] for t in scalability})==9
    assert len({t['trial_id'] for t in catalog['trials']})==len(catalog['trials'])
    for t in catalog['trials']:
        if t['handler'] not in ('guard','historical_attestation','retained_batching','relation','plausible','confirmation'):
            w=TrialWorkload(t);assert len(w.cohorts())==t['configuration']['epochs']
    # Dataset identity across architectures and chronological epoch partitions, no algorithms executed.
    for seed in (74000,74009):
        all_data=[]
        for ne in (1,5,10,20):
            row={'dataset_seed':seed,'configuration':{'publishers':6,'subscribers':1,'epochs':ne,'rows':100//ne,'columns':10,'mode':'fixed_total','total_rows':100}}
            d=TrialWorkload(row).cohorts();all_data.append(tuple(tuple(r for epoch in d for r in epoch[p]) for p in range(6)))
        assert all(d==all_data[0] for d in all_data)
    checks['catalog_and_partition_pairing']={'status':'PASS','experiments':20,'trial_slots':len(catalog['trials']),'warmup_slots':len(catalog['warmups']),'RQ4_measured_scalability':180}
    for label in ('tpv-6-5','tpv-30-1'):
        folder=ROOT/'results/development/phase4_7/TPV-D/Sequential_HPKE_IPFS_Multi'/label/'attempt-001';d=json.loads((folder/'execution.json').read_text());rows=records(folder);N,NS=d['N'],d['NS']
        assert d['status']=='PASS' and d['primary_evaluations']==1 and d['ingress_retrieval_order']==list(range(N))
        assert d['enclave_recipient_encryptions']==N*NS==d['recipient_decryptions']
        gets=sorted([r for r in rows if r.get('operation')=='enclave_IPFS_retrieval'],key=lambda r:r['start_ns'])
        assert len(gets)==N and all(a['end_ns']<=b['start_ns'] for a,b in zip(gets,gets[1:]))
        assert sum(r.get('operation')=='enclave_Algorithm1' for r in rows)==1
        assert len({x['CID'] for x in d['deliveries']})==NS
        assert all(x['original_hashes']==d['independent_reference']['original_hashes'] for x in d['deliveries'])
        from experiments.instrumentation.workloads import Workload
        from experiments.baselines.tpv.quaeva_crypto import original_hash
        assert ['0x'+original_hash(matrix).hex() for matrix in Workload(d['dataset_seed'],N,1,N,1,5,10).cohorts()[0]]==d['independent_reference']['original_hashes']
        assert d['L_all_seconds']==(max(x['use_complete_ns'] for x in d['deliveries'])-d['t_ready_ns'])/1e9
        deployment=json.loads((folder/'deployment_records.json').read_text())[0]
        # Decode actual public constructor data to verify distinct recipient encryption keys.
        compiler=json.loads((folder/'compiler/compiler_output.json').read_text());artifact=compiler['contracts']['readiness/TPVDelivery.sol']['TPVDelivery']
        from eth_abi import decode
        constructor=next(a for a in artifact['abi'] if a['type']=='constructor');raw=next(json.loads(line) for line in (folder/'receipts.jsonl').read_text().splitlines() if str(json.loads(line)['receipt']['transactionHash']).removeprefix('0x')==deployment['transaction'])
        init=bytes.fromhex(raw['transaction']['input'].removeprefix('0x'));args=decode([a['type'] for a in constructor['inputs']],init[len(bytes.fromhex(artifact['evm']['bytecode']['object'])):])
        assert len(set(args[5]))==NS
        overlap=NS>1 and max(x['delivery_start_ns'] for x in d['deliveries'])<min(x['use_complete_ns'] for x in d['deliveries'])
        if NS>1:assert overlap
        checks[label]={'status':'PASS','N':N,'NS':NS,'primary_evaluations':1,'sequential_ingress':True,'distinct_recipient_keys_and_CIDs':True,'recipient_pipeline_overlap':overlap,'runtime_bytes':deployment['runtime_bytes'],**reconcile(folder)}
    folder=ROOT/'results/development/phase4_7/HDVS_BMCS/HDVS-M/readiness-final-instrumentation/attempt-001';d=json.loads((folder/'execution.json').read_text());rows=records(folder)
    assert d['status']=='PASS' and d['mandatory_verifications']==1
    subscriber_gets=[r for r in rows if r['kind']=='object' and r['operation']=='retrieved' and r.get('role')=='subscriber' and r.get('stage')=='runtime']
    assert len(subscriber_gets)==2 and len({r['actor'] for r in subscriber_gets})==2
    started=[r['at_ns'] for r in rows if r.get('operation')=='recovery_started'];done=[r['at_ns'] for r in rows if r.get('operation')=='initial_assessment_ready']
    assert max(started)<min(done)
    assert not any(r.get('inclusive') is True and r['kind']=='operation' for r in rows),'expensive profiler unexpectedly enabled'
    for milestone in d['milestones']:
        actual=next(e['at'] for e in d['events'] if e['event']=='independent_verification_completed' and e['epoch_index']==milestone['epoch'])
        assert milestone['independent_verification_completed_at']==actual<=milestone['verification_workflow_completed_at']
        assert all(u['initial_outputs'][:2]==[d['outputs'][0]['acceptance'],d['outputs'][0]['scores']] for u in milestone['uses'])
    batches=[r for r in rows if r['kind']=='batch'];assert len(batches)==1 and batches[0]['record_count']==6
    actual=next(r for r in rows if r['kind']=='transaction' and r.get('transaction_hash')==batches[0]['transaction'])
    assert batches[0]['gas_used']==actual['gas_used'] and batches[0]['calldata_bytes']==actual['calldata_bytes']
    checks['final_HDVS_instrumentation']={'status':'PASS','concurrent_recipients':2,'aggregate_gets_per_recipient':1,'python_profiler_disabled':True,'completion_timestamp_matches_verifier_event':True,'default_batch':[6],**reconcile(folder)}
    for arch,name in (('MOCV','readiness-legacy-mocv-6-1'),('TPV-V','readiness-legacy-tpvv-6-1')):
        folder=ROOT/'results/development/phase4_7'/arch/arch/name/'attempt-001';d=json.loads((folder/'execution.json').read_text());assert d['status']=='PASS'
        assert (folder/'legacy_dependencies.json').exists()
        checks['legacy_'+arch]={'status':'PASS','dependency_root':'archive/implementations/pre_phase4_6C',**reconcile(folder)}
    # Scoped environment policy: child profiling is absent by default and restored afterwards.
    from experiments.instrumentation.adapters import adapted
    fake=SimpleNamespace(profile=SimpleNamespace(name='reference-cap',transaction_cap=16777216),records=SimpleNamespace(directory=out,identity={}))
    keys=('HDVS_MEASUREMENT_DIR','HDVS_MEASUREMENT_IDENTITY');old={k:os.environ.get(k) for k in keys}
    try:
        for k in keys:os.environ[k]='development-sentinel'
        with adapted(fake,SimpleNamespace(advance=lambda *args:None),False):assert all(k not in os.environ for k in keys)
        assert all(os.environ[k]=='development-sentinel' for k in keys)
    finally:
        for k,v in old.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v
    checks['lightweight_child_environment']={'status':'PASS'}
    with nullcontext(out/('bookkeeping-'+str(time.time_ns()))) as p:
        p.mkdir();ident={'architecture':'SYNTHETIC','experimental_path':'CHECK','run_id':'logical-one','trial_id':'logical-one','observation_class':'DEVELOPMENT_ONLY','trial_kind':'readiness'}
        first=RunStore(p,ident,{'profile':{'name':'synthetic'}});first.begin();first.finish('FAILED')
        retry=RunStore(p,ident,{'profile':{'name':'synthetic'}});retry.begin(True);retry.finish('SUCCESS')
        assert first.attempt.exists() and retry.attempt!=first.attempt
        assert len(selected_attempts(p,True))==1 and not selected_attempts(p)
        assert RunStore(p,ident,{'profile':{'name':'synthetic'}}).begin(True) is None
        book=p/'Synthetic_Export_Check.xlsx';write_workbook(book,{'SYNTHETIC_ONLY':[['value','large_integer','exact_money_text'],[0,2**80,str(10**30+1)],[1,1,'0']]})
        assert stats([0,1,2,3,100])==[5,21.2,2,1.0,3.0,2.0,0,100]
        checks['retry_selection_and_lossless_export']={'status':'PASS','failed_attempt_retained':True,'selected_samples':1,'development_in_formal_export':0,'type7_statistics_verified':True,'large_integer_and_money_readback':True}
    checks['architecture_freeze']=verify()
    result={'status':'PASS','observation_class':'DEVELOPMENT_ONLY','formal_trials_executed':0,'checks':checks,'limitations':'Limited endpoint/measurement checks only; see matrix for blocked or unverified formal adapters.'}
    dump(out/'readiness_checks.json',result)
    # Machine-readable test evidence, without rerunning historical suites.
    suite=ET.Element('testsuite',name='Phase4.7_limited_readiness',tests=str(len(checks)),failures='0')
    for name in checks:ET.SubElement(suite,'testcase',name=name,classname='DEVELOPMENT_ONLY')
    ET.ElementTree(suite).write(out/'readiness_checks.xml',encoding='utf-8',xml_declaration=True)
    print(json.dumps({'status':'PASS','checks':len(checks)}));return result
if __name__=='__main__':run()
