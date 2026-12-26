"""Phase4.4A focused production execution; LocalCAS/simulated enclave, no formal campaigns."""
from pathlib import Path
from dataclasses import replace
import json,sys,uuid
import pytest
from brownie import accounts,chain,web3
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from financial_reference import Terms,epoch as money_epoch,gdh,reputation
from crypto.codec import Signer,abi,canonical_decode
from crypto.task_gdh import TaskParticipant,FILE_ABI,encode_information
from crypto.reports import Evidence
from crypto.nonce import NonceStore
from protocol.foundations import sensing_requirements
from protocol.deployment import deploy_four_contracts,create_task,artifact,creation_bytes
from protocol.key_setup import admit_member,recorded_setup,read_setup,publish_controller_information,verify_member_from_chain,participant_key_challenge,resolve_from_registered_information,settle_task,activation_after_public_checks,process_setup_challenges
from protocol.storage import LocalCAS
from protocol.evidence_workflow import generate_report,publish_aggregate
from protocol.runtime import RuntimeService,WorkerPool,assess_epoch,authoritative_outputs
from protocol.adjudication import publisher_request_digest,verify_publisher_response,ExecutionFailure
from enclave.process import EmulatorProcess
from enclave.service import ServiceDomain
from eth_utils import keccak

import os
OUT=Path(os.environ.get('HDVS_CHECK_OUTPUT','archive/source_changes/phase4_4D_final/checks'))
OUT.mkdir(parents=True,exist_ok=True)
TERMS=Terms()

def record(label,r):
    p=OUT/'transaction_receipts.json';rows=json.loads(p.read_text()) if p.exists() else []
    tx=web3.eth.get_transaction(r.transactionHash)
    rows.append({'operation':label,'transaction':r.transactionHash.hex(),'status':r.status,'gas_used':r.gasUsed,'gas_allowance':tx['gas'],'block_gas_limit':web3.eth.get_block(r.blockNumber).gasLimit,'calldata_bytes':len(tx['input'])})
    p.write_text(json.dumps(rows,indent=2))
    if os.environ.get('HDVS_TRACE_DH')=='1' and r.status==1 and label in ('creator_subscription','atomic_publisher_reservation','authenticated_enclave_DH','atomic_Algorithm2_and_financial_enforcement'):
        out=OUT/'no_modexp_traces.json';done=json.loads(out.read_text()) if out.exists() else []
        if label not in [v['operation'] for v in done]:
            trace=web3.provider.make_request('debug_traceTransaction',['0x'+r.transactionHash.hex().removeprefix('0x'),{'disableMemory':True,'disableStorage':True}])['result']
            destinations=[int(step['stack'][-2],16)&((1<<160)-1) for step in trace['structLogs'] if step['op'] in ('CALL','STATICCALL','DELEGATECALL','CALLCODE')]
            assert 5 not in destinations
            done.append({'operation':label,'transaction':r.transactionHash.hex(),'steps':len(trace['structLogs']),'modexp_precompile_calls':0,'call_destinations':sorted(set(hex(v) for v in destinations))});out.write_text(json.dumps(done,indent=2))
    return r

def send(fn,who,value=0,label='development_operation',success=True):
    try:tx=fn.transact({'from':who.address if hasattr(who,'address') else who,'gas':12000000,'value':value})
    except ValueError as exc:
        if success:raise
        from protocol.integrated import transaction_hash_from_error
        tx=transaction_hash_from_error(exc)
        if tx is None:raise
    r=web3.eth.wait_for_transaction_receipt(tx)
    record(label,r);assert r.status==int(success),label
    return r

def advance(t):
    chain.sleep(max(0,int(t)-chain.time()));chain.mine()

@pytest.fixture
def live():
    b,records=deploy_four_contracts(web3,accounts[0].address)
    (OUT/'deployment_records.json').write_text(json.dumps(records,indent=2))
    send(b.functions.registerSP(),accounts[0],label='SP_registration')
    with EmulatorProcess(accounts[0].address,registry_domain=ServiceDomain(chain.id,b.address),rpc_url='http://127.0.0.1:18546',broker=b.address) as w:
        send(b.functions.requestRegistrationNonce(),accounts[0],label='enclave_nonce')
        reply=w.service_identity_registration(accounts[0].address,bytes(b.functions.registrationNonce(accounts[0].address).call()))
        send(b.functions.registerSimulatedIdentity(reply['public_key'],reply['signature']),accounts[0],label='simulated_enclave_registration')
        encryption=w.encryption_key_registration(accounts[0].address,b.functions.serviceIdentity(accounts[0].address).call()[2]);send(b.functions.registerEnclaveEncryptionKey(encryption['public_key'],encryption['signature']),accounts[0],label='one_time_encryption_key_registration')
        try:yield b,w
        finally:
            if 'phase4_4A_actor_wallets' in web3.middleware_onion:web3.middleware_onion.remove('phase4_4A_actor_wallets')

