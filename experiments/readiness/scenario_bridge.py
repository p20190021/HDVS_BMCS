"""Focused scenario bridge, never collected unless explicitly selected by adapter."""
import sys,os,json
from pathlib import Path
from dataclasses import replace
import pytest
from contextlib import ExitStack,nullcontext
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tests/contracts'),str(ROOT/'tests')]
import test_study_economics as old
from experiments.instrumentation.records import Records,dump
from experiments.instrumentation.chain import MeasuredChain,Profile
from experiments.instrumentation.observer import RPCObserver
from experiments.instrumentation.storage import MeasuredStorage

@pytest.fixture
def context(monkeypatch):
    attempt=Path(os.environ['HDVS_SCENARIO_ATTEMPT']);meta=json.loads((attempt/'identity.json').read_text())
    if os.environ.get('HDVS_SETUP_FAULT_TIMING')=='1':
        meta['counts_as_independent_sample']=False;dump(attempt/'identity.json',meta)
    rec=Records(attempt,{k:v for k,v in meta.items() if k not in ('source','configuration')})
    chain=MeasuredChain(Profile(rpc='http://127.0.0.1:18546'),attempt,rec)
    monkeypatch.setattr(old,'web3',chain.w3);monkeypatch.setattr(old,'OUT',attempt)
    monkeypatch.setattr(old,'send',lambda fn,who,value=0,label='scenario_operation',success=True:chain.send(fn,getattr(who,'address',who),value,label,success))
    monkeypatch.setattr(old,'LocalCAS',lambda *args,**kw:MeasuredStorage('http://127.0.0.1:15001',rec))
    with ExitStack() as stack:
        stack.enter_context(RPCObserver(chain))
        if os.environ.get('HDVS_SETUP_FAULT_TIMING')=='1':
            from experiments.readiness.setup_fault_timing import capture
            stack.enter_context(capture(attempt))
        generator=old.live.__wrapped__();live=next(generator)
        try:yield chain,rec,live,attempt
        finally:
            try:next(generator)
            except StopIteration:pass

def snapshot(c,b,people):
    return {'attempt':c.functions.setupAttempt().call(),'termination':c.functions.terminationReason().call(),'funds':{p:list(c.functions.funds(p).call()) for p in people},'reputation':{p:'N/A (service provider)' if b.functions.registeredSP(p).call() else b.functions.reputationOf(p).call() for p in people}}

def diagnostic_phase(name,rec):
    if os.environ.get('HDVS_SETUP_FAULT_TIMING')!='1':return nullcontext()
    from experiments.readiness.setup_fault_timing import phase
    return phase(name,rec)

