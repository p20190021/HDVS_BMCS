"""Private role processes for the limited QuaEva-A1 reference. No key/plaintext export."""
import sys,json,time,os,importlib.util
from contextlib import contextmanager
from Crypto.PublicKey import ECC
from eth_utils import keccak,to_checksum_address
from crypto.codec import Signer,abi,canonical_decode,verify_digest
from crypto.mask import checked_matrix
from enclave.wire import loads
from experiments.baselines.tpv.worker import dumps
from experiments.baselines.shared.runtime import ROOT,pack,unpack
from experiments.instrumentation.records import Records
from experiments.instrumentation.storage import MeasuredStorage
from experiments.instrumentation.workloads import Workload
from .quaeva_crypto import *

def address(public):return to_checksum_address(keccak(public)[-20:])

class Role:
    def __init__(self,role,cfg):
        self.role=role;self.cfg=cfg;self.context=None;self.events=[];self.validation_runs=0;self.reports={}
        self.rec=Records(cfg['directory'],cfg['identity'])
        self.signer=Signer() if role in ('enclave','requester') else None
        self.encryption=ECC.generate(curve='Curve25519') if self.signer else None
        self.publishers=[Signer() for _ in range(cfg['N'])] if role=='publishers' else []
    @contextmanager
    def timing(self,name,index=None):
        start=time.perf_counter_ns();cpu=time.thread_time_ns();status='SUCCESS'
        try:yield
        except Exception:status='FAILED';raise
        finally:
            row={'operation':name,'role':self.role,'worker_index':index,'start_ns':start,'end_ns':time.perf_counter_ns(),'cpu_thread_ns':time.thread_time_ns()-cpu,'status':status}
            self.events.append(row);self.rec.emit('operation',**row)
    def identity(self):
        if self.role=='publishers':return {'workers':[s.address for s in self.publishers],'worker_keys':[s.public_key for s in self.publishers],'pid':os.getpid()}
        if self.role=='reference':return {'role':'independent Fraction reference','pid':os.getpid()}
        return {'signing_key':self.signer.public_key,'address':self.signer.address,'encryption_key':self.encryption.public_key().export_key(format='raw'),'program':program_hash(),'mode':'SIMULATED_ONLY_NO_HARDWARE_PROOF','pid':os.getpid()}
    def check_setup(self,c):
        if c['program']!=program_hash() or c['configuration']!=config_hash(self.cfg) or c['chain']!=self.cfg['chain'] or len(c['workers'])!=self.cfg['N'] or [address(k) for k in c['worker_keys']]!=c['workers']:raise ValueError('program/configuration/roster')
        if self.role in ('enclave','requester'):
            name='enclave' if self.role=='enclave' else 'requester'
            if c[name]!=self.signer.address or c[name+'_enc']!=self.encryption.public_key().export_key(format='raw'):raise ValueError('own key identity')
        if self.role=='publishers' and c['workers']!=[s.address for s in self.publishers]:raise ValueError('worker signing identities')
    def possession(self,c):
        if self.role not in ('enclave','requester'):raise ValueError('role')
        self.check_setup(c)
        return self.signer.sign_digest(setup_digest(c))
    def install(self,c,rproof,eproof):
        if self.context is not None:raise ValueError('task already installed')
        self.check_setup(c);verify_digest(setup_digest(c),rproof,c['requester']);verify_digest(setup_digest(c),eproof,c['enclave'])
        if not int(c['task'],16):raise ValueError('task')
        self.context=c
        if self.role=='publishers':self.data=self.originals()
        if self.role=='requester':self.expected_hashes=[original_hash(m) for m in self.originals()]
        return {'installed':True,'program':program_hash(),'mode':'SIMULATED_ONLY_NO_HARDWARE_PROOF'}
    def originals(self):
        c=self.cfg
        return Workload(c['seed'],publishers=c['N'],candidates=max(12,c['N']),rows=c['m'],columns=c['n'],sigma=c['sigma'],smt=c['smt'],mtv=c['mtv']).cohorts()[0]
    def publish(self,index,endpoint):
        if self.role!='publishers' or index in self.reports:raise ValueError('publisher/duplicate preparation')
        c=self.context;signer=self.publishers[index]
        with self.rec.context(role='publisher',actor=signer.address,epoch=c['epoch'],task=c['task'],stage='quaeva_submission'):
            matrix=self.data[index]
            with self.timing('publisher_encoding',index):body=abi(MATRIX,[matrix])
            with self.timing('publisher_HPKE_encryption',index):blob=seal(c['enclave_enc'],body,context(c,index,'ingress'))
            store=MeasuredStorage(endpoint,self.rec);ref=store.put(blob);commitment=keccak(blob)
            with self.timing('publisher_signing',index):sig=signer.sign_digest(submission_digest(c,index,ref,commitment))
            result={'reference':ref,'commitment':commitment,'signature':sig,'ciphertext_bytes':len(blob),'publisher':signer.address,'index':index}
            self.reports[index]=result;return result
    def sign_submission(self,index,nonce,gas,gas_price):
        if self.role!='publishers' or gas>16777216:raise ValueError('publisher transaction')
        c=self.context;r=self.reports[index]
        data=keccak(text='submit(uint64,uint32,bytes,bytes32,bytes)')[:4]+abi(['uint64','uint32','bytes','bytes32','bytes'],[c['epoch'],index,r['reference'],r['commitment'],r['signature']])
        tx={'to':c['task'],'value':0,'data':data,'gas':gas,'gasPrice':gas_price,'nonce':nonce,'chainId':c['chain']}
        signed=self.publishers[index]._account.sign_transaction(tx)
        raw=getattr(signed,'raw_transaction',None)
        return bytes(raw if raw is not None else signed.rawTransaction)
    def _open(self,c,records,blobs):
        if self.role!='enclave' or c!=self.context or len(records)!=self.cfg['N'] or len(blobs)!=self.cfg['N']:raise ValueError('pinned task/cohort context')
        matrices=[]
        for i,(r,blob) in enumerate(zip(records,blobs)):
            with self.timing('enclave_CID_commitment_verification',i):
                from protocol.evidence import cid_for
                if r['reference']!=cid_for(blob) or r['commitment']!=keccak(blob):raise ValueError('committed ciphertext/CID')
            with self.timing('enclave_publisher_signature_verification',i):verify_digest(submission_digest(c,i,r['reference'],r['commitment']),r['signature'],c['workers'][i])
            with self.timing('enclave_HPKE_decryption',i):body=unseal(self.encryption,blob,context(c,i,'ingress'))
            with self.timing('enclave_decoding',i):
                matrix=checked_matrix(canonical_decode(MATRIX,body)[0],-2**31,2**31-1)
                if len(matrix)!=self.cfg['m'] or any(len(row)!=self.cfg['n'] for row in matrix):raise ValueError('shape')
            matrices.append(matrix)
        return matrices
    def evaluate(self,c,records,blobs):
        if self.validation_runs:raise ValueError('single primary evaluation; replay forbidden')
        matrices=self._open(c,records,blobs);N=self.cfg['N'];cohort=cohort_hash(records)
        from validation.relation import validate
        with self.timing('enclave_Algorithm1'):
            result=validate(dict(zip(c['workers'],matrices)),c['workers'],self.cfg['sigma'],self.cfg['smt'],self.cfg['mtv']);self.validation_runs+=1
        output=pack(result.acceptance,result.scores);flags=bytes(N);ciphers=[]
        for i in range(N):
            with self.timing('enclave_assessed_serialization',i):body=abi(ASSESSED,[matrices[i],result.acceptance[i],result.scores[i]])
            with self.timing('enclave_requester_HPKE_reencryption',i):ciphers.append(seal(c['requester_enc'],body,context(c,i,'egress',cohort)))
        with self.timing('enclave_assessment_signing'):signature=self.signer.sign_digest(assessment_digest(c,cohort,output,flags,ciphers))
        return {'context':c,'cohort':cohort,'output':output,'flags':flags,'signature':signature,'ciphertexts':ciphers,'primary_evaluations':self.validation_runs}
    def probe_ingress(self,c,records,blobs):
        with self.rec.context(trial_kind='negative_probe',stage='negative_probe'):
            self._open(c,records,blobs)
        return {'authenticated':True} # Never returns original matrices.
    def consume(self,packet):
        if self.role!='requester' or packet['context']!=self.context:raise ValueError('requester/task context')
        c=self.context;N=self.cfg['N'];ciphers=packet['ciphertexts']
        if len(ciphers)!=N or packet['flags']!=bytes(N):raise ValueError('complete assessment')
        with self.timing('requester_assessment_authentication'):verify_digest(assessment_digest(c,packet['cohort'],packet['output'],packet['flags'],ciphers),packet['signature'],c['enclave'])
        quality=unpack(packet['output'],N,self.cfg['m']);hashes=[];value=0
        for i,blob in enumerate(ciphers):
            with self.timing('requester_HPKE_decryption',i):body=unseal(self.encryption,blob,context(c,i,'egress',packet['cohort']))
            with self.timing('requester_decoding',i):matrix,A,S=canonical_decode(ASSESSED,body)
            if list(A)!=quality['acceptance'][i] or list(S)!=quality['scores'][i] or original_hash(matrix)!=self.expected_hashes[i]:raise ValueError('exact original/assessment recovery')
            hashes.append(original_hash(matrix))
            with self.timing('requester_application_consumption',i):value+=sum(sum(row)*S[x] for x,row in enumerate(matrix) if A[x])
        at=time.perf_counter_ns();self.rec.emit('milestone',operation='application_consumed',actor=c['requester'],epoch=c['epoch'],task=c['task'],checksum=value)
        return {**quality,'original_hashes':hashes,'application_value':value,'consumed_at_ns':at,'requester_pid':os.getpid()}
    def wrong_key(self,packet):
        if self.role!='requester':raise ValueError('role')
        wrong=ECC.generate(curve='Curve25519')
        unseal(wrong,packet['ciphertexts'][0],context(self.context,0,'egress',packet['cohort']))
        return {'unexpected_decryption_success':True}
    def reference(self):
        if self.role!='reference':raise ValueError('reference role')
        spec=importlib.util.spec_from_file_location('quaeva_independent_original_reference',ROOT/'RQ1 experiments/scripts/reference.py');ref=importlib.util.module_from_spec(spec);spec.loader.exec_module(ref)
        data=self.originals();q=ref.oracle(data,self.cfg['sigma'],self.cfg['smt'],self.cfg['mtv'])
        return {**q,'original_hashes':[original_hash(m) for m in data],'application_value':sum(sum(row)*q['scores'][i][x] for i,matrix in enumerate(data) for x,row in enumerate(matrix) if q['acceptance'][i][x])}
    def status(self):return {'role':self.role,'primary_evaluations':self.validation_runs,'pid':os.getpid()}