def form(live,ns=2,np=2,ne=1,reserves=0,m=5):
    b,w=live
    signers=[Signer() for _ in range(ns+np+reserves)]
    members=[accounts.add(bytes(signer._account.key)) for signer in signers]
    # Actor-owned wallet signing for actual transaction authentication; secrets stay in memory.
    wallets={signer.address:signer._account for signer in signers}
    def actor_wallets(make_request,w3):
        def dispatch(method,params):
            if method=='eth_sendTransaction' and params[0].get('from') in wallets:
                tx=dict(params[0]);who=tx.pop('from');tx.setdefault('nonce',w3.eth.get_transaction_count(who));tx.setdefault('chainId',w3.eth.chain_id);tx.setdefault('gasPrice',w3.eth.gas_price)
                for key in ('nonce','chainId','gasPrice','gas','value'):
                    if isinstance(tx.get(key),str):tx[key]=int(tx[key],16)
                raw=wallets[who].sign_transaction(tx).raw_transaction
                return make_request('eth_sendRawTransaction',['0x'+bytes(raw).hex()])
            return make_request(method,params)
        return dispatch
    web3.middleware_onion.add(actor_wallets,name='phase4_4A_actor_wallets')
    for a in members:accounts[0].transfer(a,10**18)
    subs=members[:ns];pubs=members[ns:]
    for a in subs:send(b.functions.register(2),a,label='subscriber_registration')
    for a in pubs:send(b.functions.register(1),a,label='publisher_registration')
    actors={a.address:TaskParticipant(a.address) for a in members}
    now=chain.time();end=now+10000;start=end+100
    epochs=tuple((e+1,start+e*1000,start+e*1000+100,start+e*1000+300,100,m,10,0,1,5000,6666) for e in range(ne))
    money=(10000,50000,2520,2520,2520,2520,10,2,1,200,1000,2000,30000)
    cfg=(keccak(text=uuid.uuid4().hex),accounts[0].address,np,0,now+2000,end,120,money,sensing_requirements(['synthetic'],[(1,6)],2,ne),epochs)
    c,r=create_task(web3,b,actors[subs[0].address],cfg);record('task_creation',r)
    record('creator_subscription',admit_member(actors[subs[0].address],web3,b.address,c.address,'subscriber'))
    assert tuple(c.functions.subscriberRoster().call())==(subs[0].address,)
    assert bytes(c.functions.attemptDHPublic(1,subs[0].address).call())==actors[subs[0].address].public(c.address,1)
    for a in subs[1:]:record('atomic_subscriber_admission',admit_member(actors[a.address],web3,b.address,c.address,'subscriber'))
    for a in pubs:record('atomic_publisher_reservation',admit_member(actors[a.address],web3,b.address,c.address,'publisher'))
    assert c.functions.requiredAdvance(True).call()==TERMS.advances(np,[(m,10)]*ne)[1]
    assert c.functions.requiredAdvance(False).call()==TERMS.security()
    return b,w,c,subs,pubs,cfg,actors

