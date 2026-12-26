"""External runner using every accepted production transition, without source edits."""
from concurrent.futures import ThreadPoolExecutor,Future
from dataclasses import replace
from threading import Event
from time import perf_counter
from crypto.codec import Signer
from crypto.nonce import NonceStore
from protocol.deployment import actor_wallets
from protocol.evidence_workflow import generate_report,submit_batches,publish_aggregate,prepare_report,prepare_subscriber
from protocol.runtime import RuntimeService,WorkerPool,assess_epoch,recover_subscriber_epoch,authoritative_outputs
from protocol.claim import OUTPUT_TYPES
from crypto.codec import abi
from experiments.baselines.shared.fixture import registered_worker,form_common
from experiments.baselines.tpv.run import Funding
from experiments.baselines.shared.reference import assert_outputs

def mutate(claim,kind='score'):
    if kind=='invalidity':return replace(claim,acceptance=tuple((0,)*len(row) for row in claim.acceptance),scores=tuple((0,)*len(row) for row in claim.scores),flags=(1,)+tuple(0 for _ in claim.flags[1:]))
    for i,arow in enumerate(claim.acceptance):
        for x,a in enumerate(arow):
            if a:
                scores=[list(row) for row in claim.scores];A=[list(row) for row in claim.acceptance]
                if kind=='acceptance':A[i][x]=0;scores[i][x]=0
                else:scores[i][x]=scores[i][x]-1 if scores[i][x] else 1
                return replace(claim,scores=scores,acceptance=A)
    raise ValueError('no eligible accepted row for prescribed mutation')