def gdh(context,name):
    chain,rec,live,attempt=context;successful=name.endswith('GC_fault');termination=name=='no_replacement_termination'
    # Replacement/termination configurations are the explicit v0.9 exception.
    with diagnostic_phase('rejected_setup',rec):
        data=old.form(live,ns=2,np=2,reserves=0 if termination else 2);b,w,c,subs,pubs,cfg,actors=data
        SP=chain.owner;group=1 if name=='SP_GC_fault' else 0
        setup,storage,hashes,blob=old.establish(data,False,group if successful else None)
    challenger=SP if name=='SP_GC_fault' else pubs[0] if name in ('publisher_GC_fault','false_publisher','no_replacement_termination') else subs[1]
    who=getattr(challenger,'address',challenger);people=[a.address for a in (*subs,*pubs)]+[SP];before=snapshot(c,b,people)
    from protocol.key_setup import participant_key_challenge,process_setup_challenges,admit_member
    from crypto.codec import canonical_decode
    from crypto.task_gdh import FILE_ABI
    from crypto.parameters import P,G,WIDTH
    from key_generation_reference import from_pair,outcome
    record=canonical_decode([FILE_ABI],blob)[0][2][group];peer=setup.enclave if name=='SP_GC_fault' else who
    intermediate=record[2][setup.groups[group].index(peer)-1]
    if name=='SP_GC_fault':
        secret=actors[setup.controller]._attempts[(c.address,1)].exponent
        expected_outcome=from_pair(P,WIDTH,pow(int.from_bytes(setup.public(peer),'big'),secret,P),intermediate,record[3],True)
    else:expected_outcome=outcome(P,G,WIDTH,actors[who]._attempts[(c.address,1)].exponent,setup.public(who),setup.public(setup.controller),intermediate,record[3])
    with diagnostic_phase('dispute',rec):
        call=c.functions.keyGenerationChallenge(1,group,b'') if name=='SP_GC_fault' else participant_key_challenge(actors[who],chain.w3,b.address,c.address,1,group)
        receipt=old.send(call,challenger,label='prescribed_GDH_challenge');events=[]
        for r in process_setup_challenges(chain.w3,b.address,c.address,receipt,storage,w,events):old.record('atomic_signed_Algorithm2',r)
    guilty=setup.controller if successful else who
    assert c.functions.keyChallenge(1).call()[7]==expected_outcome==(2 if successful else 1)
    assert c.functions.excluded(guilty).call() and b.functions.reputationOf(guilty).call()==3000
    affected=set((*setup.subscribers,*setup.publishers))-{guilty}
    split=old.gdh(before['funds'][guilty][1],old.TERMS,len(affected),successful,name=='SP_GC_fault')
    for p in (*setup.subscribers,*setup.publishers):assert c.functions.funds(p).call()[4]==(split['per_recipient'] if p in affected else 0)+(split['challenge'] if successful and p==who else 0)
    assert c.functions.funds(SP).call()[4]==split['verification']+(split['challenge'] if name=='SP_GC_fault' else 0)
    refund_reference=None
    if termination:
        assert c.functions.terminationReason().call()==1
        publisher_advance,subscriber_advance,_,_=old.TERMS.advances(2,[(5,10)])
        refund_reference={a.address:subscriber_advance+split['per_recipient'] for a in subs}
        refund_reference.update({a.address:0 if a.address==guilty else publisher_advance+split['per_recipient'] for a in pubs})
        refund_reference[SP]=split['verification']
        old.pay_and_check(data,refund_reference)
        assert c.functions.settlementState().call()==2 and b.functions.reputationOf(guilty).call()==3000
    else:
        assert c.functions.setupAttempt().call()==2
        with diagnostic_phase('fresh_setup',rec):
            for p in (*c.functions.subscriberRoster().call(),*c.functions.publisherRoster().call()):admit_member(actors[p],chain.w3,b.address,c.address,'subscriber' if p in c.functions.subscriberRoster().call() else 'publisher')
            fresh,*_=old.establish(data);assert fresh.attempt==2 and all(fresh.public(p)!=setup.public(p) for p in fresh.members if p in setup.members)
    after=snapshot(c,b,people)
    assert all(after['reputation'][p]==before['reputation'][p] for p in people if p!=guilty)
    return {'expected_outcome':expected_outcome,'actual_outcome':c.functions.keyChallenge(1).call()[7],'guilty':guilty,'reference':split,'termination_refund_reference':refund_reference,'actual_configuration':{'publishers':2,'subscribers':2,'rows':5,'columns':10,'epochs':1,'replacement_reserves':0 if termination else 2,'reason':'Existing replacement/termination fixture exception in v0.9'},'before':before,'after':after,'attributable_faults':int(successful),'correctly_attributed_faults':int(successful),'required_restarts':int(not termination),'successful_restarts':int(not termination),'unsupported_penalties':0}