def establish(data,activate=True,corrupt_group=None):
    b,w,c,subs,pubs,cfg,actors=data
    if not c.functions.selected().call():advance(cfg[4]);send(c.functions.selectPublishers(),accounts[0],label='reputation_selection')
    reply=w.task_dh_public(c.address)
    send(c.functions.registerEnclaveDH(reply['public'],reply['signature']),accounts[0],label='authenticated_enclave_DH')
    setup=recorded_setup(web3,b.address,c.address)
    store=LocalCAS(OUT/'scratch'/uuid.uuid4().hex)
    ref,hashes=publish_controller_information(actors[setup.controller],web3,b.address,c.address,store)
    if corrupt_group is not None:
        records=list(canonical_decode([FILE_ABI],store.get(ref))[0][2]);v=list(records[corrupt_group]);v[3]=keccak(b'inconsistent GC commitment');records[corrupt_group]=tuple(v)
        ref=store.put(encode_information(setup,records));hashes=tuple(v[3] for v in records)
    send(c.functions.commitGroupInformation(ref,hashes),setup.controller,label='GDH_commit_and_freeze')
    for who in (*setup.subscribers,*setup.publishers):
        if corrupt_group is not None and who==setup.controller:continue
        checked=verify_member_from_chain(actors[who],web3,b.address,c.address,store)
        assert checked['ok']==(corrupt_group is None or who not in setup.groups[corrupt_group])
    blob=store.get(ref);assert w.task_gdh_accept(c.address,setup.attempt,blob)['ok']==(corrupt_group in (None,0))
    if corrupt_group is None:
        status=w.task_gdh_status(c.address,setup.attempt)
        assert 0 not in status['checked_groups'] and len(status['checked_groups'])==len(setup.publishers)
    if activate:
        advance(c.functions.setupChallengeEnd().call());send(activation_after_public_checks(web3,b.address,c.address,store),accounts[0],label='financially_enabled_activation');assert c.functions.keyActive().call()
    return setup,store,hashes,blob

def readings(N,m):
    # Prescribed deterministic F0 for six publishers; small coherent fixture otherwise.
    if N!=6:return tuple(tuple(tuple(100*x+10*y+i%2 for y in range(10)) for x in range(m)) for i in range(N))
    offsets=[[[0]*10,[1]*10,[0]*5+[3]*5,[1]*5+[4]*5,[0]*7+[5]*3,[10]*10],[[0]*10,[1]*10,[0]*10,[1]*10,[10]*10,[10]*10],[[10*i]*10 for i in range(6)],[[i%2]*10 for i in range(6)],[[0]*10]*3+[[10]*10]*3]
    return tuple(tuple(tuple(100*x+10*y+offsets[x][i][y] for y in range(10)) for x in range(m)) for i in range(N))

def evidence(data,setup,store,e,invalid=False):
    b,w,c,subs,pubs,cfg,actors=data;epoch=cfg[-1][e]
    originals=readings(len(setup.publishers),epoch[5]);path=OUT/'scratch'/uuid.uuid4().hex;path.mkdir(parents=True)
    nonces=NonceStore.create(path/'nonces.sqlite');handles={};rows=[]
    for i,who in enumerate(setup.publishers):
        a=next(a for a in pubs if a.address==who)
        h,v=generate_report(actors[who],setup,epoch,originals[i],Signer(a.private_key),nonces,handles)
        if invalid and invalid!='copy' and i==0:
            blob=b'authenticated malformed encrypted evidence';v=Evidence(blob,keccak(blob),v.hD,b'');v=replace(v,signature=Signer(a.private_key).sign_digest(v.digest(h)))
        rows.append((h,v))
    if invalid=='copy':
        h,v=rows[0];blob=rows[1][1].blob
        v=Evidence(blob,keccak(blob),v.hD,b'')
        signer=Signer(next(a for a in pubs if a.address==h.publisher).private_key)
        rows[0]=(h,replace(v,signature=signer.sign_digest(v.digest(h))))
    advance(epoch[1]);reference,submissions=publish_aggregate(setup,epoch,rows,store)
    send(c.functions.submitBatchData(setup.attempt,e,reference[4:],submissions),accounts[0],label='complete_aggregate_evidence')
    advance(epoch[2]);assert c.functions.evidenceState(e).call()==1
    return originals

def pay_and_check(data,expected):
    b,w,c,subs,pubs,cfg,actors=data
    send(c.functions.payment(),accounts[0],label='task_payment_accounting')
    addresses=[a.address for a in [*subs,*pubs,accounts[0]]]
    actual={a:c.functions.funds(a).call()[4] for a in addresses}
    assert actual==expected
    assert sum(actual.values())==web3.eth.get_balance(c.address)
    send(c.functions.payment(),accounts[0],label='duplicate_settlement_rejected',success=False)
    for who in addresses:
        amount=actual[who]
        if not amount:continue
        before=web3.eth.get_balance(who);r=send(c.functions.withdraw(),who,label='actual_credited_withdrawal')
        assert web3.eth.get_balance(who)-before+r.gasUsed*web3.eth.get_transaction(r.transactionHash).gasPrice==amount
        assert c.functions.funds(who).call()[4]==0
    assert web3.eth.get_balance(c.address)==0
    send(c.functions.withdraw(),subs[0],label='duplicate_withdrawal_rejected',success=False)

