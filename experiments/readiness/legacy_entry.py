"""Explicit old-ABI MOCV/TPV-V adapter, with current measurement policy and authority."""
import sys,os,json,time,queue,threading,subprocess,hashlib
from pathlib import Path
from dataclasses import asdict
ROOT=Path(__file__).resolve().parents[2];LEGACY=ROOT/'archive/implementations/pre_phase4_6C'
sys.path[:0]=[str(LEGACY/'src'),str(ROOT)]
from reproduction.runtime import configure_rpc_timeout
configure_rpc_timeout()
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.chain import MeasuredChain,Profile,Clock
from experiments.instrumentation.storage import MeasuredStorage
from experiments.instrumentation.observer import RPCObserver
from experiments.instrumentation.adapters import adapted
from experiments.baselines.shared.runtime import compile_contracts
from experiments.baselines.tpv.process import PrimaryProcess
from experiments.baselines.shared import fixture
from experiments.baselines.tpv.run import run_v
from experiments.baselines.mocv.run import execute

class CompatiblePrimary(PrimaryProcess):
    def __init__(self,registry_address,registry_domain,rpc_url=None,broker=None):
        self._rpc_url=rpc_url;self._broker=broker;self.timeout=180;self._lock=threading.Lock();self._sequence=0;self._queue=queue.Queue()
        env=os.environ.copy();env['PYTHONPATH']=str(LEGACY/'src')+os.pathsep+str(ROOT);env['PYTHONDONTWRITEBYTECODE']='1'
        self.process=subprocess.Popen([sys.executable,'-u','-B','-m','experiments.baselines.tpv.worker',registry_address,json.dumps({'registry_domain':asdict(registry_domain)})],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        def reader():
            try:
                for line in self.process.stdout:self._queue.put(line)
            finally:self._queue.put(None)
        self._reader=threading.Thread(target=reader,daemon=True);self._reader.start();self.public=self.call('identity');self.address=self.public['enrollment_key']

def run(request):
    config=request['configuration'];path=request['architecture'];data=request['cohorts'];ident=request['identity'];cfg={**config,'dataset_seed':request['seed'],'dependency_root':'archive/implementations/pre_phase4_6C','authority':'config/public_profile.json','authority_sha256':hashlib.sha256((ROOT/'config/public_profile.json').read_bytes()).hexdigest(),'profile':request['profile']}
    store=RunStore(Path(request['output']),ident,cfg);rec=store.begin(resume=request.get('resume',False))
    if rec is None:return {'status':'SKIPPED_COMPLETED'}
    profile=Profile.extended() if config.get('profile')=='extended-local' else Profile();chain=MeasuredChain(profile,store.attempt,rec);clock=Clock(chain);storage=MeasuredStorage('http://127.0.0.1:15001',rec)
    # All actual historical core sources are preserved explicitly alongside current runner sources.
    dep={p.relative_to(LEGACY).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (LEGACY/'src').rglob('*.py')}
    dump(store.attempt/'legacy_dependencies.json',{'sources':dep,'root':str(LEGACY),'scope':'Original individual-CID control; not the production aggregate mechanism'})
    old=fixture.PrimaryProcess;fixture.PrimaryProcess=CompatiblePrimary
    try:
        with RPCObserver(chain),adapted(chain,clock,detailed_profile=False):
            art=compile_contracts(store.attempt/'compiler');kwargs={'np':config['publishers'],'ns':config['subscribers'],'ne':config['epochs'],'m':len(data[0][0]),'n':len(data[0][0][0]),'sigma':config.get('sigma',1),'smt':config.get('smt',5000),'mtv':config.get('mtv',6666),'checks':False,'cohorts':data}
            if path=='MOCV':result=execute(chain,art,storage,reservations=config.get('candidates',config['publishers']),**kwargs)
            elif path=='TPV-V':
                kwargs.pop('ns');result=run_v(chain,art,storage,**kwargs)
            else:raise ValueError('This adapter never dispatches the historical symmetric TPV-D')
            dump(store.attempt/'execution.json',result)
        assert result['status']=='PASS';store.finish('SUCCESS');return {'status':'PASS','directory':str(store.attempt)}
    except Exception as exc:
        from .outcomes import failure_class
        dump(store.attempt/'failure.json',{'status':'FAILED','error_type':type(exc).__name__,'failure_class':failure_class(exc,store.attempt)});store.finish('FAILED');raise
    finally:fixture.PrimaryProcess=old
if __name__=='__main__':print(json.dumps(run(json.loads(Path(sys.argv[1]).read_text()))))
