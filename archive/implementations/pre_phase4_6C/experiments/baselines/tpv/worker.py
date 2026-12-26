"""Comparison-only subclass in the unchanged simulated worker environment."""
import json,os,sys,secrets,time
from enclave.worker import Worker,OPERATIONS
from enclave.wire import loads,encode
from validation.relation import validate
from protocol.storage import IPFSStorage,retrieve
from crypto.codec import abi,canonical_decode,verify_digest
from eth_utils import keccak
from experiments.baselines.shared.runtime import pack
from .messages import configuration,frozen_context,result_digest,aad,open_payload,seal,MATRIX,ASSESSED

def dumps(value):
    # Comparison timing observations add finite floats; production wire stays frozen.
    def public(v):
        if type(v)==float:
            if not __import__('math').isfinite(v):raise ValueError('nonfinite observation')
            return v
        if isinstance(v,dict):return {k:public(x) for k,x in v.items()}
        if isinstance(v,tuple):return {'$tuple':[public(x) for x in v]}
        if isinstance(v,list):return [public(x) for x in v]
        return encode(v)
    return json.dumps(public(value),separators=(',',':'))

class PrimaryWorker(Worker):
    def __init__(self,*args,**kw):
        super().__init__(*args,**kw);self.primary_results={};self.delivery=None;self.assessed_payloads={};self.delivered={}
    def provision_delivery(self,publishers,requesters):
        if self.delivery is not None:raise ValueError('provision once')
        if len(set(publishers))!=len(publishers) or len(set(requesters))!=len(requesters) or not publishers or not requesters:raise ValueError('rosters')
        ingress={p:secrets.token_bytes(32) for p in publishers};egress={r:secrets.token_bytes(32) for r in requesters}
        self.delivery=(tuple(publishers),tuple(requesters),ingress,egress)
        return {'publisher_keys':ingress,'requester_keys':egress} # Ordinary baseline role provisioning; never persisted.
    def primary(self,context,task=None,blobs=None,ingress=None,endpoint=None,defer_delivery=False):
        c=context;path=c['path'];pubs=tuple(c['publishers']);requesters=tuple(c['requesters']);scope=(c['contract'],c['epoch'])
        config=configuration(path,pubs,requesters,c['m'],c['n'],c['sigma'],c['smt'],c['mtv'])
        if config!=c['configuration'] or frozen_context(config,c['epoch'],c['cohort'])!=c['frozen'] or c['chain']!=self.domain.chain_id:raise ValueError('primary frozen context')
        if scope in self.primary_results:
            old,answer=self.primary_results[scope]
            if old!=c:raise ValueError('changed primary context')
            return answer
        events=[];ipfs=[];egress=[];defects=False
        if path=='TPV-V':
            view=self._task_view(task);setup=self._task_setup(view);e=c['epoch'];epoch=view['config']['epochs'][e]
            records=self.evidence_views[(task,view['attempt'],e)][1]
            expected=keccak(abi(['bytes32[]'],[[r[1] for r in records]]))
            if (pubs!=setup.publishers or requesters!=setup.subscribers or c['cohort']!=expected or (c['m'],c['n'],c['sigma'],c['smt'],c['mtv'])!=(epoch[5],epoch[6],epoch[8],epoch[9],epoch[10]) or c['version']!=view['identity'][2]):raise ValueError('common evidence context')
            storage=IPFSStorage(endpoint,events=ipfs)
            actual_blobs=[retrieve(storage,b'\x01\x55\x12\x20'+r[1]) for r in records]
            processed=self.task_evidence_process(task,e,actual_blobs)
            defects=not processed['ok']
            if defects:
                if any(f['status']!='INVALID_AUTHENTICATED' for f in processed['failures']):raise ValueError('evidence unavailable, no primary result')
                flags=bytes(int(any(f['publisher']==p for f in processed['failures'])) for p in pubs)
            else:matrices=self.evidence_cohorts[(task,view['attempt'],e)];flags=bytes(len(pubs))
        elif path=='TPV-D':
            if self.delivery is None or self.delivery[:2]!=(pubs,requesters):raise ValueError('provisioned roles')
            if len(ingress)!=len(pubs) or keccak(abi(['bytes[]'],[[r['reference'] for r in ingress]]))!=c['cohort']:raise ValueError('ingress manifest')
            storage=IPFSStorage(endpoint,events=ipfs);matrices=[]
            for p,record in zip(pubs,ingress):
                blob=retrieve(storage,record['reference']);ctx=aad(c['contract'],c['epoch'],config,p,self.enrollment.address,'ingress')
                verify_digest(keccak(ctx+blob),record['signature'],p)
                body=open_payload(self.delivery[2][p],blob,ctx,events,'enclave')
                matrix=canonical_decode(MATRIX,body)[0]
                if len(matrix)!=c['m'] or any(len(row)!=c['n'] for row in matrix):raise ValueError('matrix dimensions')
                from crypto.mask import checked_matrix
                matrix=checked_matrix(matrix,-2**31,2**31-1)
                matrices.append(matrix)
            flags=bytes(len(pubs))
        else:raise ValueError('TPV path')
        if defects:output=bytes(2*len(pubs)*c['m']);A=tuple((0,)*c['m'] for p in pubs);S=A
        else:
            start=time.perf_counter();actual=validate(dict(zip(pubs,matrices)),pubs,c['sigma'],c['smt'],c['mtv']);self.validation_runs+=1
            events.append({'operation':'Algorithm1','role':'enclave','seconds':time.perf_counter()-start});A=actual.acceptance;S=actual.scores;output=pack(A,S)
        signature=self.enrollment.sign_digest(result_digest(c['chain'],c['contract'],c['version'],c['epoch'],c['frozen'],output,flags))
        assessment_ready=time.perf_counter()
        if path=='TPV-D':
            self.assessed_payloads[scope]=(c,matrices,A,S)
        if path=='TPV-D' and not defer_delivery:
            for recipient in requesters:
                for i,p in enumerate(pubs):
                    body=abi(ASSESSED,[matrices[i],A[i],S[i]])
                    ctx=aad(c['contract'],c['epoch'],config,p,recipient,'egress')
                    blob=seal(self.delivery[3][recipient],body,ctx,events,'enclave')
                    egress.append({'publisher':p,'recipient':recipient,'reference':storage.put(blob),'bytes':len(blob)})
        answer={'output':output,'flags':flags,'signature':signature,'events':events,'ipfs':ipfs,'egress':egress,'assessment_ready':assessment_ready,'validation_runs':self.validation_runs}
        self.primary_results[scope]=(c,answer);return answer

    def deliver_recipient(self,contract,e,recipient,endpoint):
        scope=(contract,e);c,matrices,A,S=self.assessed_payloads[scope]
        if recipient not in c['requesters']:raise ValueError('authorized requester')
        key=(contract,e,recipient)
        if key in self.delivered:return self.delivered[key]
        events=[];ipfs=[];refs=[];storage=IPFSStorage(endpoint,events=ipfs)
        for i,p in enumerate(c['publishers']):
            body=abi(ASSESSED,[matrices[i],A[i],S[i]])
            blob=seal(self.delivery[3][recipient],body,aad(contract,e,c['configuration'],p,recipient,'egress'),events,'enclave')
            refs.append({'publisher':p,'recipient':recipient,'reference':storage.put(blob),'bytes':len(blob)})
        result={'egress':refs,'events':events,'ipfs':ipfs};self.delivered[key]=result;return result