@pytest.mark.parametrize('wrong',[False,True])
def test_production_E2_terms_funded_application_and_exact_financial_reference(live,monkeypatch,wrong):
    data=form(live,ns=3,np=6,ne=3);b,w,c,subs,pubs,cfg,actors=data;setup,store,_,_=establish(data)
    pool=WorkerPool();pool.add(w);events=[];service=RuntimeService(web3,b.address,store,pool,events)
    import protocol.runtime as runtime
    original_validate=runtime.validate;calls=[]
    def counted(reports,*args):calls.append(tuple(reports.values()));return original_validate(reports,*args)
    monkeypatch.setattr(runtime,'validate',counted)
    spent=[0]*3;charges=[0]*3;rewards=[0]*6
    for e in range(3):
        originals=evidence(data,setup,store,e)
        assigned=actors[subs[e].address];used=[]
        def consume(got,quality):assert got==originals;assert len(quality.scores)==6;used.append(got)
        claim,recovered=assess_epoch(assigned,web3,b.address,c.address,e,store,consume,events)
        assert recovered==originals and used==[originals]
        assert calls[-1]!=originals  # The numerical input is the actual transformed cohort.
        expected=money_epoch(claim.acceptance,claim.scores,10,3,TERMS,guilty=1 if wrong and e==1 else None)
        posted=claim
        if wrong and e==1:
            scores=[list(row) for row in claim.scores];scores[0][3]=9999;posted=replace(claim,scores=scores)
        send(c.functions.uploadResult(1,e,abi(runtime.OUTPUT_TYPES,posted.outputs())),subs[(e+1)%3],label='wrong_validator_rejected',success=False)
        r=send(c.functions.uploadResult(1,e,abi(runtime.OUTPUT_TYPES,posted.outputs())),subs[e],label='direct_assigned_initial_claim')
        # Every subscriber independently computes Algorithm1 and consumes its own assessed originals.
        for j in range(3):
            if j==e:continue
            use=[];out,got=assess_epoch(actors[subs[j].address],web3,b.address,c.address,e,store,lambda originals,q:use.append(originals),events)
            assert out.outputs()==claim.outputs() and got==originals and use==[originals]
        assert len(calls)==3*(e+1)
        assert not any(x['event']=='independent_verification_completed' and x['epoch_index']==e for x in events)
        verified=service.process_epoch(c.address,e)
        assert verified.acceptance==claim.acceptance and verified.scores==claim.scores
        if wrong and e==1:assert c.functions.epochClaim(e).call()[3]==3
        else:
            assert c.functions.epochClaim(e).call()[3]==1
            send(c.functions.adjudicate(1,e,verified.body(),verified.signature),accounts[0],label='matching_adjudication_rejected',success=False)
            advance(c.functions.epochClaim(e).call()[2]);record('ordinary_matching_finalization',service.finalize_epoch(c.address,e))
        assert authoritative_outputs(c,read_setup(web3,b.address,c.address)[1],e)==claim.outputs()
        for j in range(3):spent[j]+=expected[1][j];charges[j]+=expected[3][j]
        for j in range(6):rewards[j]+=expected[2][j]
    assert w.call('status')['validation_runs']==3
    pub,sub,budget,reserve=TERMS.advances(6,[(5,10)]*3)
    expected={a.address:sub-spent[j]-charges[j]-TERMS.fee for j,a in enumerate(subs)}
    expected.update({a.address:pub+rewards[j] for j,a in enumerate(pubs)})
    expected[accounts[0].address]=3*TERMS.fee+sum(charges)
    pay_and_check(data,expected)
    for j,a in enumerate(subs):assert b.functions.reputationOf(a.address).call()==reputation(5000,TERMS,wrong=int(wrong and j==1),successful=True)
    for a in pubs:assert b.functions.reputationOf(a.address).call()==5200
    p=OUT/('corrected_financial_state.json' if wrong else 'honest_financial_state.json');p.write_text(json.dumps({'scope':'one focused E2-term/F0 development task, not formal E2 campaign','sensing_contributions':spent,'verification_charges':charges,'publisher_rewards':rewards,'paid':expected,'conservation_error':0,'oracle_max_error':0,'actual_subscriber_Algorithm1_runs':len(calls),'actual_enclave_Algorithm1_runs':w.call('status')['validation_runs'],'events':events},indent=2))

