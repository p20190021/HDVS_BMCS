"""Native development batch comparison: NS1 timings and NS2 concurrent functional flow."""
import sys,json,time,uuid,hashlib,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from eth_utils import keccak,to_checksum_address
import rlp
from crypto.codec import Signer,abi,verify_digest
from crypto.reports import Header
from crypto.mask import mask_matrix,transform,recover
from crypto.keys import epoch_key
from crypto.nonce import NonceStore
from crypto.task_gdh import TaskParticipant
from protocol.deployment import actor_wallets,deploy_contract
from protocol.foundations import sensing_requirements,encode_task_config
from protocol.key_setup import task_snapshot,recorded_setup,publish_controller_information,verify_member_from_chain,activation_after_public_checks
from protocol.claim import Claim,OUTPUT_TYPES
from protocol.adjudication import VerificationResult,needs_adjudication
from protocol.evidence import cid_for
from protocol.evidence_submission import submit_batches
from validation.relation import validate
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.chain import MeasuredChain,Profile
from experiments.instrumentation.observer import RPCObserver
from experiments.instrumentation.storage import MeasuredStorage
from experiments.instrumentation.workloads import Workload
from experiments.baselines.shared.fixture import advance
from experiments.baselines.shared.reference import assert_outputs
from experiments.baselines.tpv.run import Funding
from .evidence import encrypt,decrypt,digest,extract,AGGREGATE_TYPES
from .process import BatchProcess
from .relay import Collector

def artifacts():
    folder=ROOT/'experiments/baselines/hdvs_batch/compiler';inp=json.loads((folder/'compiler_input.json').read_text());out=json.loads((folder/'compiler_output.json').read_text())
    hashes={'hdvs_batch/candidate/'+name:hashlib.sha256(v['content'].encode()).hexdigest() for name,v in inp['sources'].items()}
    assert all(hashlib.sha256((ROOT/'experiments/baselines'/p).read_text().encode()).hexdigest()==h for p,h in hashes.items())
    meta={'source_hashes':hashes,'settings':inp['settings'],'compiler_input_sha256':hashlib.sha256((folder/'compiler_input.json').read_bytes()).hexdigest(),'status':'CURRENT_SOURCE_MATCHED'}
    dump(folder/'ACTIVE_COMPILER.json',meta)
    return {name:{'abi':out['contracts'][name+'.sol'][name]['abi'],'bytecode':out['contracts'][name+'.sol'][name]['evm']['bytecode']['object'],'runtime':out['contracts'][name+'.sol'][name]['evm']['deployedBytecode']['object'],'source':'hdvs_batch/candidate/'+name+'.sol',**meta} for name in ('BRSC','TSSC')}

def setup_task(chain,art,worker,broker,storage,signers,ns):
    subs=signers[:ns];pubs=signers[ns:];actors={s.address:TaskParticipant(s.address) for s in signers}
    reply=worker.call('encryption_key_registration',sp=chain.owner,version=1);chain.send(broker.functions.registerEnclaveEncryptionKey(reply['public_key'],reply['signature']))
    for s in signers:chain.send(broker.functions.register(2 if s in subs else 1),s.address)
    now=chain.w3.eth.get_block('latest').timestamp;end=now+100000;start=end+100
    epoch=(1,start,start+1000,start+2000,1000,5,10,0,1,5000,6666)
    money=(10000,50000,2520,2520,2520,2520,max(10,len(pubs)+ns-1),2,1,200,1000,2000,30000)
    cfg=(keccak(text=uuid.uuid4().hex),chain.owner,len(pubs),0,now+10000,end,3600,money,sensing_requirements(['synthetic'],[(1,6)],2,1),(epoch,))
    expected=to_checksum_address(keccak(rlp.encode([bytes.fromhex(broker.address[2:]),chain.w3.eth.get_transaction_count(broker.address)]))[-20:])
    creation=bytes.fromhex(art['TSSC']['bytecode'])
    receipt=chain.send(broker.functions.createTask(creation,encode_task_config(cfg),expected),subs[0].address,label='create_comparison_task')
    c=chain.w3.eth.contract(address=expected,abi=art['TSSC']['abi']);runtime=len(chain.w3.eth.get_code(expected));assert runtime==len(art['TSSC']['runtime'])//2
    chain.deployments.append({'source':art['TSSC']['source'],'address':expected,'runtime_bytes':runtime,'creation_bytes':len(creation),'full_initcode_bytes':len(creation),'runtime_headroom':24576-runtime,'transaction':receipt.transactionHash.hex(),'deployment':'direct BRSC CREATE; outer createTask calldata separate'});chain.flush()
    for s in signers:
        sub=s in subs;fn=c.functions.subscribeWithDH(1,actors[s.address].public(c.address,1)) if sub else c.functions.reservePublisherWithDH(1,actors[s.address].public(c.address,1))
        chain.send(fn,s.address,c.functions.requiredAdvance(sub).call())
    advance(chain.w3,cfg[4]);chain.send(c.functions.selectPublishers())
    worker.call('task_context',context=task_snapshot(chain.w3,broker.address,c.address))
    dh=worker.call('task_dh_public',task=c.address);chain.send(c.functions.registerEnclaveDH(dh['public'],dh['signature']))
    setup=recorded_setup(chain.w3,broker.address,c.address)
    ref,hashes=publish_controller_information(actors[setup.controller],chain.w3,broker.address,c.address,storage)
    chain.send(c.functions.commitGroupInformation(ref,hashes),setup.controller)
    worker.call('task_context',context=task_snapshot(chain.w3,broker.address,c.address))
    assert worker.call('task_gdh_accept',task=c.address,attempt=1,blob=storage.get(ref))['ok']
    for who in (*setup.subscribers,*setup.publishers):assert verify_member_from_chain(actors[who],chain.w3,broker.address,c.address,storage)['ok']
    advance(chain.w3,c.functions.setupChallengeEnd().call());chain.send(activation_after_public_checks(chain.w3,broker.address,c.address,storage))
    return c,epoch,setup,actors

