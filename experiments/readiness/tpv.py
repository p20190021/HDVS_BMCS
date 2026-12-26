"""Selected TPV-D: one primary cohort, sequential ingress, asynchronous recipient deliveries."""
import sys,json,time,secrets,hashlib,subprocess,threading
from pathlib import Path
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.chain import MeasuredChain,Profile
from experiments.instrumentation.observer import RPCObserver
from experiments.baselines.tpv.run import Funding
from experiments.baselines.tpv.quaeva_crypto import program_hash
from .tpv_role import multi_configuration,recipient_context
from .tpv_process import TPVProcess

def compile_contract(folder):
    folder.mkdir(parents=True,exist_ok=True)
    sources={'readiness/TPVDelivery.sol':{'content':(ROOT/'experiments/readiness/TPVDelivery.sol').read_text()},'baselines/tpv/contracts/QuaEvaEvidence.sol':{'content':(ROOT/'experiments/baselines/tpv/contracts/QuaEvaEvidence.sol').read_text()}}
    inp={'language':'Solidity','sources':sources,'settings':{'optimizer':{'enabled':True,'runs':200},'viaIR':True,'evmVersion':'shanghai','outputSelection':{'*':{'*':['abi','evm.bytecode.object','evm.deployedBytecode.object']}}}}
    raw=json.dumps(inp);(folder/'compiler_input.json').write_text(raw)
    reply=subprocess.run([__import__('reproduction.runtime',fromlist=['solc']).solc(),'--standard-json'],input=raw,text=True,capture_output=True,check=True);out=json.loads(reply.stdout[reply.stdout.index('{'):]);dump(folder/'compiler_output.json',out)
    errors=[e['formattedMessage'] for e in out.get('errors',[]) if e['severity']=='error'];assert not errors,errors
    a=out['contracts']['readiness/TPVDelivery.sol']['TPVDelivery'];hashes={'../readiness/TPVDelivery.sol':hashlib.sha256(sources['readiness/TPVDelivery.sol']['content'].encode()).hexdigest(),'tpv/contracts/QuaEvaEvidence.sol':hashlib.sha256(sources['baselines/tpv/contracts/QuaEvaEvidence.sol']['content'].encode()).hexdigest()}
    return {'abi':a['abi'],'bytecode':a['evm']['bytecode']['object'],'runtime':a['evm']['deployedBytecode']['object'],'source':'../readiness/TPVDelivery.sol','source_hashes':hashes,'compiler_input_sha256':hashlib.sha256(raw.encode()).hexdigest()}