@pytest.mark.parametrize('kind',['false_publisher','false_subscriber','successful_participant','successful_SP'])
def test_production_GDH_accountability_replacement_and_prefunded_restart(live,kind):
    data=form(live,ns=2,np=2,reserves=2);b,w,c,subs,pubs,cfg,actors=data
    challenger=pubs[0] if kind=='false_publisher' else (accounts[0] if kind=='successful_SP' else subs[1])
    group=1 if kind=='successful_SP' else 0
    successful=kind.startswith('successful')
    setup,store,hashes,blob=establish(data,activate=False,corrupt_group=group if successful else None)
    attempt=c.functions.setupAttempt().call()
    from key_generation_reference import outcome as reference_outcome,from_pair
    from crypto.parameters import P,G,WIDTH
    record_=canonical_decode([FILE_ABI],blob)[0][2][group]
    peer=setup.enclave if kind=='successful_SP' else challenger.address
    intermediate=record_[2][setup.groups[group].index(peer)-1]
    if kind=='successful_SP':
        gc_secret=actors[setup.controller]._attempts[(c.address,attempt)].exponent
        expected_outcome=from_pair(P,WIDTH,pow(int.from_bytes(setup.public(peer),'big'),gc_secret,P),intermediate,record_[3],True)
        del gc_secret
    else:
        secret=actors[challenger.address]._attempts[(c.address,attempt)].exponent
        expected_outcome=reference_outcome(P,G,WIDTH,secret,setup.public(peer),setup.public(setup.controller),intermediate,record_[3]);del secret
    guilty=subs[0] if successful else challenger
    before={a.address:tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]}
    call=c.functions.keyGenerationChallenge(attempt,group,b'') if kind=='successful_SP' else participant_key_challenge(actors[challenger.address],web3,b.address,c.address,attempt,group)
    receipt=send(call,challenger,label='combined_KG_challenge')
    send(c.functions.activateSetup(),accounts[0],label='rejected_setup_activation_blocked',success=False)
    if kind=='successful_SP':
        wire=w.verify_key_dispute(c.address,attempt,group,blob)
        send(c.functions.keyResolver(3,wire['signature']),accounts[0],label='removed_outcome3_rejected',success=False)
    events=[]
    for result in process_setup_challenges(web3,b.address,c.address,receipt,store,w,events):record('atomic_Algorithm2_and_financial_enforcement',result)
    eventfile=OUT/'setup_event_processing.json';saved=json.loads(eventfile.read_text()) if eventfile.exists() else [];saved.extend(events);eventfile.write_text(json.dumps(saved,indent=2))
    assert c.functions.keyChallenge(attempt).call()[7]==expected_outcome
    refs=OUT/'algorithm2_reference_cases.json';cases=json.loads(refs.read_text()) if refs.exists() else [];cases.append({'case':kind,'expected_outcome':expected_outcome,'actual_outcome':c.functions.keyChallenge(attempt).call()[7],'exact_match':True});refs.write_text(json.dumps(cases,indent=2))
    assert c.functions.excluded(guilty.address).call()
    assert c.functions.funds(guilty.address).call()[1]==0
    assert b.functions.reputationOf(guilty.address).call()==3000
    recipients=set((*setup.subscribers,*setup.publishers))-{guilty.address}
    expected=gdh(before[guilty.address][1],TERMS,len(recipients),successful,kind=='successful_SP')
    for a in [*subs,*pubs]:assert c.functions.funds(a.address).call()[4]==(expected['per_recipient'] if a.address in recipients else 0)+(expected['challenge'] if successful and a.address==challenger.address else 0)
    assert c.functions.funds(accounts[0].address).call()[4]==TERMS.fkv+(expected['challenge'] if kind=='successful_SP' else 0)
    assert c.functions.setupAttempt().call()==2
    for who in (*c.functions.subscriberRoster().call(),*c.functions.publisherRoster().call()):
        send(c.functions.subscribeWithDH(2,bytes(c.functions.attemptDHPublic(1,who).call())) if who in c.functions.subscriberRoster().call() else c.functions.reservePublisherWithDH(2,bytes(c.functions.attemptDHPublic(1,who).call())),who,label='old_DH_reuse_rejected',success=False)
        role='subscriber' if who in c.functions.subscriberRoster().call() else 'publisher'
        # Superseded local private state is invalidated and newly sampled without another deposit.
        record('fresh_DH_no_duplicate_deposit',admit_member(actors[who],web3,b.address,c.address,role))
        assert c.functions.funds(who).call()[0:4]==list(before[who][0:4]) or tuple(c.functions.funds(who).call()[0:4])==before[who][0:4]
    newsetup,newstore,_,_=establish(data)
    assert newsetup.attempt==2
    if kind=='false_publisher':assert pubs[2].address in newsetup.publishers and c.functions.funds(pubs[2].address).call()[4]==0
    else:assert c.functions.currentGC().call()==(subs[1].address if successful else subs[0].address)
    # Complete the epoch as NO_CLAIM, then test actual settlement/refunds and no repeated GDH reputation.
    evidence(data,newsetup,newstore,0)
    advance(cfg[-1][0][3]);send(c.functions.finalizeEpoch(0),accounts[0],label='post_restart_no_claim')
    send(c.functions.payment(),accounts[0],label='post_restart_task_settlement')
    assert b.functions.reputationOf(guilty.address).call()==3000
    credits={a.address:c.functions.funds(a.address).call()[4] for a in [*subs,*pubs,accounts[0]]}
    assert sum(credits.values())==web3.eth.get_balance(c.address)
    for a,amount in credits.items():
        if amount:send(c.functions.withdraw(),a,label='post_restart_withdrawal')
    assert web3.eth.get_balance(c.address)==0


