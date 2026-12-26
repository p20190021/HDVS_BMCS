"""Scoped external call profiler: whitelisted operation names, never values."""
import contextlib,os,sys,threading,time
from .records import Records,CURRENT

TARGETS={
 'crypto.task_gdh':{'public','build_information','accept_information','master','encrypted_challenge'},
 'crypto.parameters':{'element'},'crypto.mask':{'mask_matrix','transform','recover'},
 'crypto.codec':{'abi','canonical_decode','sign_digest','verify_digest'},
 'crypto.reports':{'encrypt_report','decrypt_report','decrypt_payload','plaintext_hash'},
 'crypto.keys':{'kdf','mac','epoch_key'},
 'crypto.key_dispute':{'seal_exponent','open_exponent','result_body'},
 'protocol.key_setup':{'task_snapshot','participant_key_challenge','process_setup_challenges','resolve_from_registered_information','activation_after_public_checks'},
 'protocol.evidence_workflow':{'generate_report','publish_aggregate','subscriber_matrices','open_cohort','recover_epoch','consume_epoch'},
 'protocol.runtime':{'assess_epoch','recover_subscriber_epoch','process_epoch','finalize_epoch'},
 'protocol.adjudication':{'needs_adjudication','validate'},
 'validation.relation':{'validate'},'enclave.worker':{'task_gdh_accept','verify_key_dispute','task_evidence_process','verify_epoch'},
 'Crypto.Cipher._mode_gcm':{'encrypt_and_digest','decrypt_and_verify'},
 'Crypto.Protocol.HPKE':{'seal','unseal'},
 'experiments.baselines.tpv.messages':{'seal','open_payload'},
}

class Profiler:
    def __init__(self,records):
        self.records=records;self.local=threading.local();self.previous=None
        import ast,inspect,crypto.task_gdh
        tree=ast.parse(inspect.getsource(crypto.task_gdh));self.group_lines={}
        for name in ('build_information','accept_information'):
            fn=next(x for x in ast.walk(tree) if isinstance(x,ast.FunctionDef) and x.name==name);loop=next(x for x in ast.walk(fn) if isinstance(x,ast.For) and isinstance(x.target,ast.Tuple) and x.target.elts[0].id=='group')
            self.group_lines[name]=(loop.body[0].lineno,loop.lineno)
    def group_trace(self,frame,event,arg):
        name=frame.f_code.co_name
        if frame.f_globals.get('__name__')!='crypto.task_gdh' or name not in self.group_lines:return None
        group_start,group_end=self.group_lines[name]
        groups=getattr(self.local,'groups',None)
        if groups is None:groups={};self.local.groups=groups
        key=id(frame)
        if (event=='line' and frame.f_lineno==group_end) or event=='return':
            if key in groups:
                start,cpu,group=groups.pop(key);self.records.emit('operation',operation='GDH.group_generation' if name=='build_information' else 'GDH.member_consistency',group=group,group_type='TMK' if group==0 else 'EMK',start_ns=start,end_ns=time.perf_counter_ns(),cpu_thread_ns=time.thread_time_ns()-cpu,inclusive=True,secret_values_recorded=False)
        if event=='line' and frame.f_lineno==group_start:
            owner=frame.f_locals['self'].address
            if name=='build_information' or owner.lower() in [x.lower() for x in frame.f_locals['members']]:groups[key]=(time.perf_counter_ns(),time.thread_time_ns(),frame.f_locals['group'])
        return self.group_trace
    def profile(self,frame,event,arg):
        module=frame.f_globals.get('__name__','');name=frame.f_code.co_name
        if name not in TARGETS.get(module,set()):return
        frames=getattr(self.local,'frames',None)
        if frames is None:frames={};self.local.frames=frames
        if event=='call':frames[id(frame)]=(time.perf_counter_ns(),time.thread_time_ns(),dict(CURRENT.get()))
        elif event=='return' and id(frame) in frames:
            start,cpu,scope=frames.pop(id(frame));end=time.perf_counter_ns();active=time.thread_time_ns()-cpu
            actor=scope.get('actor');role=scope.get('role','enclave' if os.environ.get('HDVS_INSTRUMENT_WORKER')=='1' else 'host')
            if actor is None:
                obj=frame.f_locals.get('participant',frame.f_locals.get('self'))
                actor=getattr(obj,'address',None)
            obj=frame.f_locals.get('self')
            if obj is not None and type(obj).__name__=='TaskParticipant':
                actor=obj.address;setup=frame.f_locals.get('setup');caller=frame
                if setup is not None:role='subscriber' if actor in setup.subscribers else ('publisher' if actor in setup.publishers else 'enclave')
                else:
                    while caller:
                        known=caller.f_locals.get('role')
                        if isinstance(known,str) and known in ('subscriber','publisher'):role=known;break
                        caller=caller.f_back
            fields={**scope,'operation':module+'.'+name,'start_ns':start,'end_ns':end,'cpu_thread_ns':active,'inclusive':True,'actor':actor,'role':role,'call_depth_note':'Nested intervals must be unioned for elapsed time; not summed.','status':'OBSERVED_RETURN'}
            for k in ('group','attempt'):
                if type(frame.f_locals.get(k))==int:fields[k]=frame.f_locals[k]
            self.records.emit('operation',**fields)
    def __enter__(self):
        self.previous=sys.getprofile();self.thread_previous=threading.getprofile();self.old_trace=sys.gettrace();self.old_thread_trace=threading.gettrace();sys.setprofile(self.profile);threading.setprofile(self.profile);sys.settrace(self.group_trace);threading.settrace(self.group_trace);return self
    def __exit__(self,*args):sys.setprofile(self.previous);threading.setprofile(self.thread_previous);sys.settrace(self.old_trace);threading.settrace(self.old_thread_trace)

def worker_instrumentation():
    """Called only by the experimental worker adapter; production module untouched."""
    folder=os.environ.get('HDVS_MEASUREMENT_DIR')
    if not folder:return None
    import json
    identity=json.loads(os.environ['HDVS_MEASUREMENT_IDENTITY']);records=Records(folder,identity)
    from .storage import MeasuredStorage
    import experiments.baselines.tpv.worker as worker
    worker.IPFSStorage=lambda endpoint,events=None:MeasuredStorage(endpoint,records,events)
    if os.environ.get('HDVS_DIAGNOSTIC_EXCLUSIVE')=='1':
        from experiments.readiness.diagnostics import Diagnostic
        profiler=Diagnostic(records)
    else:profiler=Profiler(records)
    profiler.__enter__();return profiler