def main():
    measure=None
    if os.environ.get('HDVS_MEASUREMENT_DIR'):
        os.environ['HDVS_INSTRUMENT_WORKER']='1'
        from experiments.instrumentation.trace import worker_instrumentation
        measure=worker_instrumentation()
        if measure:
            from experiments.instrumentation.storage import MeasuredStorage
            globals()['IPFSStorage']=lambda endpoint,events=None:MeasuredStorage(endpoint,measure.records,events)
    worker=PrimaryWorker(sys.argv[1],**json.loads(sys.argv[2]));allowed=OPERATIONS|{'primary','provision_delivery','deliver_recipient'}
    for line in sys.stdin:
        request_id=None
        try:
            q=loads(line);request_id=q['id'];op=q['op']
            if op=='shutdown':print(dumps({'id':request_id,'ok':True,'value':True}),flush=True);return
            if op not in allowed:raise ValueError('forbidden operation')
            if measure:
                c=q['args'].get('context',{});e=c.get('epoch',c.get('evidence_epoch',q['args'].get('e')));task=c.get('contract',c.get('task',q['args'].get('task')))
                with measure.records.context(epoch=e,task=task,role='enclave',actor=worker.enrollment.address,stage=op):value=getattr(worker,op)(**q['args'])
            else:value=getattr(worker,op)(**q['args'])
            reply={'id':request_id,'ok':True,'value':value}
        except Exception as exc:reply={'id':request_id,'ok':False,'error':type(exc).__name__+': '+str(exc)}
        print(dumps(reply),flush=True)
if __name__=='__main__':main()
