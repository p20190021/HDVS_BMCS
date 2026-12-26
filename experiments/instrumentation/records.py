"""Append-only public experimental records; no argument/result/secret serialization."""
import contextlib,contextvars,hashlib,json,os,platform,sys,threading,time,uuid,zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
CURRENT=contextvars.ContextVar('measurement_context',default={})
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def dump(path,value):Path(path).write_text(json.dumps(value,indent=2,default=lambda x:'0x'+x.hex() if isinstance(x,bytes) else dict(x))+'\n',encoding='utf-8')

class Records:
    def __init__(self,directory,identity):
        self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True);self.identity=identity;self.lock=threading.Lock()
        self.path=self.directory/f'records-{os.getpid()}.jsonl'
    def emit(self,kind,**fields):
        row={'schema_version':'1.0','record_id':uuid.uuid4().hex,'task':None,'epoch':None,'actor':None,'operation':None,'stage':None,**self.identity,**CURRENT.get(),'kind':kind,'clock_id':f'{platform.node()}:perf_counter_ns','process_id':os.getpid(),'thread_id':threading.get_ident(),'at_ns':time.perf_counter_ns(),**fields}
        with self.lock:
            with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,separators=(',',':'))+'\n');f.flush()
        return row
    @contextlib.contextmanager
    def context(self,**scope):
        token=CURRENT.set({**CURRENT.get(),**scope})
        try:yield
        finally:CURRENT.reset(token)
    @contextlib.contextmanager
    def span(self,operation,**scope):
        with self.context(**scope):
            start=time.perf_counter_ns();cpu=time.thread_time_ns();status='SUCCESS'
            try:yield
            except BaseException:status='FAILED';raise
            finally:self.emit('span',operation=operation,start_ns=start,end_ns=time.perf_counter_ns(),cpu_thread_ns=time.thread_time_ns()-cpu,status=status)

def source_manifest():
    paths=[* (ROOT/'src').rglob('*.py'),*(ROOT/'contracts').rglob('*.sol'),*(ROOT/'experiments/baselines').rglob('*.py'),*(ROOT/'experiments/baselines').rglob('*.sol'),*(ROOT/'experiments/instrumentation').rglob('*.py'),*(ROOT/'experiments/readiness').rglob('*.py'),*(ROOT/'experiments/readiness').rglob('*.sol'),ROOT/'brownie-config.yaml',ROOT/'config/execution_profile.json',ROOT/'config/public_profile.json']
    paths += [ROOT/'experiments/instrumentation/record_schema.json',ROOT/'experiments/instrumentation/workbook_schema.json',ROOT/'config/public_profile.json']
    paths += [ROOT/'tests/financial_reference.py',ROOT/'tests/key_generation_reference.py',ROOT/'RQ1 experiments/scripts/reference.py',*(ROOT/'tests/contracts').glob('*.py')]
    rows={p.relative_to(ROOT).as_posix():sha(p) for p in paths if '__pycache__' not in p.parts}
    return {'files':rows,'sha256':hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()}

class RunStore:
    """Completed trial IDs immutable. Interrupted attempt retained; retries not samples."""
    def __init__(self,root,identity,configuration):
        self.root=Path(root);self.identity=identity;self.configuration=configuration
        self.trial=self.root/identity['architecture']/identity['experimental_path']/identity['run_id'];self.trial.mkdir(parents=True,exist_ok=True)
        self.source=source_manifest();self.config_hash=hashlib.sha256(json.dumps(configuration,sort_keys=True).encode()).hexdigest()
        self.identity={**identity,'source_sha256':self.source['sha256'],'configuration_sha256':self.config_hash,'profile':configuration.get('profile',{}).get('name')}
    def begin(self,resume=False):
        done=self.trial/'complete.json'
        if done.exists():
            old=json.loads(done.read_text());assert old['configuration_sha256']==self.config_hash and old['source_sha256']==self.source['sha256'],'completed trial source/config mismatch'
            return None
        attempts=sorted(self.trial.glob('attempt-*'))
        if attempts and not resume:raise FileExistsError('interrupted trial exists; explicit --resume required')
        folder=self.trial/f'attempt-{len(attempts)+1:03d}';folder.mkdir()
        with zipfile.ZipFile(folder/'source_snapshot.zip','x',zipfile.ZIP_DEFLATED) as archive:
            for name,digest in self.source['files'].items():
                assert sha(ROOT/name)==digest;archive.write(ROOT/name,name)
        dump(folder/'identity.json',{'schema_version':'1.0',**self.identity,'configuration':self.configuration,'configuration_sha256':self.config_hash,'source':self.source,'counts_as_independent_sample':not bool(attempts),'attempt':len(attempts)+1,'status':'STARTED'})
        self.attempt=folder;return Records(folder,self.identity)
    def finish(self,status):
        dump(self.attempt/'status.json',{'status':status})
        if status=='SUCCESS':dump(self.trial/'complete.json',{'schema_version':'1.0',**self.identity,'configuration_sha256':self.config_hash,'source_sha256':self.source['sha256'],'successful_attempt':self.attempt.name,'independent_trial_id':self.identity['trial_id']})

def concurrent(executor,fn,*args,**kwargs):
    context=contextvars.copy_context();return executor.submit(context.run,fn,*args,**kwargs)

def latency(records,epoch,actors):
    rows=[r for r in records if r.get('epoch')==epoch and r.get('kind')=='milestone']
    ready=next(r['at_ns'] for r in rows if r['operation']=='cohort_ready');uses={r['actor']:r['at_ns'] for r in rows if r['operation']=='application_consumed'}
    return {'status':'SUCCESS' if all(a in uses for a in actors) else 'INCOMPLETE','L_all_seconds':(max(uses[a] for a in actors)-ready)/1e9 if all(a in uses for a in actors) else None,'per_actor_seconds':{a:(uses[a]-ready)/1e9 if a in uses else None for a in actors}}
