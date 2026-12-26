"""Sequential/IPFS-controlled QuaEva; historical direct role remains unchanged."""
import sys,time,secrets
from eth_utils import keccak
from crypto.codec import abi,canonical_decode,verify_digest
from crypto.mask import checked_matrix
from protocol.evidence import cid_for
from enclave.wire import loads
from experiments.baselines.tpv.worker import dumps
from experiments.baselines.tpv.quaeva_role import Role as DirectRole
from experiments.baselines.tpv.quaeva_crypto import *
from experiments.baselines.shared.runtime import pack,unpack
from experiments.instrumentation.storage import MeasuredStorage

def delivery_digest(c,ref):
    return keccak(abi(['string','uint256','address','uint64','address','bytes'],['QUAEVA-CONTROLLED-IPFS-DELIVERY-V1',c['chain'],c['task'],c['epoch'],c['requester'],ref]))

class Role(DirectRole):
    def publish(self,index,endpoint):
        if self.role!='publishers' or index in self.reports:raise ValueError('publisher/duplicate')
        c=self.context;signer=self.publishers[index]
        with self.rec.context(role='publisher',actor=signer.address,stage='Data_Submission'):
            with self.timing('publisher_encoding',index):body=abi(MATRIX,[self.data[index]])
            with self.timing('publisher_HPKE_encryption',index):blob=seal(c['enclave_enc'],body,context(c,index,'ingress'))
            ref=cid_for(blob);commit=keccak(blob)
            with self.timing('publisher_signing',index):sig=signer.sign_digest(submission_digest(c,index,ref,commit))
            with self.timing('publisher_IPFS_publication',index):assert MeasuredStorage(endpoint,self.rec).put(blob)==ref
            r={'reference':ref,'commitment':commit,'signature':sig,'ciphertext_bytes':len(blob),'publisher':signer.address,'index':index}
            self.reports[index]=r;return r
    def retrieve_one(self,index,record,endpoint):
        if self.role!='enclave' or index!=len(getattr(self,'opened',[])):raise ValueError('sequential enclave retrieval')
        c=self.context
        with self.rec.context(stage='Data_Validation',actor=c['enclave'],role='enclave'):
            with self.timing('enclave_IPFS_retrieval',index):blob=MeasuredStorage(endpoint,self.rec).get(record['reference'])
            if keccak(blob)!=record['commitment']:raise ValueError('ciphertext commitment')
            with self.timing('enclave_publisher_signature_verification',index):verify_digest(submission_digest(c,index,record['reference'],record['commitment']),record['signature'],c['workers'][index])
            with self.timing('enclave_HPKE_decryption',index):body=unseal(self.encryption,blob,context(c,index,'ingress'))
            with self.timing('enclave_decoding',index):matrix=checked_matrix(canonical_decode(MATRIX,body)[0],-2**31,2**31-1)
            if len(matrix)!=self.cfg['m'] or any(len(row)!=self.cfg['n'] for row in matrix):raise ValueError('shape')
        if not hasattr(self,'opened'):self.opened=[];self.records=[]
        self.opened.append(matrix);self.records.append(record)
        return {'index':index,'retrieved_bytes':len(blob),'authenticated':True}
    def evaluate_only(self):
        if self.role!='enclave' or self.validation_runs or len(self.opened)!=self.cfg['N']:raise ValueError('complete cohort/once')
        from validation.relation import validate
        with self.timing('enclave_Algorithm1'):
            self.result=validate(dict(zip(self.context['workers'],self.opened)),self.context['workers'],self.cfg['sigma'],self.cfg['smt'],self.cfg['mtv']);self.validation_runs+=1
        return {'acceptance':[list(x) for x in self.result.acceptance],'scores':[list(x) for x in self.result.scores],'evaluations':self.validation_runs}
    def deliver(self,endpoint):
        if self.role!='enclave' or self.validation_runs!=1 or hasattr(self,'delivered'):raise ValueError('delivery')
        c=self.context;cohort=cohort_hash(self.records);ciphers=[]
        with self.rec.context(stage='Data_Delivery',role='enclave',actor=c['requester']):
            for i,matrix in enumerate(self.opened):
                body=abi(ASSESSED,[matrix,self.result.acceptance[i],self.result.scores[i]])
                with self.timing('enclave_requester_HPKE_reencryption',i):ciphers.append(seal(c['requester_enc'],body,context(c,i,'egress',cohort)))
            output=pack(self.result.acceptance,self.result.scores);flags=bytes(self.cfg['N'])
            with self.timing('enclave_assessment_signing'):sig=self.signer.sign_digest(assessment_digest(c,cohort,output,flags,ciphers))
            self.packet={'context':c,'cohort':cohort,'output':output,'flags':flags,'signature':sig,'ciphertexts':ciphers,'primary_evaluations':1}
            body=dumps(self.packet).encode('utf8')
            with self.timing('enclave_delivery_IPFS_publication'):ref=MeasuredStorage(endpoint,self.rec).put(body)
            signature=self.signer.sign_digest(delivery_digest(c,ref));self.delivered=True
        return {'reference':ref,'signature':signature,'bytes':len(body),'ciphertext_bytes':sum(map(len,ciphers))}
    def receive(self,reference,endpoint):
        if self.role!='requester':raise ValueError('role')
        with self.rec.context(stage='Data_Delivery',role='requester',actor=self.context['requester']):
            with self.timing('requester_IPFS_retrieval'):packet=loads(MeasuredStorage(endpoint,self.rec).get(reference).decode('utf8'))
            c=self.context
            if packet['context']!=c or len(packet['ciphertexts'])!=self.cfg['N']:raise ValueError('pinned delivery')
            verify_digest(assessment_digest(c,packet['cohort'],packet['output'],packet['flags'],packet['ciphertexts']),packet['signature'],c['enclave'])
            quality=unpack(packet['output'],self.cfg['N'],self.cfg['m']);hashes=[]
            for i,blob in enumerate(packet['ciphertexts']):
                with self.timing('requester_HPKE_decryption',i):plain=unseal(self.encryption,blob,context(c,i,'egress',packet['cohort']))
                matrix,A,S=canonical_decode(ASSESSED,plain)
                if list(A)!=quality['acceptance'][i] or list(S)!=quality['scores'][i] or original_hash(matrix)!=self.expected_hashes[i]:raise ValueError('original recovery')
                hashes.append(original_hash(matrix))
            self.received=packet
        return {**quality,'original_hashes':hashes}
    def benchmarks(self):
        # Separate warmup and ten fresh-randomness observations; not workflow replicates.
        from validation.relation import validate
        if self.role=='enclave':
            data=dict(zip(self.context['workers'],self.opened))
            for rep in range(-1,10):
                with self.rec.context(trial_kind='warmup' if rep<0 else 'microbenchmark',repetition=rep,stage='Algorithm1_Benchmark'):
                    with self.timing('Algorithm1'):validate(data,self.context['workers'],self.cfg['sigma'],self.cfg['smt'],self.cfg['mtv'])
            for rep in range(-1,10):
                i=0;aad=context(self.context,i,'ingress');body=abi(MATRIX,[self.opened[i]])
                with self.rec.context(trial_kind='warmup' if rep<0 else 'microbenchmark',repetition=rep,stage='Crypto_Benchmark'):
                    with self.timing('HPKE_encrypt'):blob=seal(self.context['enclave_enc'],body,aad)
                    with self.timing('HPKE_decrypt'):assert unseal(self.encryption,blob,aad)==body
        if self.role=='publishers':
            for rep in range(-1,10):
                digest=keccak(secrets.token_bytes(32));signer=self.publishers[rep%len(self.publishers)]
                with self.rec.context(trial_kind='warmup' if rep<0 else 'microbenchmark',repetition=rep,stage='Signature_Benchmark'):
                    with self.timing('secp256k1_sign'):sig=signer.sign_digest(digest)
                    with self.timing('secp256k1_verify'):verify_digest(digest,sig,signer.address)
        return {'measured_repetitions':10,'warmups':1}
    def modified_ciphertext(self):
        if self.role!='enclave':raise ValueError('role')
        # Direct AEAD probe on a fresh legitimate ciphertext; not a CID-only rejection.
        aad=context(self.context,0,'ingress');blob=seal(self.context['enclave_enc'],abi(MATRIX,[self.opened[0]]),aad)
        wrong=blob[:-1]+bytes([blob[-1]^1])
        try:unseal(self.encryption,wrong,aad)
        except ValueError:return {'AEAD_rejects_modified_ciphertext':True}
        raise AssertionError('modified ciphertext accepted')

def main():
    role=Role(sys.argv[1],loads(sys.argv[2]));allowed={'identity','possession','install','publish','sign_submission','retrieve_one','evaluate_only','deliver','receive','benchmarks','modified_ciphertext','reference','status'}
    for line in sys.stdin:
        ident=None
        try:
            q=loads(line);ident=q['id'];op=q['op']
            if op=='shutdown':print(dumps({'id':ident,'ok':True,'value':True}),flush=True);return
            if op not in allowed:raise ValueError('operation forbidden')
            value=getattr(role,op)(**q['args']);response={'id':ident,'ok':True,'value':value}
        except Exception as exc:response={'id':ident,'ok':False,'error':type(exc).__name__+': '+str(exc)}
        print(dumps(response),flush=True)
if __name__=='__main__':main()
