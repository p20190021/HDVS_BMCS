"""Existing supervised IPC client, separate QuaEva role entry and actual wire counters."""
import os,sys,queue,threading,subprocess,time
from enclave.process import EmulatorProcess,EmulatorUnavailable,RemoteRejected
from enclave.wire import dumps,loads
from experiments.baselines.shared.runtime import ROOT

class QuaEvaProcess(EmulatorProcess):
    def __init__(self,role,cfg,records):
        self.role=role;self.records=records;self.timeout=90;self._lock=threading.Lock();self._sequence=0;self._queue=queue.Queue();self.response_bytes={}
        self._rpc_url=None;self._broker=None
        env=os.environ.copy();env['PYTHONPATH']=str(ROOT)+os.pathsep+str(ROOT/'src');env['PYTHONDONTWRITEBYTECODE']='1'
        self.process=subprocess.Popen([sys.executable,'-u','-B','-m','experiments.baselines.tpv.quaeva_role',role,dumps(cfg)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        def reader():
            try:
                for line in self.process.stdout:
                    from enclave.wire import loads
                    self.response_bytes[loads(line)['id']]=len(line.encode('utf-8'));self._queue.put(line)
            finally:self._queue.put(None)
        self._reader=threading.Thread(target=reader,daemon=True);self._reader.start();self.public=self.call('identity')
    def call(self,op,**args):
        start=time.perf_counter_ns();status='SUCCESS';sent=0
        try:
            with self._lock:
                if self.process.poll() is not None:raise EmulatorUnavailable('role process unavailable')
                self._sequence+=1;encode_start=time.perf_counter_ns();cpu=time.thread_time_ns()
                wire=dumps({'id':self._sequence,'op':op,'args':args})+'\n';sent=len(wire.encode('utf-8'))
                self.records.emit('ipc_serialization',operation='host_encode_'+op,peer_role=self.role,start_ns=encode_start,end_ns=time.perf_counter_ns(),cpu_thread_ns=time.thread_time_ns()-cpu,serialized_bytes=sent)
                write_start=time.perf_counter_ns();self.process.stdin.write(wire);self.process.stdin.flush()
                self.records.emit('ipc_forwarding',operation='host_pipe_write_'+op,peer_role=self.role,start_ns=write_start,end_ns=time.perf_counter_ns(),serialized_bytes=sent)
                try:line=self._queue.get(timeout=self.timeout)
                except queue.Empty:raise EmulatorUnavailable('role timeout')
                if line is None:raise EmulatorUnavailable('role exited')
                decode_start=time.perf_counter_ns();cpu=time.thread_time_ns();response=loads(line)
                self.records.emit('ipc_serialization',operation='host_decode_'+op,peer_role=self.role,start_ns=decode_start,end_ns=time.perf_counter_ns(),cpu_thread_ns=time.thread_time_ns()-cpu,serialized_bytes=len(line.encode('utf-8')))
                if response.get('id')!=self._sequence:raise EmulatorUnavailable('role response mismatch')
                if not response['ok']:raise RemoteRejected(response['error'])
                return response['value']
        except Exception:status='FAILED';raise
        finally:self.records.emit('ipc',operation=op,peer_role=self.role,peer_pid=self.process.pid,start_ns=start,end_ns=time.perf_counter_ns(),sent_serialized_bytes=sent,received_serialized_bytes=self.response_bytes.get(self._sequence),status=status,scope='Actual UTF8 JSON pipe framing; roundtrip includes role work, not isolated transport or network bytes')
