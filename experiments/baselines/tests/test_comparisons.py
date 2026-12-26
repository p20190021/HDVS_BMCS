"""Focused Phase4.5 checks only. Reuse completed F0/delivery executions."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'src'))
from experiments.baselines.shared.runtime import Chain,compile_contracts,json_default
from experiments.baselines.mocv.run import execute
from experiments.baselines.tpv.run import run_v
from protocol.storage import IPFSStorage

OUT=ROOT/'archive/source_changes/phase4_5'

def boundary_fixture():
    # One cohort covers exact SMT, exact majority, half-up and zero-peer rejection.
    rows=[]
    for i in range(6):
        rows.append([
            [0]*32 if i==0 else ([0]*17+[10*i]*15 if i<4 else [10*i]*32),
            [0]*32 if i==0 else ([0]*16+[10*i]*16 if i<4 else [10*i]*32),
            [0]*32 if i<3 else [10*i]*32,
            [10*i]*32,
        ])
    return rows

def test_boundary_parity_and_signature_binding():
    raw=boundary_fixture();folder=OUT/'boundaries';art=compile_contracts(folder/'compiler')
    chain=Chain('http://127.0.0.1:18547',folder/'mocv');storage=IPFSStorage('http://127.0.0.1:15001')
    mocv=execute(chain,art,storage,ne=1,m=4,n=32,originals=raw,sigma=0,smt=5000,mtv=5000)
    (chain.output/'execution.json').write_text(json.dumps(mocv,indent=2,default=json_default))
    chain=Chain('http://127.0.0.1:18547',folder/'tpv_v');storage=IPFSStorage('http://127.0.0.1:15001')
    tpv=run_v(chain,art,storage,ne=1,m=4,n=32,originals=raw,sigma=0,smt=5000,mtv=5000)
    (chain.output/'execution.json').write_text(json.dumps(tpv,indent=2,default=json_default))
    assert mocv['outputs'][0]['output']==tpv['outputs'][0]['output']
    out=mocv['outputs'][0]['output'];assert out['scores'][0]==[5313,5000,10000,0] and out['acceptance'][0]==[1,1,1,0]
    # Same authorized identity/frozen data, different comparison contract: old signature fails.
    old_contract=chain.w3.eth.contract(address=tpv['contract'],abi=art['TPVResult']['abi'])
    tx=next(x for x in chain.transactions if x['operation']=='TPV_primary_terminal_result')
    _,args=old_contract.decode_function_input(chain.w3.eth.get_transaction(tx['transaction'])['input'])
    dep=next(x for x in chain.deployments if x.get('contract')=='BRSC');broker=dep['address']
    other=chain.deploy(art['TPVResult'],broker,chain.owner,bytes(old_contract.functions.configuration().call()),6,4)
    chain.send(other.functions.freezeEpoch(0,bytes.fromhex('11'*32)))
    chain.send(other.functions.recordResult(0,args['output'],args['flags'],args['signature']),label='reject_substituted_contract_context',success=False)
    assert other.functions.nextEpoch().call()==0 and not other.functions.results(0).call()

def test_reuse_completed_f0_and_delivery_evidence():
    mocv=json.loads((OUT/'mocv/execution.json').read_text());tpv=json.loads((OUT/'tpv_v/execution.json').read_text())
    assert mocv['status']==tpv['status']=='PASS'
    assert all(x['output']==mocv['outputs'][0]['output'] for x in tpv['outputs'])
    assert tpv['worker']['validation_runs']==tpv['epochs']==2
    native=json.loads((ROOT/'archive/source_changes/phase4_4D_final/native_reference_checks.json').read_text())
    # Reuse accepted HDVS independent-check evidence; no new proposed-workflow execution.
    assert all(x['numerical_disagreements']==0 for x in native)
    hdvs=json.loads((ROOT/'archive/source_changes/phase4_4D_final/participant_mismatch/execution.json').read_text())
    expected=mocv['outputs'][0]['output'];signed=hdvs['epoch_outputs'][0]
    assert signed['signed_acceptance']==expected['acceptance'] and signed['signed_scores']==expected['scores']
    assert hdvs['mandatory_verifications']==hdvs['actual_enclave_Algorithm1_runs']==1
    for ns in (1,2):
        d=json.loads((OUT/f'tpv_d_ns{ns}/execution.json').read_text());assert d['status']=='PASS'
        assert d['unique_ingress_count']==6 and d['unique_egress_count']==6*ns
        counts={(role,op):sum(x['operation']==op and x['role']==role for x in d['operations']) for role in ('publisher','enclave','requester') for op in ('encrypt','decrypt')}
        assert counts[('publisher','encrypt')]==6 and counts[('enclave','decrypt')]==6
        assert counts[('enclave','encrypt')]==counts[('requester','decrypt')]==6*ns
        assert sum(x['operation']=='Algorithm1' for x in d['operations'])==1
        assert all(x['success'] for x in d['ipfs']+d['worker_ipfs'])
        if ns==2:assert d['cross_recipient_rejected']