@pytest.mark.parametrize('defect',['malformed','copy'])
def test_exceptional_epochs_common_zero_rewards_and_successful_service_fee(live,defect):
    data=form(live,ns=2,np=2,ne=3);b,w,c,subs,pubs,cfg,actors=data;setup,store,_,_=establish(data)
    pool=WorkerPool();pool.add(w);service=RuntimeService(web3,b.address,store,pool)
    evidence(data,setup,store,0,invalid=defect)
    claim,originals=assess_epoch(actors[subs[0].address],web3,b.address,c.address,0,store)
    assert originals is None and claim.flags==(1,0)
    send(c.functions.uploadResult(1,0,abi(['uint8[][]','uint16[][]','uint8[]'],claim.outputs())),subs[0],label='authenticated_defect_initial_claim')
    result=service.process_epoch(c.address,0)
    assert result.outcome==1 and c.functions.epochClaim(0).call()[3]==4
    A,S,f=authoritative_outputs(c,read_setup(web3,b.address,c.address)[1],0)
    assert A==S==((0,)*5,)*2 and f==(1,0)
    assert len(c.functions.epochClaim(0).call()[5])<len(c.functions.epochClaim(0).call()[0])
    evidence(data,setup,store,1);advance(cfg[-1][1][3]);send(c.functions.finalizeEpoch(1),accounts[0],label='NO_CLAIM_zero_reward')
    evidence(data,setup,store,2);advance(cfg[-1][2][3]);send(c.functions.finalizeEpoch(2),accounts[0],label='second_complete_NO_CLAIM_zero_reward')
    assert c.functions.terminalEpochs().call()==3
    pub,sub,_,_=TERMS.advances(2,[(5,10)]*3)
    expected={a.address:sub-TERMS.fee for a in subs};expected.update({a.address:pub for a in pubs});expected[accounts[0].address]=2*TERMS.fee
    pay_and_check(data,expected)
    assert c.functions.settlementState().call()==1
    assert all(c.functions.funds(a.address).call()[5]==0 for a in subs)
    # The replacement complete NO_CLAIM epoch assigns S0 a missed claim obligation;
    # no misconduct penalty, and the unchanged policy withholds its completion increment.
    assert b.functions.reputationOf(subs[0].address).call()==reputation(5000,TERMS,successful=False)
    assert b.functions.reputationOf(subs[1].address).call()==5000  # Missed obligation, no invented misconduct penalty.
    assert b.functions.reputationOf(pubs[0].address).call()==5000
    assert b.functions.reputationOf(pubs[1].address).call()==5200


