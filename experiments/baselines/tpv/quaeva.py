"""Literature-grounded QuaEva/Algorithm1 validation and direct encrypted delivery."""
import sys,os,json,time,secrets,argparse
from pathlib import Path
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'src'))
from eth_utils import keccak
from enclave.process import RemoteRejected
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.chain import MeasuredChain,Profile
from experiments.instrumentation.storage import MeasuredStorage
from experiments.instrumentation.observer import RPCObserver
from experiments.baselines.shared.runtime import compile_contracts
from experiments.baselines.tpv.run import Funding
from .quaeva_crypto import program_hash,config_hash,cohort_hash
from .quaeva_process import QuaEvaProcess

def authoritative(chain,c,setup,receipts):
    w3=chain.w3
    assert c.functions.submissions().call()==len(setup['workers'])
    for name,value in [('program',setup['program']),('configuration',setup['configuration']),('setupNonce',setup['nonce']),('requesterEncryptionKey',setup['requester_enc']),('enclaveEncryptionKey',setup['enclave_enc'])]:assert bytes(getattr(c.functions,name)().call())==value
    assert c.functions.requester().call()==setup['requester'] and c.functions.enclaveSigner().call()==setup['enclave'] and c.functions.epoch().call()==setup['epoch']
    records=[];events=[]
    for i,receipt in enumerate(receipts):
        assert receipt.status==1 and receipt.blockHash==w3.eth.get_block(receipt.blockNumber).hash
        logs=c.events.WorkerSubmitted().process_receipt(receipt);assert len(logs)==1
        args=logs[0]['args'];assert args['worker']==i and args['epoch']==setup['epoch'] and args['signer']==setup['workers'][i] and logs[0]['address']==c.address
        ref,commit,sig=c.functions.evidence(i).call()
        assert bytes(ref)==bytes(args['cid']) and bytes(commit)==bytes(args['commitment']) and c.functions.workers(i).call()==setup['workers'][i] and bytes(c.functions.workerSigningKey(i).call())==setup['worker_keys'][i]
        records.append({'reference':bytes(ref),'commitment':bytes(commit),'signature':bytes(sig)})
        events.append({'transaction':receipt.transactionHash.hex(),'block':receipt.blockNumber,'block_hash':receipt.blockHash.hex(),'log_index':logs[0]['logIndex'],'epoch':args['epoch'],'worker':i,'signer':args['signer'],'reference':bytes(ref).hex(),'commitment':bytes(commit).hex(),'canonical_local_receipt':True})
    return records,events

def reject(call,label,checks,rec):
    try:call()
    except RemoteRejected as exc:
        checks.append({'check':label,'status':'PASS','rejection':str(exc).split(':')[0]});rec.emit('negative_probe',operation=label,status='REJECTED_AS_REQUIRED')
    else:raise AssertionError('required rejection failed: '+label)