def run(ns,resume=False,max_batch_size=None,functional_auto_split=False,run_id=None,output_root=None,functional_checks=False):
    config={'publishers':6,'subscribers':ns,'epochs':1,'m':5,'n':10,'sigma':1,'smt':5000,'mtv':6666,'seed':990101,'mode':'timing_comparison' if ns==1 else 'functional_concurrency_check','profile':{'name':'reference-cap'}}
    identity={'campaign_id':'phase4_6B-development','run_id':'hdvs-batch-ns'+str(ns),'trial_id':'hdvs-batch-ns'+str(ns)+'-990101','paired_workload_id':'sensing-seed-990101','architecture':'HDVS aggregate','experimental_path':'Batch_CID','observation_class':'DEVELOPMENT_ONLY','trial_kind':'development' if ns==1 else 'functional_check'}
    config.update(max_batch_size=max_batch_size,functional_auto_split=functional_auto_split)
    if run_id is not None:
        identity.update(campaign_id='phase4_6D-functional',run_id=run_id,trial_id=run_id,trial_kind='functional_check');config['mode']='functional_submission_check'
    store=RunStore(Path(output_root) if output_root else ROOT/'results/development/phase4_6B',identity,config);rec=store.begin(resume=resume);assert rec is not None,'completed work must not be repeated'
    art=artifacts();chain=MeasuredChain(Profile(),store.attempt,rec);endpoint='http://127.0.0.1:15001';storage=MeasuredStorage(endpoint,rec)
    try:
        with RPCObserver(chain):
            with rec.context(stage='setup'):
                # Preserve the four-contract topology; original verifier source/artifacts reused.
                sp1,r1=deploy_contract(chain.w3,chain.owner,'SP1Verifier',original=True)
                nitro,r2=deploy_contract(chain.w3,chain.owner,'NitroEnclaveVerifier',(chain.owner,120,[]),original=True)
                chain.deployments.extend([r1,r2]);broker=chain.deploy(art['BRSC'],keccak(bytes.fromhex(art['TSSC']['bytecode'])))
                chain.send(broker.functions.configureServicePolicy('0x'+'00'*20,bytes(32),0,[],True));chain.send(broker.functions.registerSP())
            worker_cfg={'authority':chain.owner,'domain':{'chain_id':chain.w3.eth.chain_id,'contract':broker.address},'directory':str(store.attempt.resolve()),'identity':rec.identity}
            with BatchProcess(worker_cfg,rec) as worker:
                signers=[Signer() for _ in range(ns+6)];signer_for={s.address:s for s in signers}
                with actor_wallets(chain.w3,signers):
                    with rec.context(stage='setup'):
                        chain.send(broker.functions.requestRegistrationNonce());reply=worker.call('service_identity_registration',sp=chain.owner,nonce=bytes(broker.functions.registrationNonce(chain.owner).call()))
                        chain.send(broker.functions.registerSimulatedIdentity(reply['public_key'],reply['signature']))
                        for s in signers:chain.send(Funding(chain.w3,s.address),value=10**17,label='fixture_wallet_funding')
                        c,epoch,setup,actors=setup_task(chain,art,worker,broker,storage,signers,ns)
                        original=Workload(990101,publishers=6,candidates=12,rows=5,columns=10,sigma=1,smt=5000,mtv=6666).cohorts()[0]
                        prepared={};subscriber_prepared={};headers={p:Header(c.address,1,1,p,5,10) for p in setup.publishers}
                        nonces=NonceStore.create(store.attempt/'private_nonce_journal.sqlite')
                        for p in setup.publishers:
                            h=headers[p];participant=actors[p];mask=mask_matrix(epoch_key(participant.master(setup,0),'TRANSFORM',h.context()),h.context(),5,10)
                            key=h.key(participant.master(setup,setup.publishers.index(p)+1));prepared[p]=(mask,key,nonces.register_fresh_key(key))
                        for sub in setup.subscribers:
                            participant=actors[sub];h=headers[setup.publishers[0]]
                            subscriber_prepared[sub]=([headers[p].key(participant.master(setup,i+1)) for i,p in enumerate(setup.publishers)],mask_matrix(epoch_key(participant.master(setup,0),'TRANSFORM',h.context()),h.context(),5,10))
                        advance(chain.w3,epoch[1]);collector=Collector(setup,epoch,rec)
                    submission_start=time.perf_counter_ns()
                    for i,p in enumerate(setup.publishers):
                        mask,key,handle=prepared[p];h=headers[p]
                        with rec.context(stage='Data_Submission',role='publisher',actor=p):
                            with rec.span('publisher_transform'):matrix=transform(original[i],mask)
                            with rec.span('publisher_encrypt_transformed'):blob,hd,hc=encrypt(key,h,matrix,nonces,handle)
                            with rec.span('publisher_sign'):sig=signer_for[p].sign_digest(digest(h,hd,hc))
                            collector.send((p,blob,hd,hc,sig))
                    collector.close();received=collector.received
                    with rec.context(stage='Data_Submission',role='SP'):
                        with rec.span('SP_aggregate_encrypted_reports'):aggregate=abi(AGGREGATE_TYPES,[setup.publishers,[r[1] for r in received]])
                        with rec.span('SP_publish_aggregate_IPFS'):reference=storage.put(aggregate)
                        submissions=[(p,(hd,hc,sig)) for p,blob,hd,hc,sig in received]
                        if ns==2:
                            # Targeted new-format checks, outside measurement and without extra transactions.
                            invalid=list(submissions);p,(hd,hc,sig)=invalid[0];invalid[0]=(p,(hd,hc,bytes(65)))
                            try:c.functions.submitBatchData(1,0,reference[4:],invalid).call({'from':chain.owner})
                            except Exception:rec.emit('targeted_check',operation='reject_invalid_publisher_signature',status='PASS')
                            else:raise AssertionError('invalid signature accepted')
                            duplicate=list(submissions);duplicate[-1]=duplicate[0]
                            try:c.functions.submitBatchData(1,0,reference[4:],duplicate).call({'from':chain.owner})
                            except Exception:rec.emit('targeted_check',operation='reject_duplicate_publisher',status='PASS')
                            else:raise AssertionError('duplicate publisher accepted')
                        budget=chain.profile.transaction_cap;batch_observations=[];functional_security={}
                        if functional_auto_split:
                            full=c.functions.submitBatchData(1,0,reference[4:],submissions).estimate_gas({'from':chain.owner})
                            one=c.functions.submitBatchData(1,0,reference[4:],submissions[:1]).estimate_gas({'from':chain.owner})
                            budget=((full*110+99)//100+(one*110+99)//100)//2
                        def retain_batch(call,receipt,row):
                            tx=chain.w3.eth.get_transaction(receipt.transactionHash)
                            chain.transactions.append({'operation':'aggregate_evidence_transaction','transaction':receipt.transactionHash.hex(),'status':receipt.status,'gas_used':receipt.gasUsed,'calldata_bytes':len(tx['input']),'gas_allowance':tx['gas'],'submit_to_receipt_seconds':row['submit_to_receipt_seconds'],'batch_elapsed_including_estimation_seconds':row['batch_elapsed_ms']/1000,'transaction_record':dict(tx),'receipt':dict(receipt),'publisher_records':row['record_count'],'estimated_gas':row['estimated_gas']});chain.flush()
                            rec.emit('batch_submission',operation='aggregate_evidence_transaction',**row)
                            if functional_checks and len(batch_observations)==1 and row['record_count']<len(submissions):
                                from .submission_checks import partial_checks
                                functional_security.update(partial_checks(chain.w3,c,chain.owner,0,reference,submissions,row['record_count'],epoch[2]))
                        registration_start=time.perf_counter_ns()
                        with rec.context(operation='aggregate_evidence_transaction'):
                            submission_receipts=submit_batches(chain.w3,c,chain.owner,1,0,reference,submissions,budget,max_batch_size=max_batch_size,observations=batch_observations,on_receipt=retain_batch)
                        registration_end=time.perf_counter_ns();submission_receipt=submission_receipts[0]

                    submission_end=time.perf_counter_ns()
                    # Authoritative cohort freezes before use; development logical advancement excluded.
                    with rec.context(stage='excluded_deadline_advancement'):advance(chain.w3,epoch[2])
                    barrier=threading.Barrier(ns);subscriber_results={};intervals={}
                    def consume(sub):
                        keys,mask=subscriber_prepared[sub];barrier.wait();start=time.perf_counter_ns()
                        with rec.context(stage='Data_Validation',role='subscriber',actor=sub):
                            with rec.span('subscriber_fetch_aggregate_CID'):ref=b'\x01\x55\x12\x20'+bytes(c.functions.aggregateCID(0).call())
                            rec.emit('chain_read',operation='subscriber_evidence_authority_read',method='aggregateCID',count=1,response_CID_bytes=len(ref))
                            with rec.span('subscriber_aggregate_IPFS_retrieval'):blob=MeasuredStorage(endpoint,rec).get(ref)
                            with rec.span('subscriber_extract_reports'):reports=extract(blob,setup.publishers)
                            with rec.span('subscriber_decrypt_all_reports'):matrices=[decrypt(key,headers[p],b)[0] for key,p,b in zip(keys,setup.publishers,reports)]
                            with rec.span('subscriber_Algorithm1'):result=validate(dict(zip(setup.publishers,matrices)),setup.publishers,1,5000,6666)
                            with rec.span('subscriber_recover_originals'):restored=tuple(recover(d,mask) for d in matrices)
                        end=time.perf_counter_ns();assert restored==tuple(tuple(tuple(row) for row in d) for d in original)
                        assert_outputs({'acceptance':[list(r) for r in result.acceptance],'scores':[list(r) for r in result.scores],'flags':[0]*6},original,1,5000,6666)
                        intervals[sub]=(start,end);subscriber_results[sub]=(result,restored)
                        return sub
                    validation_start=time.perf_counter_ns()
                    with ThreadPoolExecutor(max_workers=ns) as pool:list(pool.map(consume,setup.subscribers))
                    validation_end=max(v[1] for v in intervals.values())
                    # Off-chain authority reads and official claim/verifier are explicitly separate.
                    with rec.context(stage='Official_Claim',role='assigned_subscriber',actor=setup.subscribers[0]):
                        result=subscriber_results[setup.subscribers[0]][0];claim=Claim(headers[setup.publishers[0]].context(),setup.subscribers[0],result.acceptance,result.scores,(0,)*6)
                        claim_receipt=chain.send(c.functions.uploadResult(1,0,abi(OUTPUT_TYPES,claim.outputs())),setup.subscribers[0],label='official_claim_transaction')
                    verification_start=time.perf_counter_ns()
                    with rec.context(stage='Independent_Verification',role='SP_authority_relay'):
                        worker.call('task_context',context=task_snapshot(chain.w3,broker.address,c.address))
                        records=tuple((p,*(bytes(v) for v in c.functions.evidenceRecord(0,p).call())) for p in setup.publishers)
                        worker.call('batch_context',task=c.address,e=0,aggregate=bytes(c.functions.aggregateCID(0).call()),records=records,state=c.functions.evidenceState(0).call())
                        stored=c.functions.epochClaim(0).call();assert bytes(stored[1])==claim.digest
                        worker.call('accept_claim',task=c.address,e=0,body=claim.body(),digest=claim.digest,challenge_end=stored[2])
                        reply=worker.call('verify_batch',task=c.address,e=0,endpoint=endpoint)
                        verified=VerificationResult.decode(reply['body'],reply['signature']).validate(claim,1,worker.address,tuple((p,reference[4:],hd,hc,sig) for p,hd,hc,sig in records),5)
                        assert not needs_adjudication(claim,verified)
                    verification_end=time.perf_counter_ns();privacy=worker.call('privacy_status',task=c.address);assert privacy['TMK_unavailable'] and privacy['validation_runs']==1
                    # Targeted checks after measured operations; no completed benchmark/test rerun.
                    p,blob,hd,hc,sig=received[0];bad=bytearray(blob);bad[-50]^=1
                    try:decrypt(prepared[p][1],headers[p],bytes(bad))
                    except ValueError:tamper=True
                    else:raise AssertionError('modified ciphertext accepted')
                    decoded_batches=[c.decode_function_input(chain.w3.eth.get_transaction(r.transactionHash)['input'])[1] for r in submission_receipts]
                    decoded_rows=[r for batch in decoded_batches for r in batch['batch']]
                    assert len(decoded_rows)==6 and all(bytes(r['report']['signature'])==received[i][4] for i,r in enumerate(decoded_rows))
                    assert all(bytes(batch['aggregate'])==reference[4:] for batch in decoded_batches)
                    assert set(decoded_rows[0]['report'])=={'transformed','ciphertext','signature'}
                    overlap=(min(v[1] for v in intervals.values())-max(v[0] for v in intervals.values()))/1e6
                    if ns==2:assert overlap>0 and len(subscriber_results)==2
                    operations={'Data_Submission':(submission_end-submission_start)/1e6,'Data_Validation':(validation_end-validation_start)/1e6,'Independent_Verification':(verification_end-verification_start)/1e6}
                    public={'status':'PASS','mode':config['mode'],'subscribers':ns,'actual_elapsed_ms':operations,'aggregate_file_bytes':len(aggregate),'individual_ciphertext_bytes':[len(r[1]) for r in received],'aggregate_CID':reference,'per_subscriber_logical_retrievals':1,'subscriber_validation_count':ns,'subscriber_intervals_ns':intervals,'concurrent_flow_overlap_ms':overlap if ns>1 else None,'concurrency':'Independent subscriber threads with barrier; concurrent flows, not a claim of parallel Python CPU execution','subscriber_commitment_reads':0,'subscriber_signature_verifications':0,'subscriber_individual_commitment_checks':0,'publisher_signatures_in_calldata':6,'CID_argument_occurrences':len(submission_receipts),'CID_registration_count':1,'onchain_report_fields':['transformed','ciphertext','signature'],'official_claim_transactions':1,'mandatory_enclave_evaluations':privacy['validation_runs'],'privacy':privacy,'AEAD_tamper_rejected':tamper,'result_body':reply['body'],'result_signature':reply['signature'],'claim_body':claim.body(),'numerical_outputs':{'acceptance':result.acceptance,'scores':result.scores,'flags':[0]*6},'original_recovery_hashes':[keccak(abi(['int256[][]'],[d])) for d in subscriber_results[setup.subscribers[0]][1]],'setup_publishers':setup.publishers,'setup_subscribers':setup.subscribers,'submission_transaction':submission_receipt.transactionHash.hex(),'submission_transactions':[r.transactionHash.hex() for r in submission_receipts],'submission_batches':batch_observations,'evidence_registration_elapsed_ms':(registration_end-registration_start)/1e6,'actual_submission_gas':sum(r.gasUsed for r in submission_receipts),'actual_submission_calldata_bytes':sum(r['calldata_bytes'] for r in batch_observations),'submission_gas_budget':budget,'claim_transaction':claim_receipt.transactionHash.hex(),'signed_records':records,'boundary':'No setup, key/mask generation, GDH, registration, attestation, formation, logical waiting, claim, independent verifier or settlement in initial utilization interval; no app delay'}
                    public['functional_security_checks']=functional_security
                    dump(store.attempt/'execution.json',public)
        store.finish('SUCCESS');print(json.dumps({'status':'PASS','ns':ns,'directory':str(store.attempt),'elapsed_ms':operations,'aggregate_bytes':len(aggregate)}))
    except Exception as exc:
        dump(store.attempt/'failure.json',{'error_type':type(exc).__name__,'error':str(exc)});store.finish('FAILED');raise
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--subscribers',type=int,choices=[1,2],required=True);parser.add_argument('--resume',action='store_true');parser.add_argument('--max-batch-size',type=int);parser.add_argument('--functional-auto-split',action='store_true');parser.add_argument('--run-id');parser.add_argument('--output-root');parser.add_argument('--functional-checks',action='store_true');args=parser.parse_args();run(args.subscribers,args.resume,args.max_batch_size,args.functional_auto_split,args.run_id,args.output_root,args.functional_checks)
