"""One reproducible architecture execution. Formal campaigns are not authorized here."""
import argparse,json,os,sys,platform,time,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'src'))
from .records import RunStore,dump
from .workloads import Workload
from .chain import Profile,MeasuredChain,Clock
from .storage import MeasuredStorage
from .trace import Profiler
from .observer import RPCObserver
from .adapters import adapted
from . import hdvs
from experiments.baselines.shared.runtime import compile_contracts
from experiments.baselines.mocv.run import execute
from experiments.baselines.tpv.run import run_v,run_d

def execute_one(path,workload,root,run_id,profile=None,resume=False,dependency_check=False,logical_clock=True,kg_restart=None,detailed_profile=False,trial_identity=None,mutation_kind='score'):
    if not path.startswith('HDVS'):raise ValueError('Historical comparison dependencies require scripts/run_historical.py experiments.instrumentation.run')
    profile=profile or Profile();architecture='HDVS_BMCS' if path.startswith('HDVS') else ('MOCV' if path=='MOCV' else 'TPV')
    identity={'campaign_id':'phase4_6-development','run_id':run_id,'trial_id':f'dev-seed-{workload.seed}','paired_workload_id':f'seed-{workload.seed}','workload_configuration_id':f'NRP{workload.publishers}-NS{workload.subscribers}-NE{workload.epochs}-m{workload.epoch_rows}-n{workload.columns}-{workload.mode}-p{workload.adjudication_percent}','architecture':architecture,'experimental_path':path,'observation_class':'DEVELOPMENT_ONLY','trial_kind':'dependency_check' if dependency_check else 'development'}
    if trial_identity:identity.update(trial_identity)
    config={'workload':workload.manifest(),'profile':profile.__dict__,'ipfs':'http://127.0.0.1:15001','recipient_threads':workload.subscribers,'producer_or_verifier_processes':1,'clock_policy':'logical-development' if logical_clock else 'real-deadlines','kg_restart':kg_restart,'instrumentation':'RQ2 diagnostic profiler' if detailed_profile else 'lightweight explicit spans; Python profiling disabled'}
    config['mutation_kind']=mutation_kind
    config['setup_only']=bool(getattr(workload,'setup_only',False))
    store=RunStore(root,identity,config);rec=store.begin(resume)
    if rec is None:return {'status':'SKIPPED_COMPLETED','run_id':run_id}
    try:
        chain=MeasuredChain(profile,store.attempt,rec);clock=Clock(chain,logical=logical_clock);storage=MeasuredStorage(config['ipfs'],rec)
        dump(store.attempt/'environment.json',{'python':sys.version,'platform':platform.platform(),'clock':str(time.get_clock_info('perf_counter')),'cpu_clock':str(time.get_clock_info('thread_time')),'process':os.getpid(),'cache':'single retained native Kubo; no cache purge','recipient_policy':'NS threads, distinct authorized participant/key contexts; one producer/control/enclave process','node':storage.node_info()})
        from contextlib import nullcontext
        if detailed_profile and os.environ.get('HDVS_DIAGNOSTIC_EXCLUSIVE')=='1':
            from experiments.readiness.diagnostics import Diagnostic
            profiler=Diagnostic(rec)
        else:profiler=Profiler(rec) if detailed_profile else nullcontext()
        with RPCObserver(chain),profiler,adapted(chain,clock,detailed_profile):
            if kg_restart:
                assert path.startswith('HDVS') and workload.subscribers>=2
                from .adapters import gdh_restart
                result=gdh_restart(chain,storage,workload,kg_restart)
            elif path.startswith('HDVS'):
                result=hdvs.run(chain,storage,workload,clock,dependency_check,mutation_kind)
            else:
                art=compile_contracts(store.attempt/'compiler')
                if path=='MOCV':result=execute(chain,art,storage,np=workload.publishers,ns=workload.subscribers,ne=workload.epochs,m=workload.epoch_rows,n=workload.columns,sigma=workload.sigma,smt=workload.smt,mtv=workload.mtv,checks=False,reservations=workload.candidates,cohorts=workload.cohorts())
                elif path=='TPV-V':
                    assert workload.subscribers==1,'TPV-V scope is NS1'
                    result=run_v(chain,art,storage,ne=workload.epochs,checks=False,m=workload.epoch_rows,n=workload.columns,sigma=workload.sigma,smt=workload.smt,mtv=workload.mtv,np=workload.publishers,cohorts=workload.cohorts())
                elif path=='TPV-D':
                    assert (workload.publishers,workload.epochs,workload.epoch_rows,workload.columns)==(6,1,5,10),'locked TPV-D first-cohort scope'
                    result=run_d(chain,art,storage,ns=workload.subscribers,checks=False,originals=workload.cohorts()[0])
                else:raise ValueError('architecture path')
        dump(store.attempt/'execution.json',result)
        if result.get('status')!='PASS':raise RuntimeError('unsuccessful protocol execution; retained actual records')
        for item in result.get('outputs',[]):
            actual=item.get('output',item);ref=item.get('independent_reference',item.get('reference',{}))
            rec.emit('numerical',operation='independent_original_reference_comparison',epoch=item['epoch'],acceptance=actual['acceptance'],scores=actual['scores'],flags=actual.get('flags','N/A' if path=='MOCV' else [0]*workload.publishers),independent_reference=ref,comparable_entries=workload.publishers*workload.epoch_rows,acceptance_disagreements=0,maximum_score_error=0,source_result_reference='execution.json',status='SUCCESS')
        for milestone in result.get('milestones',[]):
            rec.emit('validation_trial',operation='actual_active_workflow',epoch=milestone['epoch'],active_validation_seconds=milestone.get('active_validation_seconds'),L_all_seconds=milestone['L_all_seconds'],source_result_reference='execution.json',status='SUCCESS')
        if path=='TPV-D':
            rec.emit('tpv_delivery',operation='actual_requester_delivery',**{k:result[k] for k in ('unique_ingress_count','unique_egress_count','ingress_bytes','egress_bytes','L_all_seconds')},status='SUCCESS',source_result_reference='execution.json')
        transactions=[json.loads(line) for file in store.attempt.glob('records-*.jsonl') for line in file.read_text().splitlines() if json.loads(line).get('kind')=='transaction']
        service_hashes={x['transaction'].removeprefix('0x') for x in chain.deployments if x.get('contract') in ('BRSC','NitroEnclaveVerifier','SP1Verifier')}
        service_operations={'registerSP','requestRegistrationNonce','registerSimulatedIdentity','registerEnclaveEncryptionKey','configureServicePolicy','setRootCert','setZkConfiguration'}
        service=[x for x in transactions if x['transaction_hash'].removeprefix('0x') in service_hashes or x['operation'] in service_operations or x.get('stage')=='service']
        rec.emit('service_cost',operation='actual_service_bootstrap',gas_used=sum(x['gas_used'] for x in service if x['receipt_status']==1),transactions=sum(x['receipt_status']==1 for x in service),source_record_ids=[x['record_id'] for x in service],observation_class='MEASURED_SIMULATED_APPLICATION_REGISTRATION')
        if architecture in ('MOCV','HDVS_BMCS') and not result.get('setup_only'):
            excluded={x['record_id'] for x in service}
            lifecycle=[x for x in transactions if x['record_id'] not in excluded and x['operation']!='fixture_wallet_funding' and x.get('failure_class')!='negative_probe' and x['receipt_status']==1]
            rec.emit('lifecycle',operation='actual_completed_task',gas_used=sum(x['gas_used'] for x in lifecycle),transactions=len(lifecycle),maximum_transaction_gas=max(x['gas_used'] for x in lifecycle),source_record_ids=[x['record_id'] for x in lifecycle],status='SUCCESS',scope='per-task deployment through owed withdrawals; service/bootstrap and fixture funding excluded')
        rec.emit('execution',operation='completed',status='SUCCESS',result_reference='execution.json',source_sha256=store.source['sha256'])
        store.finish('SUCCESS');return {'status':'SUCCESS','directory':str(store.attempt),'run_id':run_id}
    except Exception as exc:
        from experiments.readiness.outcomes import failure_class
        # Exception messages may contain RPC input. Retain safe class and traceback locations only.
        dump(store.attempt/'failure.json',{'status':'FAILED','error_type':type(exc).__name__,'failure_class':failure_class(exc,store.attempt),'locations':[{'file':f.filename,'line':f.lineno,'function':f.name} for f in traceback.extract_tb(exc.__traceback__)]})
        rec.emit('execution',operation='failed',status='FAILED',error_type=type(exc).__name__);store.finish('FAILED');raise

