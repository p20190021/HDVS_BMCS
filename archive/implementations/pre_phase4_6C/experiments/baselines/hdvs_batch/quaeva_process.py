"""Reuse supervised IPC calls with a separate controlled-transport role entry."""
import os,sys,queue,threading,subprocess
from experiments.baselines.tpv.quaeva_process import QuaEvaProcess as DirectProcess
from enclave.wire import dumps,loads
from experiments.baselines.shared.runtime import ROOT

class QuaEvaProcess(DirectProcess):
    def __init__(self,role,cfg,records):
        self.role=role;self.records=records;self.timeout=90;self._lock=threading.Lock();self._sequence=0;self._queue=queue.Queue();self.response_bytes={};self._rpc_url=None;self._broker=None
        env=os.environ.copy();env['PYTHONPATH']=str(ROOT)+os.pathsep+str(ROOT/'src');env['PYTHONDONTWRITEBYTECODE']='1'
        self.process=subprocess.Popen([sys.executable,'-u','-B','-m','experiments.baselines.hdvs_batch.quaeva_role',role,dumps(cfg)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        def reader():
            try:
                for line in self.process.stdout:
                    self.response_bytes[loads(line)['id']]=len(line.encode('utf8'));self._queue.put(line)
            finally:self._queue.put(None)
        self._reader=threading.Thread(target=reader,daemon=True);self._reader.start();self.public=self.call('identity')
