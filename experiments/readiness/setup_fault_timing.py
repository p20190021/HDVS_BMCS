"""Opt-in, one-scenario timing only; never records arguments, exponents or keys.

Production methods run unchanged. Exclusive local/transport buckets exclude
profiler callback time. Inclusive relay/request spans are explicitly nonadditive.
The worker entry imports the unchanged Worker/main; its wire protocol is intact.
"""
import ast,contextlib,inspect,json,os,subprocess,sys,threading,time,collections
from pathlib import Path

PROBE=None
PHASES=('rejected_setup','dispute','fresh_setup')
WORKER_OPS={'identity','task_context','task_dh_public','task_gdh_accept','task_gdh_status','verify_key_dispute','status','service_identity_registration','encryption_key_registration'}

class Probe:
    def __init__(self,folder,worker=False):
        self.folder=Path(folder);self.worker=worker;self.phase='bootstrap';self.request=None;self.key=('bootstrap','driver_control');self.stack={};self.totals=collections.defaultdict(lambda:[0,0]);self.spans=[];self.phases=[];self.calls=collections.Counter();self.algo_seen=set();self.thread=threading.get_ident()
        import enclave.worker
        tree=ast.parse(Path(enclave.worker.__file__).read_text());fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='verify_key_dispute')
        self.math_start=next(n.lineno for n in ast.walk(fn) if isinstance(n,ast.If) and isinstance(n.test,ast.Compare) and isinstance(n.test.left,ast.Name) and n.test.left.id=='exponent')
        self.math_stop=next(n.lineno for n in ast.walk(fn) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='body' for t in n.targets))
    def charge(self):
        now=time.perf_counter_ns();cpu=time.thread_time_ns();values=self.totals[self.key];values[0]+=max(0,now-self.last);values[1]+=max(0,cpu-self.cpu)
    def reset(self):self.last=time.perf_counter_ns();self.cpu=time.thread_time_ns()
    def classify(self,frame,parent):
        module=frame.f_globals.get('__name__','');name=frame.f_code.co_name
        if module==__name__ or module.startswith(('experiments.instrumentation.records','experiments.instrumentation.observer')):return 'measurement_overhead'
        if not self.worker and module=='enclave.process' and name=='call':return 'IPC_relay_inclusive'
        if parent in ('IPC_relay_inclusive','RPC_communication','IPFS_communication','transaction_wait'):return parent
        if module=='web3.eth.eth' and name=='wait_for_transaction_receipt':return 'transaction_wait'
        if module=='web3.manager' and name=='request_blocking':return 'RPC_communication'
        if module=='experiments.instrumentation.storage' and name in ('get','put'):return 'IPFS_communication'
        if module=='crypto.key_dispute' and name=='seal_exponent':return 'challenger_HPKE_encryption'
        if self.worker and self.request=='verify_key_dispute':
            if module=='crypto.key_dispute' and name=='open_exponent':return 'enclave_HPKE_decryption'
            if module=='crypto.codec' and name=='sign_digest':return 'enclave_result_signing'
        if module=='crypto.task_gdh' and name in ('public','build_information','accept_information'):return 'GDH_setup_local'
        if module=='protocol.key_setup':
            if self.phase in ('rejected_setup','fresh_setup'):return 'GDH_setup_local'
            if name=='participant_key_challenge':return 'challenger_context_local'
            if name=='process_setup_challenges':return 'SP_event_processing_local'
            if name=='resolve_from_registered_information':return 'SP_result_context_authentication_local'
        if not self.worker and module=='enclave.process' and name=='_sync_task':return 'SP_context_relay_preparation_local'
        if self.worker and module=='enclave.worker' and name in WORKER_OPS:return 'enclave_context_local'
        return parent
    def worker_phase(self,frame):
        name=frame.f_code.co_name
        if name=='verify_key_dispute':return 'dispute'
        context=frame.f_locals.get('context')
        if isinstance(context,dict):
            if context.get('pending'):return 'dispute'
            return 'fresh_setup' if context.get('attempt',0)>1 else 'rejected_setup'
        attempt=frame.f_locals.get('attempt');obj=frame.f_locals.get('self');task=frame.f_locals.get('task')
        if attempt is None and obj is not None and task:attempt=getattr(obj,'task_views',{}).get(task,{}).get('attempt')
        return ('fresh_setup' if attempt>1 else 'rejected_setup') if isinstance(attempt,int) else 'bootstrap'
    def profile(self,frame,event,arg):
        if threading.get_ident()!=self.thread:return
        self.charge();module=frame.f_globals.get('__name__','');name=frame.f_code.co_name;fid=id(frame)
        if event=='call':
            saved=(self.key,self.phase,self.request);parent=self.key[1]
            root=self.worker and module=='enclave.worker' and name in WORKER_OPS
            if root:self.phase=self.worker_phase(frame);self.request=name
            component=self.classify(frame,parent);self.key=(self.phase,component)
            label=None
            if root:label='worker_request:'+name
            elif not self.worker and module=='enclave.process' and name=='call':label='IPC:'+str(frame.f_locals.get('op'))
            elif module=='web3.manager' and name=='request_blocking' and parent not in ('transaction_wait','RPC_communication'):label='RPC'
            elif module=='web3.eth.eth' and name=='wait_for_transaction_receipt':label='transaction_wait'
            elif module=='experiments.instrumentation.storage' and name in ('get','put') and parent!='IPFS_communication':label='IPFS:'+name
            elif component in ('challenger_HPKE_encryption','enclave_HPKE_decryption','enclave_result_signing') and component!=parent:label=component
            if label:self.calls[(self.phase,label)]+=1
            self.stack[fid]=(saved,self.phase,label,time.perf_counter_ns(),time.thread_time_ns())
        elif event=='return' and fid in self.stack:
            saved,phase,label,start,cpu=self.stack.pop(fid)
            if label:self.spans.append({'phase':phase,'operation':label,'start_ns':start,'end_ns':time.perf_counter_ns(),'cpu_thread_ns':max(0,time.thread_time_ns()-cpu),'inclusive':True,'additive':False})
            if self.worker:self.key,self.phase,self.request=saved
            else:self.key=(self.phase,saved[0][1])
            self.algo_seen.discard(fid)
        self.reset()
    def trace(self,frame,event,arg):
        if frame.f_globals.get('__name__')!='enclave.worker' or frame.f_code.co_name!='verify_key_dispute':return None
        if event=='line':
            self.charge();active=self.math_start<=frame.f_lineno<self.math_stop
            self.key=(self.phase,'enclave_Algorithm2_core' if active else 'enclave_context_local')
            if active and id(frame) not in self.algo_seen:self.calls[(self.phase,'enclave_Algorithm2_core')]+=1;self.algo_seen.add(id(frame))
            self.reset()
        return self.trace
    def __enter__(self):
        self.old_profile=sys.getprofile();self.old_trace=sys.gettrace();self.reset();sys.setprofile(self.profile);sys.settrace(self.trace);return self
    def __exit__(self,*args):
        sys.setprofile(self.old_profile);sys.settrace(self.old_trace);self.charge()
        data={'pid':os.getpid(),'process_role':'enclave' if self.worker else 'host','clock':'perf_counter_ns; shared local-machine monotonic origin','cpu_semantics':'thread_time_ns diagnostic; may be quantized','secret_values_recorded':False,'exclusive':[{'phase':p,'component':c,'active_local_wall_ns':v[0],'cpu_thread_ns':v[1]} for (p,c),v in sorted(self.totals.items()) if p in PHASES],'spans':[r for r in self.spans if r['phase'] in PHASES],'calls':[{'phase':p,'operation':c,'count':n} for (p,c),n in self.calls.items() if p in PHASES],'phases':self.phases,'Algorithm2_boundary':'Exponent/public consistency, pairwise/group reconstruction and committed-master comparison; HPKE, context validation and result signing separate.','Algorithm2_source_lines':[self.math_start,self.math_stop-1]}
        (self.folder/('setup_fault_timing-'+str(os.getpid())+'.json')).write_text(json.dumps(data,indent=2)+'\n')