def run(chain,storage,workload,clock,dependency_check=False,mutation_kind='score'):
    rec=chain.records;w3=chain.w3;data=workload.cohorts();events=[];outputs=[];milestones=[]
    audit=None
    if getattr(workload,'audit_financial',False):
        from experiments.readiness.financial import Audit
        audit=Audit(workload)
    with rec.context(stage='service',role='SP'):broker,worker=registered_worker(chain)
    signers=[Signer() for _ in range(workload.subscribers+workload.candidates)]
    try:
        with actor_wallets(w3,signers):
            for s in signers:
                with rec.context(stage='fixture',operation='fixture_wallet_funding'):chain.send(Funding(w3,s.address),value=10**17,label='fixture_wallet_funding')
            initial_balances={s.address:str(w3.eth.get_balance(s.address)) for s in signers}
            with rec.context(stage='formation',role='SP'):
                task,cfg,setup,actors=form_common(chain,broker,worker,storage,signers,workload.epoch_rows,workload.columns,workload.epochs,workload.sigma,workload.smt,workload.mtv,workload.subscribers,workload.publishers)
            if audit:audit.start(w3,broker,task,setup,cfg,initial_balances)
            if getattr(workload,'setup_only',False):
                assert task.functions.keyActive().call()
                return {'status':'PASS','architecture':'HDVS_BMCS','setup_only':True,'task':task.address,'broker':broker.address,'outputs':[],'milestones':[],'events':events,'mandatory_verifications':0,'subscribers':list(setup.subscribers),'publishers':list(setup.publishers),'worker':worker.call('status'),'scope':'Actual honest task setup only; no sensing, evidence, validation or settlement execution.'}
            pool=WorkerPool();pool.add(worker);service=RuntimeService(w3,broker.address,storage,pool,events)
            nonces=NonceStore.create(chain.output/'private_nonce_journal.sqlite');handles={}
            for e,epoch in enumerate(cfg[-1]):
                raw=data[e]
                prepared_reports={p:prepare_report(actors[p],setup,epoch,nonces,handles) for p in setup.publishers}
                prepared_subscribers={p:prepare_subscriber(actors[p],setup,epoch) for p in setup.subscribers}
                clock.advance(w3,epoch[1]);ready=perf_counter();rec.emit('milestone',operation='cohort_ready',epoch=e,task=task.address)
                packets=[]
                for i,p in enumerate(setup.publishers):
                    with rec.context(task=task.address,epoch=e,role='publisher',actor=p,stage='publisher_evidence'):
                        signer=next(s for s in signers if s.address==p);h,v=generate_report(actors[p],setup,epoch,raw[i],signer,nonces,handles,prepared_reports[p],events);packets.append((h,v))
                rec.emit('milestone',operation='evidence_published',epoch=e)
                if getattr(workload,'collect_evidence_sizes',False):
                    for i,(h,v) in enumerate(packets):
                        rec.emit('evidence_size',operation='actual_report_sizes',epoch=e,actor=h.publisher,report_ciphertext_bytes=len(v.blob),original_matrix_encoding_bytes=len(abi(['int128[][]'],[raw[i]])),publisher_signed_record_encoding_bytes=len(abi(['address','(bytes32,bytes32,bytes)'],[h.publisher,(v.hD,v.hC,v.signature)])),SP_wire_bytes=len(abi(['address','bytes','bytes32','bytes32','bytes'],[h.publisher,v.blob,v.hD,v.hC,v.signature])),scope='RQ2 diagnostics only; encoding reference work outside computation roots, never enabled for comparative latency runs')
                with rec.context(task=task.address,epoch=e,stage='evidence',role='SP'):
                    reference,batch=publish_aggregate(setup,epoch,packets,storage,events)
                    batch_observations=[];registration_start=perf_counter()
                    submit_batches(w3,task,chain.owner,1,e,reference,batch,chain.profile.transaction_cap,observations=batch_observations)
                    registration_end=perf_counter();offset=0
                    for index,row in enumerate(batch_observations):
                        members=[item[0] for item in batch[offset:offset+row['record_count']]]
                        rec.emit('batch',operation='evidence_registration_batch',batch_index=index,publisher_membership=members,first_CID_registration=index==0,requested_maximum=None,gas_budget=chain.profile.transaction_cap,**row)
                        offset+=row['record_count']
                    committed_at=perf_counter()
                    rec.emit('submission',operation='complete_evidence_registration',batch_count=len(batch_observations),publisher_records=offset,gas_used=sum(r['gas_used'] for r in batch_observations),calldata_bytes=sum(r['calldata_bytes'] for r in batch_observations),elapsed_seconds=registration_end-registration_start)
                    clock.advance(w3,epoch[2])
                rec.emit('milestone',operation='evidence_frozen',epoch=e)
                validator=setup.subscribers[e%len(setup.subscribers)];accepted=Future();generated=Future();gate=Event();uses=[]
                def consumer(who):
                    with rec.context(task=task.address,epoch=e,role='subscriber',actor=who,stage='runtime'):
                        rec.emit('milestone',operation='recovery_started')
                        claim,originals=assess_epoch(actors[who],w3,broker.address,task.address,e,storage,events=events,prepared=prepared_subscribers[who])
                        rec.emit('milestone',operation='original_recovered');rec.emit('milestone',operation='initial_assessment_ready')
                        if who==validator:generated.set_result(mutate(claim,mutation_kind) if e in workload.attacked_epochs() else claim)
                        quality=claim
                        value=sum(sum(row)*quality.scores[i][x] for i,matrix in enumerate(originals) for x,row in enumerate(matrix) if quality.acceptance[i][x])
                        use=perf_counter();rec.emit('milestone',operation='application_consumed',checksum=value)
                        assert originals==raw
                        return {'actor':who,'used_at':use,'initial_outputs':quality.outputs()}
                active_start=perf_counter()
                with ThreadPoolExecutor(max_workers=workload.subscribers) as recipients,ThreadPoolExecutor(max_workers=1) as verification:
                    fs=[recipients.submit(consumer,p) for p in setup.subscribers];posted=generated.result(timeout=90)
                    with rec.context(epoch=e,task=task.address,stage='runtime',role='subscriber',actor=validator):chain.send(task.functions.uploadResult(1,e,abi(OUTPUT_TYPES,posted.outputs())),validator,label='subscriber_claim')
                    rec.emit('milestone',operation='claim_accepted',epoch=e);accepted.set_result(True)
                    def verify():
                        if dependency_check and not gate.wait(90):raise RuntimeError('functional dependency gate timed out')
                        with rec.context(epoch=e,task=task.address,stage='runtime',role='SP'):
                            rec.emit('milestone',operation='independent_verification_started')
                            result=service.process_epoch(task.address,e)
                            completed=perf_counter()
                            verification_at=next(x['at'] for x in reversed(events) if x['event']=='independent_verification_completed' and x['epoch_index']==e)
                            rec.emit('milestone',operation='signed_independent_verification',completed_at=verification_at,workflow_completed_at=completed)
                            return result,completed,verification_at
                    vf=verification.submit(verify)
                    try:uses=[f.result(timeout=90) for f in fs]
                    finally:gate.set()
                    verified,verified_at,verification_at=vf.result(timeout=90)
                finalize_seconds=0
                if task.functions.epochClaim(e).call()[3]==1:
                    clock.advance(w3,task.functions.epochClaim(e).call()[2]);start=perf_counter()
                    with rec.context(epoch=e,task=task.address,stage='runtime',role='SP'):service.finalize_epoch(task.address,e)
                    finalize_seconds=perf_counter()-start
                actual=authoritative_outputs(task,{'publisherCount':workload.publishers,'epochs':cfg[-1]},e)
                ref=assert_outputs({'acceptance':[list(a) for a in actual[0]],'scores':[list(s) for s in actual[1]]},raw,workload.sigma,workload.smt,workload.mtv)
                rec.emit('milestone',operation='terminal_result',epoch=e)
                outputs.append({'epoch':e,'acceptance':actual[0],'scores':actual[1],'flags':actual[2],'reference':ref,'initial_claim':posted.outputs(),'independent_result':verified.output()})
                milestones.append({'epoch':e,'ready':ready,'committed_at':committed_at,'submission_seconds':committed_at-ready,'initial_use_all_seconds':max(x['used_at'] for x in uses)-committed_at,'registration_seconds':registration_end-registration_start,'uses':uses,'independent_verification_completed_at':verification_at,'verification_workflow_completed_at':verified_at,'L_all_seconds':max(x['used_at'] for x in uses)-ready,'active_validation_seconds':verified_at-active_start+finalize_seconds,'functional_dependency_check':dependency_check,'corrected':e in workload.attacked_epochs()})
            with rec.context(stage='settlement',role='SP'):
                balance=w3.eth.get_balance(task.address);chain.send(task.functions.payment());people=[s.address for s in signers]+[chain.owner];credits={p:task.functions.funds(p).call()[4] for p in people};assert sum(credits.values())==balance
                if audit:audit.settle(w3,broker,task,outputs)
                rec.emit('financial',operation='actual_balance_conservation',deposit_balance_wei=str(balance),credits_wei={k:str(v) for k,v in credits.items()},conservation_error_wei='0')
                for p,amount in credits.items():
                    if amount:
                        before=w3.eth.get_balance(p) if audit else None
                        receipt=chain.send(task.functions.withdraw(),p)
                        if audit:audit.withdrawal(w3,p,before,receipt)
                assert w3.eth.get_balance(task.address)==0
                rec.emit('milestone',operation='task_settlement')
            status=worker.call('status');assert status['validation_runs']==workload.epochs
            if audit:
                from experiments.instrumentation.records import dump
                dump(chain.output/'financial_audit.json',audit.result)
            return {'status':'PASS','architecture':'HDVS_BMCS','task':task.address,'broker':broker.address,'outputs':outputs,'milestones':milestones,'mandatory_verifications':workload.epochs,'worker':status,'events':events,'conservation_error_wei':0,'credits':credits,'subscribers':list(setup.subscribers),'publishers':list(setup.publishers),'reputation':{p:broker.functions.reputationOf(p).call() for p in (*setup.subscribers,*setup.publishers)},'concurrency':f'{workload.subscribers} authorized recipient threads + one independent verifier process/control thread','dependency_check':dependency_check}
    finally:worker.close()