def run(output,N=6,NS=1,seed=990171,m=5,n=10,resume=False,identity=None):
    assert N in (6,12,18,24,30) and 1<=NS<=5
    config={'N':N,'NS':NS,'epoch':1,'m':m,'n':n,'sigma':1,'smt':5000,'mtv':6666,'seed':seed,'mechanism':'TPV-D-HPKE-SEQUENTIAL-IPFS-v0.9','profile':{'name':'reference-cap'},'profiling':'lightweight explicit spans; no Python profiler','authority_sha256':hashlib.sha256((ROOT/'config/public_profile.json').read_bytes()).hexdigest()}
    ident=identity or {'campaign_id':'phase4_7-development','run_id':Path(output).name,'trial_id':Path(output).name,'paired_workload_id':'sensing-seed-'+str(seed),'architecture':'TPV-D','experimental_path':'Sequential_HPKE_IPFS_Multi','observation_class':'DEVELOPMENT_ONLY','trial_kind':'readiness'}
    store=RunStore(Path(output).parent,ident,config);rec=store.begin(resume=resume)
    if rec is None:return {'status':'SKIPPED_COMPLETED'}
    try:
        chain=MeasuredChain(Profile(),store.attempt,rec);cfg={**config,'chain':chain.w3.eth.chain_id,'directory':str(store.attempt),'identity':rec.identity}
        def timed(name,fn,**scope):
            with rec.context(**scope),rec.span(name):return fn()
        with ExitStack() as stack,RPCObserver(chain):
            E=stack.enter_context(TPVProcess('enclave',cfg,rec));W=stack.enter_context(TPVProcess('publishers',cfg,rec));O=stack.enter_context(TPVProcess('reference',cfg,rec));requesters=[stack.enter_context(TPVProcess('requester',cfg,rec)) for j in range(NS)]
            setup={'chain':cfg['chain'],'epoch':1,'program':program_hash(),'nonce':secrets.token_bytes(32),'requester':requesters[0].public['address'],'requester_enc':requesters[0].public['encryption_key'],'enclave':E.public['address'],'enclave_enc':E.public['encryption_key'],'workers':W.public['workers'],'worker_keys':W.public['worker_keys'],'recipients':[r.public['address'] for r in requesters],'recipient_encs':[r.public['encryption_key'] for r in requesters]}
            setup['configuration']=multi_configuration(cfg,setup);contexts=[recipient_context(setup,j) for j in range(NS)]
            rp=[r.call('possession',c=c) for r,c in zip(requesters,contexts)];ep=[E.call('possession',c=c) for c in contexts]
            art=compile_contract(store.attempt/'compiler')
            with rec.context(stage='setup'):
                c=chain.deploy(art,setup['program'],setup['configuration'],setup['nonce'],1,[r.public['signing_key'] for r in requesters],setup['recipient_encs'],E.public['signing_key'],setup['enclave_enc'],setup['worker_keys'],rp,ep)
                setup['task']=c.address;contexts=[recipient_context(setup,j) for j in range(NS)]
                for who in setup['workers']:chain.send(Funding(chain.w3,who),value=10**17,label='fixture_wallet_funding')
                for actor in (E,W):actor.call('install',c=setup,rproof=rp[0],eproof=ep[0])
                for j,r in enumerate(requesters):r.call('install',c=contexts[j],rproof=rp[j],eproof=ep[j])
                expected=O.call('reference')
            endpoint='http://127.0.0.1:15001';start=time.perf_counter_ns();packets=[]
            for i,who in enumerate(setup['workers']):
                with rec.context(stage='Data_Submission',role='publisher',actor=who,worker_index=i):
                    packets.append(W.call('publish',index=i,endpoint=endpoint))
                    raw=W.call('sign_submission',index=i,nonce=chain.w3.eth.get_transaction_count(who),gas=16777216,gas_price=chain.w3.eth.gas_price)
                    class Signed:
                        fn_name='publisher_evidence_transaction'
                        def transact(self,args):return chain.w3.eth.send_raw_transaction(raw)
                    chain.send(Signed(),who,label='publisher_evidence_transaction')
            committed=time.perf_counter_ns();ingress=[]
            for i in range(N):
                ref,hc,sig=timed('chain_fetch_publisher_reference',lambda i=i:c.functions.evidence(i).call(),stage='Data_Validation',worker_index=i)
                assert (bytes(ref),bytes(hc),bytes(sig))==(packets[i]['reference'],packets[i]['commitment'],packets[i]['signature'])
                ingress.append(E.call('retrieve_one',index=i,record={'reference':bytes(ref),'commitment':bytes(hc),'signature':bytes(sig)},endpoint=endpoint))
            primary=E.call('evaluate_only');validated=time.perf_counter_ns();assert primary['acceptance']==expected['acceptance'] and primary['scores']==expected['scores']
            ledger_lock=threading.Lock()
            def deliver(j):
                r=requesters[j];delivery_start=time.perf_counter_ns()
                # One existing enclave process; subsequent recipient preparation overlaps earlier retrieval.
                packet=E.call('deliver_multi',index=j,endpoint=endpoint)
                with ledger_lock,rec.context(stage='Data_Delivery',requester_index=j,actor=r.public['address']):chain.send(c.functions.publishDelivery(j,packet['reference'],packet['signature']),label='delivery_reference_transaction')
                ref=timed('chain_fetch_delivery_reference',lambda:bytes(c.functions.delivery(j).call()),stage='Data_Delivery',requester_index=j,actor=r.public['address'])
                result=r.call('receive',reference=ref,endpoint=endpoint);done=time.perf_counter_ns()
                assert result['original_hashes']==expected['original_hashes'] and result['acceptance']==expected['acceptance'] and result['scores']==expected['scores']
                rec.emit('milestone',operation='requester_initial_use_complete',actor=r.public['address'],requester_index=j,completed_at_ns=done)
                return {'requester':j,'actor':r.public['address'],'delivery_start_ns':delivery_start,'use_complete_ns':done,'CID':ref,'envelope_bytes':packet['bytes'],'ciphertext_bytes':packet['ciphertext_bytes'],'original_hashes':result['original_hashes']}
            with ThreadPoolExecutor(max_workers=NS) as pool:deliveries=list(pool.map(deliver,range(NS)))
            all_done=max(r['use_complete_ns'] for r in deliveries);assert E.call('status')['primary_evaluations']==1
            data={'status':'PASS','N':N,'NS':NS,'dataset_seed':seed,'mechanism':config['mechanism'],'t_ready_ns':start,'t_commit_ns':committed,'primary_validation_complete_ns':validated,'all_use_complete_ns':all_done,'submission_seconds':(committed-start)/1e9,'all_utilization_seconds':(all_done-committed)/1e9,'L_all_seconds':(all_done-start)/1e9,'deliveries':deliveries,'primary_evaluations':1,'ingress_retrieval_order':[r['index'] for r in ingress],'publisher_encryptions':N,'enclave_ingress_decryptions':N,'enclave_recipient_encryptions':N*NS,'recipient_decryptions':N*NS,'ingress_files':N,'delivery_files':NS,'publisher_transactions':N,'delivery_transactions':NS,'numerical_outputs':primary,'independent_reference':expected,'simulated_enclave':True,'limitations':'Controlled multi-requester extension; one primary enclave worker, independent recipient pipelines; local chain/Kubo, not Internet/hardware measurements'}
            dump(store.attempt/'execution.json',data)
        store.finish('SUCCESS');return {'status':'PASS','directory':str(store.attempt),'N':N,'NS':NS}
    except Exception as exc:
        dump(store.attempt/'failure.json',{'status':'FAILED','error_type':type(exc).__name__,'error':str(exc)});store.finish('FAILED');raise
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--publishers',type=int,default=6);p.add_argument('--requesters',type=int,default=1);p.add_argument('--seed',type=int,default=990171);p.add_argument('--output',required=True);p.add_argument('--resume',action='store_true');a=p.parse_args();print(json.dumps(run(a.output,a.publishers,a.requesters,a.seed,resume=a.resume)))
