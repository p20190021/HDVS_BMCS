"""Supervised JSON-pipe client. New process generates all enclave secrets itself."""
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import json
from dataclasses import asdict
from .identity import MODE
from .wire import dumps,loads


class EmulatorUnavailable(RuntimeError):pass
class RemoteRejected(ValueError):pass


class EmulatorProcess:
    def __init__(self,registry_address,mode=MODE,timeout=45,registry_domain=None,registry_state=None,rpc_url=None,broker=None,application_artifacts=None):
        if mode!=MODE:raise ValueError('no hardware backend/fallback; simulation identity forbidden')
        self._rpc_url=rpc_url;self._broker=broker
        self.timeout=timeout;self._lock=threading.Lock();self._sequence=0;self._queue=queue.Queue()
        env=os.environ.copy();env['PYTHONPATH']=str(Path(__file__).resolve().parents[1]);env['PYTHONDONTWRITEBYTECODE']='1'
        flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
        config={'registry_domain':asdict(registry_domain) if registry_domain else None,'registry_state':str(registry_state) if registry_state else None,'rpc_url':None,'broker':broker,'application_artifacts':str(application_artifacts) if application_artifacts else None}
        self.process=subprocess.Popen([sys.executable,'-u','-B','-m','enclave.worker',registry_address,json.dumps(config)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',env=env,creationflags=flags)
        def reader():
            try:
                for line in self.process.stdout:self._queue.put(line)
            finally:self._queue.put(None)
        self._reader=threading.Thread(target=reader,daemon=True);self._reader.start()
        self.public=self.call('identity');self.address=self.public['enrollment_key']

    def call(self,op,**args):
        payload=dumps({'id':self._sequence+1,'op':op,'args':args})
        with self._lock:
            if self.process.poll() is not None:raise EmulatorUnavailable('adjudicator process stopped; keys lost')
            self._sequence+=1
            # Rebuild under lock so concurrently relayed requests cannot exchange identities.
            payload=dumps({'id':self._sequence,'op':op,'args':args})
            try:self.process.stdin.write(payload+'\n');self.process.stdin.flush()
            except (OSError,ValueError) as exc:raise EmulatorUnavailable('adjudicator pipe failed') from exc
            try:line=self._queue.get(timeout=self.timeout)
            except queue.Empty:
                self.process.kill();raise EmulatorUnavailable('adjudicator timeout; no automatic restart/key import')
            if line is None:raise EmulatorUnavailable('adjudicator exited; keys lost')
            response=loads(line)
            if response.get('id')!=self._sequence:raise EmulatorUnavailable('IPC response mismatch')
            if not response['ok']:raise RemoteRejected(response['error'])
            return response['value']

    def service_identity_registration(self,sp,nonce):return self.call('service_identity_registration',sp=sp,nonce=nonce)
    def _sync_task(self,task,evidence_epoch=None):
        if self._rpc_url:
            from web3 import Web3
            from protocol.key_setup import task_snapshot
            context=task_snapshot(Web3(Web3.HTTPProvider(self._rpc_url)),self._broker,task,evidence_epoch)
            self.relay_task_context(context)

    def relay_task_context(self,context):return self.call('task_context',context=context)
    def task_dh_public(self,task):
        self._sync_task(task);return self.call('task_dh_public',task=task)
    def task_gdh_accept(self,task,attempt,blob):
        self._sync_task(task);return self.call('task_gdh_accept',task=task,attempt=attempt,blob=blob)
    def task_gdh_status(self,task,attempt):
        self._sync_task(task);return self.call('task_gdh_status',task=task,attempt=attempt)
    def encryption_key_registration(self,sp,version):return self.call('encryption_key_registration',sp=sp,version=version)
    def verify_key_dispute(self,task,attempt,group,blob):
        self._sync_task(task);return self.call('verify_key_dispute',task=task,attempt=attempt,group=group,blob=blob)
    def task_evidence_process(self,task,e,blobs):
        self._sync_task(task,e);return self.call('task_evidence_process',task=task,e=e,blobs=blobs)
    def accept_claim(self,task,e,claim,challenge_end):
        self._sync_task(task,e);return self.call('accept_claim',task=task,e=e,body=claim.body(),digest=claim.digest,challenge_end=int(challenge_end))
    def verify_epoch(self,task,e,blobs):
        self._sync_task(task,e);return self.call('verify_epoch',task=task,e=e,blobs=blobs)
    def publisher_response(self,task,e,publisher):
        self._sync_task(task,e);return self.call('publisher_response',task=task,e=e,publisher=publisher)
    def close(self):
        if self.process.poll() is None:
            try:self.call('shutdown');self.process.wait(timeout=5)
            except (EmulatorUnavailable,subprocess.TimeoutExpired):self.process.kill();self.process.wait(timeout=5)
        for pipe in (self.process.stdin,self.process.stdout,self.process.stderr):
            if pipe:pipe.close()

    def __enter__(self):return self
    def __exit__(self,*_):self.close()