def test_repeated_incorrect_claims_and_task_pinned_worker_after_identity_rotation(live):
    data=form(live,ns=3,np=2,ne=4,m=1);b,w,c,subs,pubs,cfg,actors=data;setup,store,_,_=establish(data)
    pinned=tuple(c.functions.enclaveIdentity().call());pool=WorkerPool();pool.add(w);service=RuntimeService(web3,b.address,store,pool)
    with EmulatorProcess(accounts[0].address,registry_domain=ServiceDomain(chain.id,b.address)) as replacement:
        send(b.functions.requestRegistrationNonce(),accounts[0],label='replacement_service_nonce')
        reply=replacement.service_identity_registration(accounts[0].address,bytes(b.functions.registrationNonce(accounts[0].address).call()))
        send(b.functions.registerSimulatedIdentity(reply['public_key'],reply['signature']),accounts[0],label='service_identity_replacement')
        assert tuple(c.functions.enclaveIdentity().call())==pinned
        assert b.functions.serviceIdentity(accounts[0].address).call()[1]!=pinned[1]
        spent=[0]*3;charges=[0]*3;rewards=[0]*2
        for e in range(4):
            evidence(data,setup,store,e)
            claim,_=assess_epoch(actors[subs[e%3].address],web3,b.address,c.address,e,store)
            bad=e in (0,3)
            if bad:posted=replace(claim,scores=((9999,),claim.scores[1]))
            else:posted=claim
            from protocol.runtime import submit_claim
            record('subscriber_application_direct_claim',submit_claim(web3,b.address,c.address,e,posted,subs[e%3].address))
            if e==0:
                from protocol.runtime import read_claim
                from protocol.adjudication import VerificationResult
                from protocol.evidence_workflow import retrieve_blobs,read_epoch
                accepted,deadline=read_claim(c,read_setup(web3,b.address,c.address)[1],setup,e)
                pool.bind(web3,b.address,c.address);w.accept_claim(c.address,e,accepted,deadline)
                records=read_epoch(web3,b.address,c.address,e)[4]
                wire=w.verify_epoch(c.address,e,retrieve_blobs(store,records));valid=VerificationResult.decode(wire['body'],wire['signature'])
                before=tuple(c.functions.epochClaim(e).call());ledger=tuple(c.functions.funds(subs[0].address).call())
                send(c.functions.adjudicate(1,e,valid.body(),valid.signature),pubs[0],label='publisher_runtime_adjudication_rejected',success=False)
                altered=replace(valid,scores=((9998,),valid.scores[1]))
                for body,signature in [(altered.body(),valid.signature),(valid.body()+b'noncanonical',valid.signature),(replace(valid,version=valid.version+1).body(),valid.signature),(valid.body(),Signer().sign_digest(keccak(valid.body())))]:
                    send(c.functions.adjudicate(1,e,body,signature),accounts[0],label='substituted_result_context_signature_rejected',success=False)
                assert tuple(c.functions.epochClaim(e).call())==before and tuple(c.functions.funds(subs[0].address).call())==ledger
            result=service.process_epoch(c.address,e)
            if e==0:
                send(c.functions.adjudicate(1,e,result.body(),result.signature),accounts[0],label='duplicate_atomic_adjudication_rejected',success=False)
                publisher=pubs[0].address;request=Signer(pubs[0].private_key).sign_digest(publisher_request_digest(claim.context,posted.digest,publisher))
                response=service.publisher_assurance(c.address,e,publisher,request)
                verified=verify_publisher_response(response['body'],response['signature'],claim.context,pinned[2],posted.digest,publisher,pinned[1],1)
                assert verified[1:]==(result.acceptance[0],result.scores[0])
            if not bad:advance(c.functions.epochClaim(e).call()[2]);service.finalize_epoch(c.address,e)
            amounts=money_epoch(claim.acceptance,claim.scores,10,3,TERMS,guilty=0 if bad else None)
            for j in range(3):spent[j]+=amounts[1][j];charges[j]+=amounts[3][j]
            for j in range(2):rewards[j]+=amounts[2][j]
        assert c.functions.funds(subs[0].address).call()[5]==2
        pub,sub,_,_=TERMS.advances(2,[(1,10)]*4)
        expected={a.address:sub-spent[j]-charges[j]-TERMS.fee for j,a in enumerate(subs)}
        expected.update({a.address:pub+rewards[j] for j,a in enumerate(pubs)});expected[accounts[0].address]=3*TERMS.fee+sum(charges)
        pay_and_check(data,expected)
        assert b.functions.reputationOf(subs[0].address).call()==3000
        assert w.call('status')['validation_runs']==4 and replacement.call('status')['validation_runs']==0
        with pytest.raises(ValueError):pool.release(c.address,cfg[-1][-1][3])
        pool.release(c.address,cfg[-1][-1][3]+cfg[-1][-1][4])