def runtime(context,name,family):
    chain,rec,live,attempt=context
    data=old.form(live,ns=3,np=6);b,w,c,subs,pubs,cfg,actors=data;setup,storage,*_=old.establish(data)
    from protocol.runtime import RuntimeService,WorkerPool,assess_epoch,authoritative_outputs
    from protocol.claim import OUTPUT_TYPES
    from crypto.codec import Signer,abi
    from protocol.evidence_workflow import prepare_report,generate_report,publish_aggregate,read_epoch,retrieve_blobs
    from crypto.nonce import NonceStore
    from crypto.reports import Evidence,Header,decrypt_report
    from eth_utils import keccak
    people=[a.address for a in (*subs,*pubs)];before=snapshot(c,b,people)
    # These are the existing fixture mutations, applied before authenticated publication.
    defect=name in ('copied_ciphertext','invalid_alleged','invalid_missed')
    originals=old.evidence(data,setup,storage,0,invalid='copy' if name=='copied_ciphertext' else 'malformed' if defect else False)
    claim,_=assess_epoch(actors[subs[0].address],chain.w3,b.address,c.address,0,storage)
    expected_behavior='rejection with protected state unchanged'
    if name=='cross_publisher_access':
        from protocol.evidence import extract_aggregate
        _,_,_,_,records=read_epoch(chain.w3,b.address,c.address,0);aggregate=retrieve_blobs(storage,records)[0];blobs=extract_aggregate(aggregate,setup.publishers)
        p=setup.publishers[1];r=records[1];h=Header(c.address,1,1,p,5,10)
        try:decrypt_report(actors[pubs[0].address].master(setup,1),h,Evidence(blobs[1],r[2],r[1],r[3]))
        except ValueError:pass
        else:raise AssertionError('cross-publisher evidence decrypted')
    elif name=='stale_report':
        # A stale epoch/context signed tuple cannot overwrite the frozen epoch.
        old.send(c.functions.submitBatchData(1,0,bytes(c.functions.aggregateCID(0).call()),[(p,tuple(c.functions.evidenceRecord(0,p).call())) for p in setup.publishers]),chain.owner,label='stale_evidence_rejected',success=False)
    elif name=='non_authoritative':
        from protocol.evidence_workflow import open_cohort
        _,_,_,_,records=read_epoch(chain.w3,b.address,c.address,0)
        answer,_=open_cohort(setup,cfg[-1][0],records,[b'not the committed aggregate'],lambda group:None)
        assert not answer['ok'] and all(x['status']=='NON_AUTHORITATIVE' for x in answer['failures'])
    elif defect:
        if name=='invalid_missed':
            from protocol.claim import Claim
            claim=replace(claim,acceptance=((1,)*5,)*6,scores=((10000,)*5,)*6,flags=(0,)*6)
        old.send(c.functions.uploadResult(1,0,abi(OUTPUT_TYPES,claim.outputs())),subs[0],label='accepted_prescribed_evidence_claim')
        pool=WorkerPool();pool.add(w);service=RuntimeService(chain.w3,b.address,storage,pool);result=service.process_epoch(c.address,0)
        assert result.outcome==1 and result.acceptance==result.scores==()
        A,S,_=authoritative_outputs(c,old.read_setup(chain.w3,b.address,c.address)[1],0)
        assert A==S==((0,)*5,)*6
        assert c.functions.funds(subs[0].address).call()[5]==0
        expected_behavior='authenticated INVALID_INPUT enforced with full-epoch zero fallback and no subscriber-misconduct charge'
    elif family=='authentication':
        # Obtain a genuine claim-bound signed result through the existing worker,
        # then exercise only the requested guard; no forged upstream authorization.
        bad=replace(claim,scores=tuple(tuple(s-1 if s else s for s in row) for row in claim.scores))
        old.send(c.functions.uploadResult(1,0,abi(OUTPUT_TYPES,bad.outputs())),subs[0],label='accepted_claim_positive_control')
        from protocol.runtime import read_claim
        accepted,deadline=read_claim(c,old.read_setup(chain.w3,b.address,c.address)[1],setup,0)
        pool=WorkerPool();pool.add(w);pool.bind(chain.w3,b.address,c.address);w.accept_claim(c.address,0,accepted,deadline)
        from protocol.adjudication import VerificationResult
        records=read_epoch(chain.w3,b.address,c.address,0)[4];wire=w.verify_epoch(c.address,0,retrieve_blobs(storage,records));result=VerificationResult.decode(wire['body'],wire['signature'])
        protected=tuple(c.functions.epochClaim(0).call()),tuple(c.functions.funds(subs[0].address).call())
        body=result.body();sig=result.signature;caller=chain.owner
        if name=='wrong_signer':sig=Signer().sign_digest(keccak(body))
        elif name in ('wrong_task','wrong_epoch','wrong_attempt'):
            # Mutate canonical context coordinates, retain original signature.
            from crypto.codec import canonical_decode
            types=['address','uint64','uint64','uint32','uint32','bytes32']
            context=list(canonical_decode(types,result.context));position={'wrong_task':0,'wrong_attempt':1,'wrong_epoch':2}[name]
            context[position]=('0x'+'99'*20) if name=='wrong_task' else context[position]+1
            body=replace(result,context=abi(types,context)).body()
        elif name=='wrong_claim':body=replace(result,claim=keccak(b'another accepted claim')).body()
        elif name=='unauthorized_caller':caller=pubs[0]
        elif name in ('replayed_correction','duplicate_settlement'):
            old.send(c.functions.adjudicate(1,0,body,sig),chain.owner,label='genuine_atomic_correction')
            if name=='duplicate_settlement':
                old.send(c.functions.payment(),chain.owner,label='genuine_settlement');protected=snapshot(c,b,people)
                old.send(c.functions.payment(),chain.owner,label='duplicate_settlement_rejected',success=False);assert snapshot(c,b,people)==protected
                return {'expected_behavior':expected_behavior,'actual_behavior':'rejected','protected_state_unchanged':True,'valid_operations':2,'valid_attempts':2,'blocked_operations':1,'prohibited_attempts':1}
            protected=tuple(c.functions.epochClaim(0).call()),tuple(c.functions.funds(subs[0].address).call())
        old.send(c.functions.adjudicate(1,0,body,sig),caller,label=name+'_rejected',success=False)
        assert protected==(tuple(c.functions.epochClaim(0).call()),tuple(c.functions.funds(subs[0].address).call()))
    else:raise ValueError('Unapproved scenario')
    if not defect and family!='authentication':assert before==snapshot(c,b,people)
    return {'expected_behavior':expected_behavior,'actual_behavior':'authenticated_defect_enforced' if defect else 'rejected','protected_state_unchanged':not defect,'valid_operations':1,'valid_attempts':1,'blocked_operations':0 if defect else 1,'prohibited_attempts':0 if defect else 1,'authenticated_defects':int(defect),'correctly_enforced_defects':int(defect),'unsupported_attributions':0,'before':before,'after':snapshot(c,b,people)}

def test_prescribed_scenario(context):
    chain,rec,live,attempt=context;request=json.loads((attempt/'scenario_request.json').read_text());cfg=request['configuration'];name=cfg['scenario'];family=cfg['family']
    result=gdh(context,name) if family=='gdh' else runtime(context,name,family)
    result.update(status='PASS',scenario=name,family=family,observation_class=request['observation_class'],source_helpers='tests/contracts/test_study_economics.py; key_generation_reference.py; financial_reference.py',actual_execution=True)
    dump(attempt/'scenario_result.json',result)
