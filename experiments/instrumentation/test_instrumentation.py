"""Small instrumentation checks; no historical protocol suites or campaigns."""
import json,sys,uuid
from contextlib import nullcontext
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'src'))
from experiments.instrumentation.workloads import Workload,seed_manifest
from experiments.instrumentation.records import RunStore,latency,sha
from experiments.instrumentation.aggregation import summarize,quantile,interval_union

def load_records():
    return [json.loads(line) for p in (ROOT/'results/development/phase4_6').rglob('records-*.jsonl') for line in p.read_text().splitlines()]

def test_seed_pairing_partitions_and_trial_order():
    seed=990001;a=Workload(seed,epochs=2,mode='fixed_total',total_rows=10).cohorts();whole=Workload(seed,rows=10).cohorts()[0]
    assert a[0]!=a[1]
    assert all(a[0][i]+a[1][i]==whole[i] for i in range(6))
    assert a[0]==Workload(seed,subscribers=2).cohorts()[0]==Workload(seed).cohorts()[0]
    manifest=seed_manifest();assert manifest['formal_execution_authorized'] is False
    counts={p:[0]*4 for p in ['MOCV','TPV-V','HDVS-M','HDVS-A']}
    for row in manifest['trial_order']:
        for i,path in enumerate(row['paths']):counts[path][i]+=1
    assert all(max(v)-min(v)<=1 for v in counts.values())

def test_checkpoint_and_statistics():
    with nullcontext(ROOT/'archive/source_changes/phase4_6'/('unit_checkpoint_'+uuid.uuid4().hex)) as folder:
        identity={'architecture':'UNIT','experimental_path':'UNIT','run_id':'control','trial_id':'one'}
        store=RunStore(folder,identity,{'control':True});assert store.begin() is not None;store.finish('SUCCESS');assert RunStore(folder,identity,{'control':True}).begin(resume=True) is None
        changed=RunStore(folder,identity,{'control':False})
        try:changed.begin(resume=True)
        except AssertionError:pass
        else:raise AssertionError('configuration change reused as completed trial')
    rows=[{'trial_id':str(i),'run_id':str(i),'status':'SUCCESS' if i<9 else 'FAILED','value':i} for i in range(10)]
    s=summarize(rows,'value');assert s['attempted']==10 and s['failed']==1 and s['median']==4
    assert quantile(list(range(10)),.25)==2.25 and interval_union([{'start_ns':0,'end_ns':10},{'start_ns':5,'end_ns':20}])==20

def test_actual_measurements_and_frozen_sources():
    rows=load_records();assert rows
    for kind in ['transaction','ipfs','operation','milestone','numerical','financial']:assert any(x['kind']==kind for x in rows)
    tx=[x for x in rows if x['kind']=='transaction'];assert len(tx)==len({x['transaction_hash'] for x in tx})
    assert all(x['gas_allowance']<=16777216 and x['calldata_bytes']>=0 and x['receipt_status']==1 for x in tx)
    for folder in (ROOT/'results/development/phase4_6').rglob('attempt-*'):
        receipts=folder/'receipts.jsonl'
        if not receipts.exists():continue
        for line in receipts.read_text().splitlines():
            data=json.loads(line);h=data['receipt']['transactionHash'];record=next(t for t in tx if t['transaction_hash'].removeprefix('0x')==h.removeprefix('0x'))
            assert record['gas_used']==data['receipt']['gasUsed'] and record['calldata_bytes']==len(data['transaction']['input'].removeprefix('0x'))//2
    mocv=[x for x in rows if x['architecture']=='MOCV'];calls=[x for x in mocv if x['kind']=='transaction' and x['operation']=='MOCV_Algorithm1_terminal']
    assert calls and all(any(y['kind']=='object' and y['operation']=='retrieved' and y.get('stage')=='validation' and y['at_ns']<x['start_ns'] for y in mocv) for x in calls)
    tpv=[x for x in rows if x['experimental_path']=='TPV-V'];start=next(x for x in tpv if x.get('operation')=='recovery_started');primary=next(x for x in tpv if x.get('operation')=='primary_evaluation_started');recovered=next(x for x in tpv if x.get('operation')=='original_recovered');assessment=next(x for x in tpv if x.get('operation')=='primary_assessment_ready')
    assert max(start['at_ns'],primary['at_ns'])<min(recovered['at_ns'],assessment['at_ns'])
    for path in ['MOCV','TPV-V','TPV-D','HDVS-A']:
        sample=[x for x in rows if x['experimental_path']==path];actors=list({x['actor'] for x in sample if x.get('operation')=='application_consumed' and x.get('epoch')==0})
        result=latency(sample,0,actors);assert result['status']=='SUCCESS' and result['L_all_seconds']>=0
    assert all(x['virtual_seconds_added_to_latency'] is False for x in rows if x['kind']=='clock')
    assert any(x['operation']=='GDH.group_generation' and x['group_type']=='TMK' for x in rows)
    for x in json.loads((ROOT/'archive/source_changes/phase4_6/production_before.json').read_text()):assert sha(ROOT/x['path'])==x['sha256']

def test_exports_are_actual_development_only():
    check=json.loads((ROOT/'results/development/phase4_6_excel_release/export_integrity.json').read_text());assert check['status']=='PASS' and check['development_only']
    assert check['records']==len(load_records())
    for x in check['workbooks'].values():assert 'DEVELOPMENT_ONLY' in x['path'] and sha(x['path'])==x['sha256'] and x['exact_xml_roundtrip']=='PASS'
