"""Controlled multi-requester parameterization; original single-requester code frozen."""
import sys,os
from eth_utils import keccak
from crypto.codec import abi
from enclave.wire import loads
from experiments.baselines.tpv.worker import dumps
from experiments.baselines.hdvs_batch.quaeva_role import Role as SingleRole,delivery_digest
from experiments.baselines.tpv.quaeva_crypto import config_hash,context,seal,cohort_hash,assessment_digest,ASSESSED
from experiments.baselines.shared.runtime import pack
from experiments.instrumentation.storage import MeasuredStorage

def multi_configuration(cfg,c):
    return keccak(abi(['bytes32','address[]','bytes32[]'],[config_hash(cfg),c['recipients'],c['recipient_encs']]))
def recipient_context(c,index):return {**c,'requester':c['recipients'][index],'requester_enc':c['recipient_encs'][index]}

class Role(SingleRole):
    def check_setup(self,c):
        if c['configuration']!=multi_configuration(self.cfg,c):raise ValueError('recipient roster/configuration binding')
        super().check_setup({**c,'configuration':config_hash(self.cfg)})
    def deliver_multi(self,index,endpoint):
        if self.role!='enclave' or self.validation_runs!=1:raise ValueError('one completed shared evaluation required')
        if not hasattr(self,'deliveries'):self.deliveries=set()
        if index in self.deliveries:raise ValueError('recipient already delivered')
        c=recipient_context(self.context,index);cohort=cohort_hash(self.records);ciphers=[]
        with self.rec.context(stage='Data_Delivery',role='enclave',actor=c['requester'],requester_index=index):
            for i,matrix in enumerate(self.opened):
                body=abi(ASSESSED,[matrix,self.result.acceptance[i],self.result.scores[i]])
                with self.timing('enclave_requester_HPKE_reencryption',i):ciphers.append(seal(c['requester_enc'],body,context(c,i,'egress',cohort)))
            output=pack(self.result.acceptance,self.result.scores);flags=bytes(self.cfg['N'])
            with self.timing('enclave_assessment_signing'):signature=self.signer.sign_digest(assessment_digest(c,cohort,output,flags,ciphers))
            packet={'context':c,'cohort':cohort,'output':output,'flags':flags,'signature':signature,'ciphertexts':ciphers,'primary_evaluations':1}
            body=dumps(packet).encode('utf8')
            with self.timing('enclave_delivery_IPFS_publication'):ref=MeasuredStorage(endpoint,self.rec).put(body)
            sig=self.signer.sign_digest(delivery_digest(c,ref));self.deliveries.add(index)
        return {'reference':ref,'signature':sig,'bytes':len(body),'ciphertext_bytes':sum(map(len,ciphers))}

def main():
    role=Role(sys.argv[1],loads(sys.argv[2]));allowed={'identity','possession','install','publish','sign_submission','retrieve_one','evaluate_only','deliver_multi','receive','reference','status'}
    for line in sys.stdin:
        ident=None
        try:
            q=loads(line);ident=q['id'];op=q['op']
            if op=='shutdown':print(dumps({'id':ident,'ok':True,'value':True}),flush=True);return
            if op not in allowed:raise ValueError('operation forbidden')
            result=getattr(role,op)(**q['args']);response={'id':ident,'ok':True,'value':result}
        except Exception as exc:response={'id':ident,'ok':False,'error':type(exc).__name__+': '+str(exc)}
        print(dumps(response),flush=True)
if __name__=='__main__':main()
