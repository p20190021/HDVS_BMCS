"""RQ2-only exclusive thread-CPU accounting over unchanged production calls.

Each CPU tick belongs to at most one actor/category/component. RPC, IPFS and
IPC ancestors suppress charging; profiler callback CPU is excluded. Group-loop
line boundaries separate shared pair work from TMK/EMK work without replaying it.
"""
import sys,threading,time,os,atexit,collections,ast,inspect
from experiments.instrumentation.records import CURRENT

class Diagnostic:
    def __init__(self,records):
        self.records=records;self.local=threading.local();self.totals=collections.defaultdict(int);self.walls=collections.defaultdict(int);self.calls=collections.Counter();self.lock=threading.Lock();self.groups={};self.closed=False
        import crypto.task_gdh
        tree=ast.parse(inspect.getsource(crypto.task_gdh));self.lines={}
        for name in ('build_information','accept_information'):
            fn=next(f for f in ast.walk(tree) if isinstance(f,ast.FunctionDef) and f.name==name)
            loop=next(f for f in ast.walk(fn) if isinstance(f,ast.For) and isinstance(f.target,ast.Tuple) and getattr(f.target.elts[0],'id',None)=='group')
            self.lines[name]=(loop.lineno,loop.body[0].lineno)
    def policy(self,frame):
        chain=[];f=frame
        while f:
            module=f.f_globals.get('__name__','');name=f.f_code.co_name
            if module.startswith(('web3.','requests.','urllib3.','http.','experiments.instrumentation.storage','experiments.instrumentation.observer','experiments.baselines.tpv.process','enclave.process')) or module=='protocol.storage':return None
            if module=='validation.relation' or module=='protocol.claim':return None
            chain.append((f,module,name));f=f.f_back
        root=None;kind=None;task_root=None
        for f,module,name in chain:
            if module=='crypto.task_gdh' and name in ('public','build_information','accept_information') and task_root is None:task_root=f
            if module=='crypto.task_gdh' and name in ('public','build_information','accept_information') or module=='protocol.key_setup':root=f;kind='GDH'
            if module=='protocol.evidence_workflow' and name in ('prepare_report','generate_report','prepare_subscriber','subscriber_matrices','open_cohort','publish_aggregate') or module=='crypto.mask' and name=='recover':root=f;kind='evidence'
        if task_root is not None:root=task_root;kind='GDH'
        if root is None:return None
        scope=CURRENT.get();obj=root.f_locals.get('participant',root.f_locals.get('self'));actor=getattr(obj,'address',None) or scope.get('actor');setup=root.f_locals.get('setup');role=scope.get('role','enclave' if os.environ.get('HDVS_INSTRUMENT_WORKER')=='1' else 'host');gc=False
        if kind=='GDH' and scope.get('stage') not in ('formation','task_dh_public','task_gdh_accept'):return None
        if setup is not None and actor:
            role='subscriber' if actor in setup.subscribers else ('publisher' if actor in setup.publishers else 'enclave');gc=actor==setup.controller
        if root.f_code.co_name=='open_cohort':role='enclave'
        if kind=='GDH':
            group=self.groups.get(id(root));category='common' if group is None else ('TMK' if group==0 else 'EMK');component=root.f_code.co_name
        else:
            category='evidence';name=root.f_code.co_name
            component={'prepare_report':'key_mask_preparation','prepare_subscriber':'key_mask_preparation','generate_report':'report_construction','subscriber_matrices':'subscriber_context_and_evidence','open_cohort':'enclave_authentication_and_evidence','publish_aggregate':'SP_authentication_and_aggregation','recover':'original_reconstruction'}[name]
            if name in ('generate_report','prepare_report'):role='publisher'
            if name in ('subscriber_matrices','prepare_subscriber','recover'):role='subscriber'
            if name=='publish_aggregate':role='SP'
            for f,m,n in chain:
                if m=='crypto.mask' and n=='transform':component='transformation';break
                if m=='crypto.mask' and n=='mask_matrix':component='key_mask_preparation';break
                if m=='Crypto.Cipher._mode_gcm' and n in ('encrypt_and_digest','decrypt_and_verify','encrypt','decrypt'):component='AES_GCM_primitive';break
                if m=='crypto.codec' and n=='sign_digest':
                    if role!='publisher':return None
                    component='publisher_signature';break
                if m=='crypto.codec' and n=='verify_digest':component='authentication';break
                if m=='crypto.codec' and n in ('abi','canonical_decode'):component='encoding_decoding';break
                if m=='crypto.reports' and n=='plaintext_hash':component='commitment';break
                if m=='protocol.evidence' and n in ('encode_aggregate','extract_aggregate','cid_for'):component=n;break
                if m=='crypto.nonce':component='nonce_management';break
        return (kind,str(actor or role),role,gc,category,component,scope.get('epoch'))
    def tick(self):
        now=time.thread_time_ns();wall=time.perf_counter_ns();previous=getattr(self.local,'last',None);key=getattr(self.local,'key',None)
        if previous is not None and key is not None:
            with self.lock:
                self.totals[key]+=max(0,now-previous);self.walls[key]+=max(0,wall-self.local.last_wall)
    def profile(self,frame,event,arg):
        if self.closed:return
        self.tick()
        if event=='call':
            self.local.key=self.policy(frame)
            module=frame.f_globals.get('__name__','');name=frame.f_code.co_name
            if self.local.key is not None and (module=='crypto.task_gdh' and name in ('public','build_information','accept_information') or module=='crypto.reports' and name in ('encrypt_report','decrypt_report','decrypt_payload') or module=='Crypto.Cipher._mode_gcm' and name in ('encrypt_and_digest','decrypt_and_verify')):
                self.calls[(self.local.key,module+'.'+name)]+=1
        elif event=='return':self.local.key=self.policy(frame.f_back) if frame.f_back else None
        self.local.last=time.thread_time_ns();self.local.last_wall=time.perf_counter_ns()
    def trace(self,frame,event,arg):
        if frame.f_globals.get('__name__')!='crypto.task_gdh' or frame.f_code.co_name not in self.lines:return None
        if event=='line':
            loop,body=self.lines[frame.f_code.co_name]
            if frame.f_lineno in (loop,body):
                self.tick()
                if frame.f_lineno==loop:self.groups.pop(id(frame),None)
                elif type(frame.f_locals.get('group'))==int:
                    owner=frame.f_locals['self'].address
                    if frame.f_code.co_name=='build_information' or owner.lower() in [p.lower() for p in frame.f_locals.get('members',())]:self.groups[id(frame)]=frame.f_locals['group']
                    else:self.groups.pop(id(frame),None)
                self.local.key=self.policy(frame);self.local.last=time.thread_time_ns();self.local.last_wall=time.perf_counter_ns()
        if event=='return':self.groups.pop(id(frame),None)
        return self.trace
    def __enter__(self):
        self.old=sys.getprofile();self.old_threads=threading.getprofile();self.old_trace=sys.gettrace();self.old_thread_trace=threading.gettrace()
        sys.setprofile(self.profile);threading.setprofile(self.profile);sys.settrace(self.trace);threading.settrace(self.trace)
        atexit.register(self.flush);return self
    def flush(self):
        if self.closed:return
        self.closed=True
        for (kind,actor,role,gc,category,component,epoch),cpu in self.totals.items():
            key=(kind,actor,role,gc,category,component,epoch)
            self.records.emit('exclusive_cpu',operation=component,measurement_family=kind,actor=actor,role=role,group_controller=gc,category=category,epoch=epoch,cpu_thread_ns=cpu,active_local_wall_ns=self.walls[key],status='SUCCESS',timing_policy='exclusive per-thread active local wall and diagnostic thread CPU; callback intervals and RPC/IPFS/IPC ancestors excluded; no parent/child double count; actor sums are not concurrent workflow elapsed latency')
        for (key,operation),count in self.calls.items():
            kind,actor,role,gc,category,component,epoch=key
            self.records.emit('diagnostic_call_count',operation=operation,actor=actor,role=role,measurement_family=kind,category=category,epoch=epoch,count=count,status='SUCCESS')
    def __exit__(self,*args):
        self.tick();sys.setprofile(self.old);threading.setprofile(self.old_threads);sys.settrace(self.old_trace);threading.settrace(self.old_thread_trace);self.flush()

def run(row,output,ident):
    from .data import TrialWorkload
    from experiments.instrumentation.run import execute_one
    from experiments.instrumentation.chain import Profile
    old=os.environ.get('HDVS_DIAGNOSTIC_EXCLUSIVE');os.environ['HDVS_DIAGNOSTIC_EXCLUSIVE']='1'
    workload=TrialWorkload(row);workload.setup_only=row['handler']=='setup';workload.collect_evidence_sizes=row['handler']=='evidence'
    try:return execute_one('HDVS-M',workload,output,row['trial_id'],Profile(),True,detailed_profile=True,trial_identity=ident)
    finally:
        if old is None:os.environ.pop('HDVS_DIAGNOSTIC_EXCLUSIVE',None)
        else:os.environ['HDVS_DIAGNOSTIC_EXCLUSIVE']=old