def test_admission_guards_setup_termination_and_actual_refunds(live):
    data=form(live,ns=2,np=2,reserves=0);b,w,c,subs,pubs,cfg,actors=data
    balance=web3.eth.get_balance(c.address);roster=c.functions.subscriberRoster().call()
    send(c.functions.subscribeWithDH(1,actors[subs[0].address].public(c.address,1)),subs[0],value=c.functions.requiredAdvance(True).call(),label='duplicate_subscriber_deposit_rejected',success=False)
    send(c.functions.reservePublisherWithDH(1,actors[pubs[0].address].public(c.address,1)),pubs[0],value=c.functions.requiredAdvance(False).call()-1,label='duplicate_or_underfunded_reservation_rejected',success=False)
    assert web3.eth.get_balance(c.address)==balance and c.functions.subscriberRoster().call()==roster
    send(b.functions.updateReputation(subs[0].address,2000,0),accounts[0],label='unauthorized_reputation_update_rejected',success=False)
    for value in [bytes(383),bytes(384),__import__('crypto.parameters',fromlist=['fixed']).fixed(1)]:
        with pytest.raises(ValueError):
            from crypto.parameters import element
            element(value,public=True)
    setup,store,_,_=establish(data,activate=False)
    # Reserve the second task before the first task establishes misconduct.
    # Its later selection must use the updated registry reputation, not a reservation cache.
    now=chain.time();end=now+2000;start=end+100
    newcfg=(keccak(text=uuid.uuid4().hex),accounts[0].address,2,0,now+500,end,120,cfg[7],cfg[8],((1,start,start+100,start+300,100,5,10,0,1,5000,6666),))
    second,r=create_task(web3,b,actors[subs[0].address],newcfg);record('ranking_task_creation',r)
    record('ranking_task_creator_subscription',admit_member(actors[subs[0].address],web3,b.address,second.address,'subscriber'))
    fresh=accounts[1];send(b.functions.register(1),fresh,label='ranking_fresh_publisher_registration');fresh_actor=TaskParticipant(fresh.address)
    for a,actor in [(pubs[0],actors[pubs[0].address]),(pubs[1],actors[pubs[1].address]),(fresh,fresh_actor)]:
        record('ranking_funded_reservation',admit_member(actor,web3,b.address,second.address,'publisher'))
    assert b.functions.reputationOf(pubs[0].address).call()==5000
    send(participant_key_challenge(actors[pubs[0].address],web3,b.address,c.address,1,0),pubs[0],label='terminating_false_GDH_challenge')
    send(resolve_from_registered_information(web3,b.address,c.address,1,0,store,w),accounts[0],label='GDH_exclusion_no_replacement_termination')
    assert c.functions.terminationReason().call()==1 and not c.functions.keyActive().call()
    pub,sub,_,_=TERMS.advances(2,[(5,10)])
    split=gdh(pub,TERMS,3)
    expected={a.address:sub+split['per_recipient'] for a in subs}
    expected[pubs[0].address]=0;expected[pubs[1].address]=pub+split['per_recipient'];expected[accounts[0].address]=split['verification']
    pay_and_check(data,expected)
    assert c.functions.settlementState().call()==2
    assert b.functions.reputationOf(pubs[0].address).call()==3000
    assert all(b.functions.reputationOf(a.address).call()==5000 for a in [*subs,pubs[1]])

    advance(newcfg[4]);send(second.functions.selectPublishers(),accounts[0],label='nonuniform_reputation_selection')
    assert tuple(second.functions.publisherRoster().call())==(pubs[1].address,fresh.address)
    assert b.functions.reputationOf(pubs[0].address).call()==3000
    advance(newcfg[5]);send(second.functions.terminateSetup(),accounts[0],label='ranked_task_setup_timeout')
    recipients=[subs[0].address,pubs[0].address,pubs[1].address,fresh.address]
    for r in settle_task(web3,b.address,second.address,accounts[0].address,recipients):record('ranking_task_refund',r)
    assert web3.eth.get_balance(second.address)==0
