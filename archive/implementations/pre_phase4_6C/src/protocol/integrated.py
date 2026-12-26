"""Straightforward local task orchestration through existing production interfaces."""
from pathlib import Path
from time import perf_counter
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import json,uuid
from eth_utils import keccak
from crypto.codec import Signer
from crypto.task_gdh import TaskParticipant
from crypto.nonce import NonceStore
from enclave.process import EmulatorProcess
from enclave.service import ServiceDomain
from protocol.deployment import deploy_four_contracts,create_task,actor_wallets,transaction_gas,EXECUTION_PROFILE
from protocol.foundations import sensing_requirements
from protocol.key_setup import admit_member,recorded_setup,publish_controller_information,verify_member_from_chain,participant_key_challenge,process_setup_challenges,read_setup,activation_after_public_checks
from protocol.evidence_workflow import generate_report,submit_batches
from protocol.runtime import RuntimeService,WorkerPool,assess_epoch,recover_subscriber_epoch,submit_claim,mark


def transaction_hash_from_error(exc):
    """Ganache/Web3 can return either flat data.hash or a hash-keyed error map."""
    detail=exc.args[0] if exc.args else None
    data=detail.get('data',{}) if isinstance(detail,dict) else {}
    if isinstance(data,str):candidates=[data]
    elif isinstance(data,dict):candidates=[data.get('hash'),data.get('transactionHash'),*data.keys()]
    else:candidates=[]
    return next((h for h in candidates if isinstance(h,str) and h.startswith('0x') and len(h)==66),None)