@contextlib.contextmanager
def phase(name,rec):
    if PROBE is None:yield;return
    p=PROBE;previous=p.phase;p.charge();p.phase=name;p.key=(name,'driver_control');p.reset();start=time.perf_counter_ns()
    try:
        with rec.context(stage='formation' if name!='dispute' else 'setup_dispute',diagnostic_phase=name):yield
    finally:
        end=time.perf_counter_ns();p.charge();p.phases.append({'phase':name,'start_ns':start,'end_ns':end,'elapsed_ns':end-start});p.phase=previous;p.key=(previous,'driver_control');p.reset()

@contextlib.contextmanager
def capture(folder):
    global PROBE
    original=subprocess.Popen;root=Path(__file__).resolve().parents[2]
    def launch(args,*a,**kw):
        if isinstance(args,(list,tuple)) and 'enclave.worker' in args:
            i=args.index('enclave.worker');assert args[i-1]=='-m'
            code="import sys;sys.path[:0]="+repr([str(root),str(root/'src')])+";from experiments.readiness.setup_fault_timing import worker_bootstrap;worker_bootstrap()"
            args=[*args[:i-1],'-c',code,*args[i+1:]]
        return original(args,*a,**kw)
    subprocess.Popen=launch;PROBE=Probe(folder)
    try:
        with PROBE:yield
    finally:subprocess.Popen=original;PROBE=None

def worker_bootstrap():
    import enclave.worker
    with Probe(os.environ['HDVS_SCENARIO_ATTEMPT'],worker=True):enclave.worker.main()
