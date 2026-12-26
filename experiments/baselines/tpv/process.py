"""Reuse the production IPC protocol/client methods, with a separate worker entry."""
import os,sys,json,queue,subprocess,threading
from dataclasses import asdict
from enclave.process import EmulatorProcess
from experiments.baselines.shared.runtime import ROOT

class PrimaryProcess(EmulatorProcess):
    def __init__(self,registry_address,registry_domain,rpc_url=None,broker=None):
        self._rpc_url=rpc_url;self._broker=broker;self.timeout=90;self._lock=threading.Lock();self._sequence=0;self._queue=queue.Queue()
        env=os.environ.copy();env['PYTHONPATH']=str(ROOT)+os.pathsep+str(ROOT/'src');env['PYTHONDONTWRITEBYTECODE']='1'
        config={'registry_domain':asdict(registry_domain)}
        self.process=subprocess.Popen([sys.executable,'-u','-B','-m','experiments.baselines.tpv.worker',registry_address,json.dumps(config)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        def reader():
            try:
                for line in self.process.stdout:self._queue.put(line)
            finally:self._queue.put(None)
        self._reader=threading.Thread(target=reader,daemon=True);self._reader.start();self.public=self.call('identity');self.address=self.public['enrollment_key']
    def close(self):
        try:super().close()
        except OSError:
            if self.process.poll() is None:self.process.kill();self.process.wait(timeout=5)