def run_task(web3,storage,output,nrp=6,ns=3,ne=3,m=5,n=10,reservations=None,scenario='mismatch',setup_fault='participant'):
    """One development lifecycle, never a formal campaign or a simulated IPFS result."""
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    reservations=reservations if reservations is not None else nrp
    if nrp<2 or ns<1 or ne<1 or reservations<nrp:raise ValueError('task membership')
    if scenario not in ('matching','mismatch','setup-restart') or setup_fault not in ('participant','enclave'):raise ValueError('scenario')
    owner=web3.eth.accounts[0];events=[];receipts=[];operation='deploy';result={'status':'RUNNING','scope':'one local development execution, simulated enclave; not formal RQ data','workload':{'NRP':nrp,'NR':reservations,'NS':ns,'NE':ne,'m':m,'n':n},'scenario':scenario,'gas_limit':transaction_gas(web3),'execution_profile':EXECUTION_PROFILE,'block_gas_limit':web3.eth.get_block('latest').gasLimit,'events':events,'transactions':receipts,'storage':type(storage).__name__,'logical_deadline_advances':[],'epoch_outputs':[],'setup_event_processing':[],'setup_checks':[],'setup_fault':setup_fault if scenario=='setup-restart' else None,'initial_subscribers':[]}
    def record(label,r):
        tx=web3.eth.get_transaction(r.transactionHash)
        receipts.append({'operation':label,'transaction':r.transactionHash.hex(),'status':r.status,'gas_used':r.gasUsed,'calldata_bytes':len(tx['input']),'gas_allowance':tx['gas'],'block_gas_limit':web3.eth.get_block(r.blockNumber).gasLimit})
        if r.status!=1:raise RuntimeError('transaction failed: '+label)
        return r
    def send(fn,who=owner,value=0,label=None):
        nonlocal operation
        operation=label or fn.fn_name
        try:tx=fn.transact({'from':who,'value':value,'gas':transaction_gas(web3)})
        except ValueError as exc:
            tx=transaction_hash_from_error(exc)
            if tx:record(operation,web3.eth.wait_for_transaction_receipt(tx))
            raise
        return record(operation,web3.eth.wait_for_transaction_receipt(tx))
    def advance(timestamp):
        seconds=max(0,int(timestamp)-web3.eth.get_block('latest').timestamp)
        if seconds:
            reply=web3.provider.make_request('evm_increaseTime',[seconds])
            if 'error' in reply:raise RuntimeError('explicit local logical-clock support required')
            web3.provider.make_request('evm_mine',[])
        result['logical_deadline_advances'].append(seconds)
    try:
        broker,deployments=deploy_four_contracts(web3,owner);result['deployments']=deployments;result['broker']=broker.address
        send(broker.functions.registerSP())
        with EmulatorProcess(owner,registry_domain=ServiceDomain(web3.eth.chain_id,broker.address),rpc_url=web3.provider.endpoint_uri,broker=broker.address) as worker:
            send(broker.functions.requestRegistrationNonce());reply=worker.service_identity_registration(owner,bytes(broker.functions.registrationNonce(owner).call()))
            send(broker.functions.registerSimulatedIdentity(reply['public_key'],reply['signature']))
            encryption=worker.encryption_key_registration(owner,broker.functions.serviceIdentity(owner).call()[2]);send(broker.functions.registerEnclaveEncryptionKey(encryption['public_key'],encryption['signature']))
            signers=[Signer() for _ in range(ns+reservations)];actors={s.address:TaskParticipant(s.address) for s in signers};subscribers=signers[:ns];publishers=signers[ns:];result['initial_subscribers']=[s.address for s in subscribers]
            with actor_wallets(web3,signers):
                for s in signers:
                    web3.eth.wait_for_transaction_receipt(web3.eth.send_transaction({'from':owner,'to':s.address,'value':10**17,'gas':21000}))
                    send(broker.functions.register(2 if s in subscribers else 1),s.address)
                now=web3.eth.get_block('latest').timestamp;end=now+100000;start=end+100
                epochs=tuple((e+1,start+e*5000,start+e*5000+1000,start+e*5000+2000,1000,m,n,0,1,5000,6666) for e in range(ne))
                nh=max(10,nrp+ns-1);money=(10000,50000,2520,2520,2520,2520,nh,2,1,200,1000,2000,30000)
                cfg=(keccak(text=uuid.uuid4().hex),owner,nrp,0,now+10000,end,3600,money,sensing_requirements(['synthetic'],[(1,n//2+1)],2,ne),epochs)
                result['financial_terms']={'NH':nh,'CPS':10000,'FV':50000,'SF':30000,'CKG_FKV_FC_IC':2520,'alpha':2}
                operation='task_creation';c,r=create_task(web3,broker,actors[subscribers[0].address],cfg);record(operation,r);result['task']=c.address
                result['task_runtime_bytes']=len(web3.eth.get_code(c.address))
                for s in subscribers:operation='funded_subscription';record(operation,admit_member(actors[s.address],web3,broker.address,c.address,'subscriber'))
                for s in publishers:operation='funded_reservation';record(operation,admit_member(actors[s.address],web3,broker.address,c.address,'publisher'))
                advance(cfg[4]);send(c.functions.selectPublishers())
                def establish():
                    nonlocal operation
                    while True:
                        operation='authenticated_GDH';reply=worker.task_dh_public(c.address);send(c.functions.registerEnclaveDH(reply['public'],reply['signature']))
                        setup=recorded_setup(web3,broker.address,c.address);reference,hashes=publish_controller_information(actors[setup.controller],web3,broker.address,c.address,storage)
                        injected=scenario=='setup-restart' and setup.attempt==1
                        if injected:
                            # Explicit malicious-GC development fixture: commit an incorrect group hash.
                            from crypto.task_gdh import FILE_ABI,encode_information
                            from crypto.codec import canonical_decode
                            entries=list(canonical_decode([FILE_ABI],storage.get(reference))[0][2]);group=0 if setup_fault=='participant' else 1
                            row=list(entries[group]);row[3]=keccak(text='controlled GC master-hash inconsistency');entries[group]=tuple(row)
                            reference=storage.put(encode_information(setup,entries));hashes=tuple(v[3] for v in entries)
                        send(c.functions.commitGroupInformation(reference,hashes),setup.controller)
                        checked=worker.task_gdh_accept(c.address,setup.attempt,storage.get(reference));source='enclave';challenger=owner
                        failures=checked.get('failures',[])
                        if not checked['ok'] and (not failures or any(v['reason']!='MASTER_HASH_MISMATCH' for v in failures)):
                            raise RuntimeError('unavailable or invalid public setup evidence')
                        if checked['ok']:
                            failures=[]
                            for who in (*setup.subscribers,*setup.publishers):
                                if injected and who==setup.controller:continue  # Deliberately faulty GC fixture.
                                member=verify_member_from_chain(actors[who],web3,broker.address,c.address,storage)
                                if not member['ok']:
                                    failures=member.get('failures',[]);source='participant';challenger=who
                                    if not failures or any(v['reason']!='MASTER_HASH_MISMATCH' for v in failures):raise RuntimeError('member evidence unavailable or invalid')
                                    break
                        result['setup_checks'].append({'attempt':setup.attempt,'status':'MASTER_HASH_MISMATCH' if failures else 'MATCH','source':source if failures else 'routine','failures':failures})
                        if not failures:return setup
                        group=failures[0]['group']
                        call=c.functions.keyGenerationChallenge(setup.attempt,group,b'') if source=='enclave' else participant_key_challenge(actors[challenger],web3,broker.address,c.address,setup.attempt,group)
                        receipt=send(call,challenger,label=source+'_detected_MASTER_HASH_MISMATCH')
                        for actor in actors.values():actor.reject(c.address,setup.attempt)
                        for resolved in process_setup_challenges(web3,broker.address,c.address,receipt,storage,worker,result['setup_event_processing']):record('event_driven_KG_resolution',resolved)
                        if c.functions.terminationReason().call():raise RuntimeError('setup terminated after established misconduct')
                        current=(*c.functions.subscriberRoster().call(),*c.functions.publisherRoster().call())
                        for who in current:record('fresh_DH_zero_additional_deposit',admit_member(actors[who],web3,broker.address,c.address,'subscriber' if who in c.functions.subscriberRoster().call() else 'publisher'))
                setup=establish()
                result['subscribers']=list(setup.subscribers);result['selected_publishers']=list(setup.publishers);result['reserved_publishers']=[s.address for s in publishers];result['service_provider']=owner;result['epochs']=epochs
                result['active_subscriber_count']=len(setup.subscribers)
                advance(c.functions.setupChallengeEnd().call());send(activation_after_public_checks(web3,broker.address,c.address,storage))
                pool=WorkerPool();pool.add(worker);service=RuntimeService(web3,broker.address,storage,pool,events)
                nonce_store=NonceStore.create(output/'private_nonce_journal.sqlite');handles={};consumed=0;verification_count=0;adjudications=0
                for e,epoch in enumerate(epochs):
                    originals=synthetic_cohort(nrp,m,n)
                    mark(events,'report_ready',c.address,e);advance(epoch[1]);batch=[]
                    for i,who in enumerate(setup.publishers):
                        signer=next(s for s in publishers if s.address==who)
                        h,v=generate_report(actors[who],setup,epoch,originals[i],signer,storage,nonce_store,handles);batch.append(v.submission(h))
                    operation='evidence_commit';rs=submit_batches(web3,c,owner,setup.attempt,e,batch,transaction_gas(web3))
                    for r in rs:record(operation,r)
                    advance(epoch[2]);validator=setup.subscribers[e%len(setup.subscribers)]
                    # Recovery and assigned assessment start independently; neither waits for other consumers.
                    with ThreadPoolExecutor(max_workers=len(setup.subscribers)) as executor:
                        recoveries={who:executor.submit(recover_subscriber_epoch,actors[who],web3,broker.address,c.address,e,storage,events) for who in setup.subscribers if who!=validator}
                        claim,own=assess_epoch(actors[validator],web3,broker.address,c.address,e,storage,events=events);posted=claim
                        if scenario=='mismatch' and e==min(1,ne-1):
                            scores=[list(row) for row in claim.scores];scores[0][0]=max(0,scores[0][0]-1);posted=replace(claim,scores=scores)
                        operation='initial_claim';record(operation,submit_claim(web3,broker.address,c.address,e,posted,validator,events))
                        mark(events,'independent_verification_dispatched',c.address,e);future=executor.submit(service.process_epoch,c.address,e)
                        def consume(data,quality):
                            nonlocal consumed
                            if data!=originals or len(quality.scores)!=nrp:raise ValueError('actual application input mismatch')
                            total=sum(sum(row)*quality.scores[i][x] for i,matrix in enumerate(data) for x,row in enumerate(matrix) if quality.acceptance[i][x])
                            expected=0
                            for i in range(nrp):
                                for x in range(m):
                                    if posted.acceptance[i][x]:expected+=sum(originals[i][x])*posted.scores[i][x]
                            if total!=expected:raise ValueError('quality-assessed application aggregate mismatch')
                            consumed+=1
                        from validation.relation import ValidationResult
                        consume(own,ValidationResult(setup.publishers,posted.acceptance,posted.scores));mark(events,'application_consumed',c.address,e,validator)
                        for who in setup.subscribers:
                            if who!=validator:assess_epoch(actors[who],web3,broker.address,c.address,e,storage,consume,events,recovered=recoveries[who].result())
                        operation='independent_verification_and_required_adjudication';verified=future.result();verification_count+=1
                    q=c.functions.epochClaim(e).call()
                    result['epoch_outputs'].append({'epoch_index':e,'original_compact':bytes(q[0]).hex(),'authoritative_compact':bytes(q[5]).hex(),'digest':bytes(q[1]).hex(),'signed_acceptance':verified.acceptance,'signed_scores':verified.scores,'signed_flags':verified.flags})
                    if c.functions.epochClaim(e).call()[3]==1:
                        advance(c.functions.epochClaim(e).call()[2]);record('ordinary_finalization',service.finalize_epoch(c.address,e))
                    else:adjudications+=1
                for label,r in service.receipts:
                    if not any(x['transaction']==r.transactionHash.hex() for x in receipts):record(label,r)
                credits_before=web3.eth.get_balance(c.address);send(c.functions.payment());all_participants=[s.address for s in signers]+[owner]
                credits={who:c.functions.funds(who).call()[4] for who in all_participants};assert sum(credits.values())==credits_before
                for who,amount in credits.items():
                    if amount:send(c.functions.withdraw(),who)
                assert web3.eth.get_balance(c.address)==0
                advance(max(epoch[3]+epoch[4] for epoch in epochs));pool.release(c.address,web3.eth.get_block('latest').timestamp)
                result.update(status='PASS',actual_consumptions=consumed,mandatory_verifications=verification_count,actual_enclave_Algorithm1_runs=worker.call('status')['validation_runs'],adjudications=adjudications,payouts=credits,conservation_error_wei=0,reputation={who:broker.functions.reputationOf(who).call() for who in all_participants if who!=owner})
    except Exception as exc:
        tx_hash=transaction_hash_from_error(exc)
        if tx_hash:
            r=web3.eth.get_transaction_receipt(tx_hash);tx=web3.eth.get_transaction(tx_hash)
            contract=broker if tx['to']==broker.address else c
            operation=contract.get_function_by_selector(bytes(tx['input'])[:4]).fn_name
            receipts.append({'operation':operation,'transaction':tx_hash,'status':r.status,'gas_used':r.gasUsed,'calldata_bytes':len(tx['input']),'gas_allowance':tx['gas'],'block_gas_limit':web3.eth.get_block(r.blockNumber).gasLimit})
        result.update(status='BLOCKED',failed_operation=operation,error=type(exc).__name__+': '+str(exc)[:700])
    finally:
        result['ipfs_operations']=getattr(storage,'events',[])
        (output/'execution.json').write_text(json.dumps(result,indent=2))
    return result


def synthetic_cohort(nrp,m,n):
    """Prescribed F0 where applicable; otherwise simple legitimate shared synthetic observations."""
    if (nrp,m,n)!=(6,5,10):return tuple(tuple(tuple(100*x+10*y+i%2 for y in range(n)) for x in range(m)) for i in range(nrp))
    offsets=[[[0]*10,[1]*10,[0]*5+[3]*5,[1]*5+[4]*5,[0]*7+[5]*3,[10]*10],[[0]*10,[1]*10,[0]*10,[1]*10,[10]*10,[10]*10],[[10*i]*10 for i in range(6)],[[i%2]*10 for i in range(6)],[[0]*10]*3+[[10]*10]*3]
    return tuple(tuple(tuple(100*x+10*y+offsets[x][i][y] for y in range(n)) for x in range(m)) for i in range(nrp))