def run(output,workers=6,m=5,n=10,sigma=1,smt=5000,mtv=6666,seed=990101):
    configuration={'workers':workers,'requesters':1,'m':m,'n':n,'sigma':sigma,'smt':smt,'mtv':mtv,'seed':seed,'program':program_hash().hex(),'transport':'direct supervised JSON pipes; individual Kubo ingress','suite':'HPKE X25519/HKDF-SHA256/AES256GCM; secp256k1 signing','simulated_attestation':True}
    identity={'campaign_id':'phase4_6A-development','run_id':Path(output).name,'trial_id':'quaeva-dev-'+str(seed),'paired_workload_id':'sensing-seed-'+str(seed),'architecture':'TPV','experimental_path':'QuaEva_A1','observation_class':'DEVELOPMENT_ONLY','trial_kind':'development'}
    store=RunStore(Path(output).parent,identity,configuration);rec=store.begin();assert rec is not None,'completed execution must not be repeated'
    try:
        chain=MeasuredChain(Profile(),store.attempt,rec);N=workers
        cfg={'N':N,'m':m,'n':n,'sigma':sigma,'smt':smt,'mtv':mtv,'epoch':1,'seed':seed,'chain':chain.w3.eth.chain_id,'directory':str(store.attempt.resolve()),'identity':rec.identity}
        with ExitStack() as stack,RPCObserver(chain):
            E=stack.enter_context(QuaEvaProcess('enclave',cfg,rec));R=stack.enter_context(QuaEvaProcess('requester',cfg,rec));W=stack.enter_context(QuaEvaProcess('publishers',cfg,rec));O=stack.enter_context(QuaEvaProcess('reference',cfg,rec))
            setup={'chain':cfg['chain'],'epoch':1,'program':program_hash(),'configuration':config_hash(cfg),'nonce':secrets.token_bytes(32),'requester':R.public['address'],'requester_enc':R.public['encryption_key'],'enclave':E.public['address'],'enclave_enc':E.public['encryption_key'],'workers':W.public['workers'],'worker_keys':W.public['worker_keys']}
            rp=R.call('possession',c=setup);ep=E.call('possession',c=setup)
            artifacts=compile_contracts(store.attempt/'compiler')
            with rec.context(stage='setup',role='requester'):
                c=chain.deploy(artifacts['QuaEvaEvidence'],setup['program'],setup['configuration'],setup['nonce'],1,R.public['signing_key'],setup['requester_enc'],E.public['signing_key'],setup['enclave_enc'],setup['worker_keys'],rp,ep)
                setup['task']=c.address
                for who in setup['workers']:chain.send(Funding(chain.w3,who),value=10**17,label='fixture_wallet_funding')
                for actor in (E,R,W):actor.call('install',c=setup,rproof=rp,eproof=ep)
            expected=O.call('reference');endpoint='http://127.0.0.1:15001';host=MeasuredStorage(endpoint,rec);node=host.node_info()
            # Component A begins after original fixture preparation and all setup.
            Astart=time.perf_counter_ns();rec.emit('milestone',operation='original_cohort_ready',stage='A_submission')
            submissions=[];receipts=[]
            for i,who in enumerate(setup['workers']):
                with rec.context(stage='A_submission',role='publisher',actor=who,epoch=1,task=c.address):
                    packet=W.call('publish',index=i,endpoint=endpoint);submissions.append(packet)
                    raw=W.call('sign_submission',index=i,nonce=chain.w3.eth.get_transaction_count(who),gas=16777216,gas_price=chain.w3.eth.gas_price)
                    class SignedSubmission:
                        fn_name='worker_individual_submission'
                        def transact(self,args):return chain.w3.eth.send_raw_transaction(raw)
                    receipts.append(chain.send(SignedSubmission(),who,label='worker_individual_submission'))
            Aend=time.perf_counter_ns();rec.emit('milestone',operation='complete_committed_cohort_available',stage='A_submission')
            # Component B: actual event/state reading, concurrent individual retrieval, two IPC hops.
            Bstart=time.perf_counter_ns()
            with rec.context(stage='B_validation_delivery',role='computing_node_host',task=c.address,epoch=1):
                records,events=authoritative(chain,c,setup,receipts)
                for event in events:rec.emit('confirmed_submission_event',operation='observe_WorkerSubmitted',**event)
                def retrieve_one(i):
                    with rec.context(stage='B_validation_delivery',role='computing_node_host',actor='host-retriever-'+str(i),epoch=1,task=c.address):
                        start=time.perf_counter_ns();blob=host.get(records[i]['reference']);assert keccak(blob)==records[i]['commitment']
                        rec.emit('span',operation='host_CID_and_content_retrieval',worker_index=i,start_ns=start,end_ns=time.perf_counter_ns(),ciphertext_bytes=len(blob));return blob
                with ThreadPoolExecutor(max_workers=min(N,6)) as retrievals:blobs=list(retrievals.map(retrieve_one,range(N)))
                envelope=E.call('evaluate',c=setup,records=records,blobs=blobs)
                # Only ciphertexts and public authenticated quality/context cross the host.
                allowed={'context','cohort','output','flags','signature','ciphertexts','primary_evaluations'};assert set(envelope)==allowed
                recovered=R.call('consume',packet=envelope)
            Bend=recovered['consumed_at_ns'];host_done=time.perf_counter_ns()
            assert recovered['acceptance']==expected['acceptance'] and recovered['scores']==expected['scores'] and recovered['original_hashes']==expected['original_hashes'] and recovered['application_value']==expected['application_value']
            assert E.call('status')['primary_evaluations']==1
            measured={'A_submission_seconds':(Aend-Astart)/1e9,'B_validation_to_actual_consumption_seconds':(Bend-Bstart)/1e9,'B_host_observed_roundtrip_seconds':(host_done-Bstart)/1e9,'ingress_ciphertext_objects':N,'ingress_ciphertext_bytes':sum(x['ciphertext_bytes'] for x in submissions),'host_retrieved_ciphertext_bytes':sum(map(len,blobs)),'egress_ciphertext_objects':len(envelope['ciphertexts']),'egress_ciphertext_bytes':sum(map(len,envelope['ciphertexts'])),'onchain_result_transactions':0,'payment_transactions':0,'primary_evaluations':1}
            # Focused negative probes occur after the measured successful workflow.
            checks=[]
            with rec.context(trial_kind='negative_probe',stage='negative_probe',negative_probe=True):
                bad=[dict(x) for x in records];sig=bad[0]['signature'];bad[0]['signature']=bytes([sig[0]^1])+sig[1:]
                reject(lambda:E.call('probe_ingress',c=setup,records=bad,blobs=blobs),'modified_worker_signature',checks,rec)
                tampered=list(blobs);tampered[0]=bytes([blobs[0][0]^1])+blobs[0][1:]
                reject(lambda:E.call('probe_ingress',c=setup,records=records,blobs=tampered),'modified_ciphertext',checks,rec)
                bad=[dict(x) for x in records];bad[0]['commitment']=bytes(32)
                reject(lambda:E.call('probe_ingress',c=setup,records=bad,blobs=blobs),'inconsistent_commitment',checks,rec)
                stale=dict(setup);stale['epoch']=2
                reject(lambda:E.call('probe_ingress',c=stale,records=records,blobs=blobs),'stale_epoch',checks,rec)
                substitute=dict(setup);substitute['task']='0x'+'11'*20
                reject(lambda:E.call('probe_ingress',c=substitute,records=records,blobs=blobs),'substituted_task',checks,rec)
                reject(lambda:R.call('wrong_key',packet=envelope),'unauthorized_requester_decryption',checks,rec)
                wrong=dict(envelope);wrong['signature']=bytes(65)
                reject(lambda:R.call('consume',packet=wrong),'modified_assessment_signature',checks,rec)
                wrong=dict(envelope);wrong['context']=substitute
                reject(lambda:R.call('consume',packet=wrong),'requester_wrong_task',checks,rec)
                reject(lambda:E.call('evaluate',c=setup,records=records,blobs=blobs),'repeat_primary_evaluation',checks,rec)
                for actor in (E,R,W):reject(lambda actor=actor:actor.call('export_private_key'),'private_key_export_forbidden_'+actor.role,checks,rec)
                reject(lambda:E.call('export_plaintext'),'enclave_plaintext_export_forbidden',checks,rec)
                raw=W.call('sign_submission',index=0,nonce=chain.w3.eth.get_transaction_count(setup['workers'][0]),gas=16777216,gas_price=chain.w3.eth.gas_price)
                chain.send(SignedSubmission(),setup['workers'][0],label='reject_duplicate_worker_submission',success=False)
                checks.append({'check':'duplicate_blockchain_submission','status':'PASS'})
            assert E.call('status')['primary_evaluations']==1
            dump(store.attempt/'public_setup.json',{'context':setup,'requester_signing_key':R.public['signing_key'],'enclave_signing_key':E.public['signing_key'],'requester_possession':rp,'enclave_simulated_program_assertion':ep,'hardware_attestation':False,'node':node,'role_process_ids':{'enclave':E.process.pid,'requester':R.process.pid,'publishers':W.process.pid,'reference':O.process.pid}})
            result={'status':'PASS','scope':'DEVELOPMENT_ONLY; one requester, one complete cohort; no reward/result-recording lifecycle','measurements':measured,'submission_events':events,'submissions':submissions,'numerical_outputs':{'acceptance':recovered['acceptance'],'scores':recovered['scores'],'flags':list(envelope['flags'])},'independent_reference':expected,'original_recovery_hashes':recovered['original_hashes'],'application_value':recovered['application_value'],'negative_checks':checks,'no_plaintext_host_interface':{'allowed_enclave_response_fields':sorted(allowed),'ingress_ciphertexts_only':True,'egress_ciphertexts_only':True,'requester_returns_original_hashes_not_originals':True,'process_boundary':'OS subprocess JSON pipes; not SGX isolation'},'source_program':program_hash().hex(),'concurrency':{'host_retrieval_threads':min(N,6),'requesters':1,'publisher_role_processes':1,'enclave_processes':1,'requester_processes':1}}
            dump(store.attempt/'execution.json',result)
        rec.emit('execution',operation='completed',status='SUCCESS');store.finish('SUCCESS');return {'directory':str(store.attempt),'status':'PASS','measurements':measured}
    except Exception as exc:
        dump(store.attempt/'failure.json',{'status':'FAILED','error_type':type(exc).__name__});store.finish('FAILED');raise

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='results/development/phase4_6A/quaeva-six-workers');p.add_argument('--workers',type=int,choices=[6,12,18,24,30],default=6);p.add_argument('--rows',type=int,default=5);p.add_argument('--columns',type=int,default=10);p.add_argument('--sigma',type=int,default=1);p.add_argument('--smt',type=int,default=5000);p.add_argument('--mtv',type=int,default=6666);p.add_argument('--seed',type=int,default=990101);args=p.parse_args()
    print(json.dumps(run(args.output,args.workers,args.rows,args.columns,args.sigma,args.smt,args.mtv,args.seed)))
if __name__=='__main__':main()