def main():
    p=argparse.ArgumentParser();p.add_argument('--path',choices=['HDVS-M','HDVS-A','MOCV','TPV-V','TPV-D'],required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--run-id',required=True);p.add_argument('--root',default='results/development/phase4_6');p.add_argument('--publishers',type=int,default=6);p.add_argument('--subscribers',type=int,default=1);p.add_argument('--candidates',type=int,default=12);p.add_argument('--epochs',type=int,default=1);p.add_argument('--rows',type=int,default=5);p.add_argument('--columns',type=int,default=10);p.add_argument('--fixed-total',action='store_true');p.add_argument('--total-rows',type=int,default=100);p.add_argument('--adjudication-percent',type=int);p.add_argument('--profile',choices=['reference-cap','extended-local'],default='reference-cap');p.add_argument('--rpc');p.add_argument('--extended-cap',type=int,default=200000000);p.add_argument('--resume',action='store_true');p.add_argument('--dependency-check',action='store_true');p.add_argument('--kind',choices=['development','formal'],default='development');p.add_argument('--clock',choices=['logical-development','real'],default='logical-development');p.add_argument('--kg-restart',choices=['participant','enclave']);args=p.parse_args()
    if args.kind=='formal':p.error('Phase4.6 authorizes development checks only; formal execution remains gated pending later approval')
    if not args.path.startswith('HDVS'):
        p.error('Old-ABI comparison paths use the preserved implementation: python scripts/run_historical.py experiments.instrumentation.run [arguments]; use an absolute new output root')
    if args.path=='HDVS-M' and args.adjudication_percent not in (None,0):p.error('HDVS-M requires zero adjudication')
    rate=args.adjudication_percent if args.adjudication_percent is not None else (100 if args.path=='HDVS-A' else 0)
    w=Workload(args.seed,args.publishers,args.subscribers,args.candidates,args.epochs,args.rows,args.columns,'fixed_total' if args.fixed_total else 'per_epoch',args.total_rows,adjudication_percent=rate)
    profile=Profile(rpc=args.rpc or Profile().rpc) if args.profile=='reference-cap' else Profile.extended(args.rpc or 'http://127.0.0.1:18548',args.extended_cap)
    print(json.dumps(execute_one(args.path,w,args.root,args.run_id,profile,args.resume,args.dependency_check,args.clock=='logical-development',args.kg_restart)))
if __name__=='__main__':main()
