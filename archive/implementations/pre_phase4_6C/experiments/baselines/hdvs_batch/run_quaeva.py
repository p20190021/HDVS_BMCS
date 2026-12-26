"""One development-only corrected sequential QuaEva workflow, not a campaign."""
import sys,time,secrets,json,hashlib,shutil
from pathlib import Path
from contextlib import ExitStack
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.chain import MeasuredChain,Profile
from experiments.instrumentation.observer import RPCObserver
from experiments.baselines.shared.runtime import compile_contracts
from experiments.baselines.tpv.run import Funding
from experiments.baselines.tpv.quaeva_crypto import program_hash,config_hash
from .quaeva_process import QuaEvaProcess

def run(resume=False):
    config={'N':6,'m':5,'n':10,'sigma':1,'smt':5000,'mtv':6666,'epoch':1,'seed':990101,'transport':'sequential individual ingress; one assessed encrypted cohort envelope per requester on IPFS','measurement':'DEVELOPMENT_ONLY'}
    identity={'campaign_id':'phase4_6B-development','run_id':'quaeva-controlled','trial_id':'quaeva-controlled-990101','paired_workload_id':'sensing-seed-990101','architecture':'QuaEva','experimental_path':'Sequential_IPFS_Controlled','observation_class':'DEVELOPMENT_ONLY','trial_kind':'development'}
    store=RunStore(ROOT/'results/development/phase4_6B',identity,config);rec=store.begin(resume=resume);assert rec is not None,'do not repeat completed execution'
    def timed(op,fn,**scope):
        with rec.context(**scope),rec.span(op):return fn()
    try:
        chain=MeasuredChain(Profile(),store.attempt,rec);cfg={**config,'chain':chain.w3.eth.chain_id,'directory':str(store.attempt.resolve()),'identity':rec.identity}
        with ExitStack() as stack,RPCObserver(chain):
            E,R,W,O=[stack.enter_context(QuaEvaProcess(role,cfg,rec)) for role in ('enclave','requester','publishers','reference')]
            setup={'chain':cfg['chain'],'epoch':1,'program':program_hash(),'configuration':config_hash(cfg),'nonce':secrets.token_bytes(32),'requester':R.public['address'],'requester_enc':R.public['encryption_key'],'enclave':E.public['address'],'enclave_enc':E.public['encryption_key'],'workers':W.public['workers'],'worker_keys':W.public['worker_keys']}
            rp=R.call('possession',c=setup);ep=E.call('possession',c=setup)
            previous=sorted(store.trial.glob('attempt-*/compiler/ACTIVE_COMPILER.json'))
            if previous:
                old=previous[-1].parent;meta=json.loads((old/'ACTIVE_COMPILER.json').read_text())
                assert all(hashlib.sha256((ROOT/'experiments/baselines'/p).read_text().encode()).hexdigest()==h for p,h in meta['source_hashes'].items()),'stale compiler source'
                shutil.copytree(old,store.attempt/'compiler')
                output=json.loads((old/'compiler_output.json').read_text())
                artifacts={name:{'abi':a['abi'],'bytecode':a['evm']['bytecode']['object'],'runtime':a['evm']['deployedBytecode']['object'],'source':source,'source_hashes':meta['source_hashes'],'compiler_input_sha256':meta['compiler_input_sha256']} for source,items in output['contracts'].items() for name,a in items.items() if a['evm']['bytecode']['object']}
            else:artifacts=compile_contracts(store.attempt/'compiler')
            with rec.context(stage='setup'):
                c=chain.deploy(artifacts['QuaEvaIPFSEvidence'],setup['program'],setup['configuration'],setup['nonce'],1,R.public['signing_key'],setup['requester_enc'],E.public['signing_key'],setup['enclave_enc'],setup['worker_keys'],rp,ep)
                setup['task']=c.address
                for who in setup['workers']:chain.send(Funding(chain.w3,who),value=10**17,label='fixture_wallet_funding')
                for actor in (E,R,W):actor.call('install',c=setup,rproof=rp,eproof=ep)
                expected=O.call('reference')
            endpoint='http://127.0.0.1:15001';submissions=[];submission_receipts=[];start=time.perf_counter_ns()
            for i,who in enumerate(setup['workers']):
                with rec.context(stage='Data_Submission',role='publisher',actor=who,worker_index=i):
                    packet=W.call('publish',index=i,endpoint=endpoint);submissions.append(packet)
                    raw=W.call('sign_submission',index=i,nonce=chain.w3.eth.get_transaction_count(who),gas=16777216,gas_price=chain.w3.eth.gas_price)
                    class SignedSubmission:
                        fn_name='worker_individual_submission'
                        def transact(self,args):return chain.w3.eth.send_raw_transaction(raw)
                    submission_receipts.append(chain.send(SignedSubmission(),who,label='publisher_evidence_transaction'))
            submission_end=time.perf_counter_ns();validation_start=time.perf_counter_ns();retrievals=[]
            for i in range(6):
                ref,commit,sig=timed('chain_fetch_publisher_reference',lambda i=i:c.functions.evidence(i).call(),stage='Data_Validation',worker_index=i,role='computing_node')
                assert (bytes(ref),bytes(commit),bytes(sig))==(submissions[i]['reference'],submissions[i]['commitment'],submissions[i]['signature'])
                with rec.context(stage='Data_Validation',worker_index=i,role='computing_node'):
                    retrievals.append(E.call('retrieve_one',index=i,record={'reference':bytes(ref),'commitment':bytes(commit),'signature':bytes(sig)},endpoint=endpoint))
            evaluated=E.call('evaluate_only');validation_end=time.perf_counter_ns()
            assert evaluated['acceptance']==expected['acceptance'] and evaluated['scores']==expected['scores'] and evaluated['evaluations']==1
            delivery_start=time.perf_counter_ns();delivery=E.call('deliver',endpoint=endpoint)
            with rec.context(stage='Data_Delivery',role='computing_node'):
                receipt=chain.send(c.functions.publishDelivery(delivery['reference'],delivery['signature']),label='delivery_reference_transaction')
            reference=timed('chain_fetch_delivery_reference',lambda:bytes(c.functions.deliveryCID().call()),stage='Data_Delivery',role='requester')
            assert reference==delivery['reference']
            result=R.call('receive',reference=reference,endpoint=endpoint);delivery_end=time.perf_counter_ns()
            assert result['acceptance']==expected['acceptance'] and result['scores']==expected['scores'] and result['original_hashes']==expected['original_hashes']
            checks=E.call('modified_ciphertext');assert checks['AEAD_rejects_modified_ciphertext']
            E.call('benchmarks');W.call('benchmarks')
            # Canonical actual receipts/calldata, not estimated transaction costs.
            for rr in submission_receipts+[receipt]:
                actual=chain.w3.eth.get_transaction_receipt(rr.transactionHash);tx=chain.w3.eth.get_transaction(rr.transactionHash)
                assert actual.gasUsed==rr.gasUsed and actual.status==1 and tx['to']==c.address
            result_record={'status':'PASS','scope':'QuaEva controlled transport only; HDVS aggregate runtime blocked, not replaced by the original HDVS path','actual_elapsed_ms':{'Data_Submission':(submission_end-start)/1e6,'Data_Validation':(validation_end-validation_start)/1e6,'Data_Delivery':(delivery_end-delivery_start)/1e6},'ingress_logical_retrievals':6,'sequential_indices':[x['index'] for x in retrievals],'ingress_bytes':sum(x['ciphertext_bytes'] for x in submissions),'delivery_envelope_bytes':delivery['bytes'],'egress_ciphertext_bytes':delivery['ciphertext_bytes'],'Algorithm1_evaluations':1,'numerical_outputs':evaluated,'original_recovery_hashes':result['original_hashes'],'independent_reference':expected,'checks':checks,'role_pids':{x.role:x.process.pid for x in (E,R,W,O)},'context':setup,'submission_transaction_hashes':[x.transactionHash.hex() for x in submission_receipts],'delivery_transaction_hash':receipt.transactionHash.hex(),'benchmarks':'one warmup plus ten per operation, separate from workflow; Algorithm1 microbenchmark reruns are not primary workflow evaluations'}
            dump(store.attempt/'execution.json',result_record)
        store.finish('SUCCESS');print(json.dumps({'status':'PASS','directory':str(store.attempt),'elapsed_ms':result_record['actual_elapsed_ms']}))
    except Exception as exc:
        dump(store.attempt/'failure.json',{'status':'FAILED','error_type':type(exc).__name__,'error':str(exc)});store.finish('FAILED');raise
if __name__=='__main__':run(resume='--resume' in sys.argv)