def main():
    role=Role(sys.argv[1],loads(sys.argv[2]));allowed={'identity','possession','install','publish','sign_submission','evaluate','probe_ingress','consume','wrong_key','reference','status'}
    for line in sys.stdin:
        ident=None
        try:
            start=time.perf_counter_ns();cpu=time.thread_time_ns();q=loads(line);ident=q['id'];op=q['op']
            role.rec.emit('ipc_serialization',operation='role_decode_'+op,role=role.role,start_ns=start,end_ns=time.perf_counter_ns(),cpu_thread_ns=time.thread_time_ns()-cpu,serialized_bytes=len(line.encode('utf-8')))
            if op=='shutdown':print(dumps({'id':ident,'ok':True,'value':True}),flush=True);return
            if op not in allowed:raise ValueError('operation forbidden; no private key/plaintext export')
            with role.rec.context(role=role.role,stage=op):value=getattr(role,op)(**q['args'])
            response={'id':ident,'ok':True,'value':value}
        except Exception as exc:response={'id':ident,'ok':False,'error':type(exc).__name__+': '+str(exc)}
        start=time.perf_counter_ns();cpu=time.thread_time_ns();wire=dumps(response)
        role.rec.emit('ipc_serialization',operation='role_encode_'+str(op),role=role.role,start_ns=start,end_ns=time.perf_counter_ns(),cpu_thread_ns=time.thread_time_ns()-cpu,serialized_bytes=len((wire+'\n').encode('utf-8')))
        start=time.perf_counter_ns();print(wire,flush=True)
        role.rec.emit('ipc_forwarding',operation='role_pipe_write_'+str(op),role=role.role,start_ns=start,end_ns=time.perf_counter_ns(),serialized_bytes=len((wire+'\n').encode('utf-8')))
if __name__=='__main__':main()
