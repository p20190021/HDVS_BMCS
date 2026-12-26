"""Comparison-only worker extension; EMKs stay private, TMK is never available."""
import sys,os,time
from eth_utils import keccak
from enclave.worker import Worker,OPERATIONS
from enclave.wire import loads
from experiments.baselines.tpv.worker import dumps
from experiments.instrumentation.records import Records
from experiments.instrumentation.storage import MeasuredStorage
from crypto.reports import Header,plaintext_hash
from protocol.evidence import cid_for
from .evidence import extract,authenticate,decrypt

class BatchWorker(Worker):
    def __init__(self,cfg):
        super().__init__(cfg['authority'],registry_domain=cfg['domain']);self.rec=Records(cfg['directory'],cfg['identity']);self.batches={}
    def batch_context(self,task,e,aggregate,records,state):
        view=self._task_view(task);setup=self._task_setup(view)
        if not view['active'] or view['terminated'] or view['rejected'] or state!=1 or view['timestamp']<view['config']['epochs'][e][2]:raise ValueError('authoritative frozen aggregate required')
        if len(aggregate)!=32 or not any(aggregate) or tuple(r[0] for r in records)!=setup.publishers:raise ValueError('aggregate context')
        canonical=tuple((p,aggregate,hd,hc,sig) for p,hd,hc,sig in records);scope=(task,view['attempt'],e)
        if scope in self.evidence_views and self.evidence_views[scope]!=(state,canonical):raise ValueError('immutable batch evidence changed')
        self.evidence_views[scope]=(state,canonical);self.batches[scope]=aggregate
        return True
    def task_evidence_process(self,task,e,blobs):
        view=self._task_view(task);scope=(task,view['attempt'],e);setup=self._task_setup(view);epoch=view['config']['epochs'][e]
        records=self.evidence_views[scope][1];reference=b'\x01\x55\x12\x20'+self.batches[scope]
        if len(blobs)!=1 or cid_for(blobs[0])!=reference:raise ValueError('aggregate CID integrity')
        reports=extract(blobs[0],setup.publishers);matrices=[];failures=[]
        for i,(p,_,hd,hc,sig) in enumerate(records):
            header=Header(task,setup.attempt,epoch[0],p,epoch[5],epoch[6])
            # Signature/HC failures are authority/transport errors, not publisher guilt.
            authenticate(header,reports[i],hd,hc,sig)
            try:
                key=header.key(self.task_keys.master(setup,i+1));matrix,salt=decrypt(key,header,reports[i])
                if plaintext_hash(header,salt,matrix)!=hd:raise ValueError('salted transformed commitment')
                matrices.append(matrix)
            except ValueError:
                failures.append({'publisher':p,'status':'INVALID_AUTHENTICATED','reason':'AUTHENTICATION_OR_REPORT_FORMAT'});matrices.append(None)
        if not failures:self.evidence_cohorts[scope]=tuple(matrices)
        return {'ok':not failures,'failures':failures}
    def verify_batch(self,task,e,endpoint):
        view=self._task_view(task);scope=(task,view['attempt'],e)
        if scope in self.runtime_results:raise ValueError('independent verification already complete')
        with self.rec.context(stage='Independent_Verification',role='enclave',task=task,epoch=e):
            with self.rec.span('enclave_aggregate_IPFS_retrieval'):blob=MeasuredStorage(endpoint,self.rec).get(b'\x01\x55\x12\x20'+self.batches[scope])
            with self.rec.span('enclave_independent_verification'):reply=self.verify_epoch(task,e,[blob])
        return reply
    def privacy_status(self,task):
        setup=self._task_setup(self._task_view(task))
        try:self.task_keys.master(setup,0)
        except ValueError:absent=True
        else:absent=False
        return {'TMK_unavailable':absent,'original_recovery_interface':False,'private_key_export_interface':False,'validation_runs':self.validation_runs,'pid':os.getpid()}

def main():
    worker=BatchWorker(loads(sys.argv[1]));allowed=OPERATIONS|{'batch_context','verify_batch','privacy_status'}
    for line in sys.stdin:
        ident=None
        try:
            request=loads(line);ident=request['id'];op=request['op']
            if op=='shutdown':print(dumps({'id':ident,'ok':True,'value':True}),flush=True);return
            if op not in allowed:raise ValueError('operation forbidden')
            value=getattr(worker,op)(**request['args']);response={'id':ident,'ok':True,'value':value}
        except Exception as exc:response={'id':ident,'ok':False,'error':type(exc).__name__}
        print(dumps(response),flush=True)
if __name__=='__main__':main()
