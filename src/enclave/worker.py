"""Separate-process finalized worker. No chain RPC, key import/export or legacy tickets."""
from dataclasses import replace
import os,secrets,sys,json
from eth_utils import keccak
from crypto.codec import Signer,abi
from crypto.task_gdh import TaskParticipant
from validation.relation import validate
from .service import ServiceDomain
from .identity import MODE,CONFIG,measurement
from .wire import dumps,loads

class Worker:
    def __init__(self,authority,registry_domain=None,registry_state=None,rpc_url=None,broker=None,application_artifacts=None):
        self.domain=ServiceDomain(**registry_domain) if registry_domain else ServiceDomain(1337,'0x'+'55'*20)
        self.enrollment=Signer();self.result_signer=self.enrollment
        from Crypto.PublicKey import ECC
        self.encryption_private=ECC.generate(curve='Curve25519')
        self.encryption_public=self.encryption_private.public_key().export_key(format='raw')
        self.key_results={};self.key_mismatches={}
        self.boot=secrets.token_bytes(32);self.measurement=measurement()
        self.task_keys=TaskParticipant(self.enrollment.address)
        self.task_views={};self.evidence_views={};self.evidence_cohorts={}
        self.runtime_claims={};self.runtime_results={};self.validation_runs=0

    def identity(self):return {'mode':MODE,'enrollment_key':self.enrollment.address,'result_key':self.result_signer.address,'signing_public_key':self.enrollment.public_key,'boot':self.boot,'measurement':self.measurement,'config':CONFIG,'pid':os.getpid()}

    def service_identity_registration(self,sp,nonce):
        from protocol.foundations import simulated_identity_message
        domain=self.domain
        key=self.enrollment.public_key
        message=simulated_identity_message(domain.chain_id,domain.contract,sp,key,nonce)
        return {'mode':MODE,'public_key':key,'signature':bytes(self.enrollment._account.sign_message(message).signature)}

    def encryption_key_registration(self,sp,version):
        from crypto.key_dispute import encryption_key_digest
        if version<1:raise ValueError('registered service version')
        digest=encryption_key_digest(self.domain.chain_id,self.domain.contract,sp,version,self.encryption_public)
        return {'public_key':self.encryption_public,'signature':self.enrollment.sign_digest(digest)}

    def task_context(self,context):
        from eth_utils import to_checksum_address
        task=to_checksum_address(context['task']);cfg=context['config']
        key,signer,version,mode=context['identity']
        if (to_checksum_address(context['broker'])!=self.domain.contract
                or context['chain_id']!=self.domain.chain_id or signer!=self.enrollment.address
                or bytes(key)!=self.enrollment.public_key or bytes(context['encryption_key'])!=self.encryption_public or version<1 or mode!=2 or not int(task,16)):
            raise ValueError('SP relay pinned identity/domain')
        old=self.task_views.get(task)
        immutable=lambda c:tuple((k,v) for k,v in c.items() if k!='subscribers')
        if old and (immutable(old['config'])!=immutable(cfg) or old['identity']!=context['identity']
                    or context['attempt']<old['attempt'] or context['timestamp']<old['timestamp']):
            raise ValueError('SP relay changed pinned context')
        if old and old['attempt']==context['attempt'] and old['rejected'] and not context['rejected']:
            raise ValueError('rejected attempt cannot revive')
        if old and old['attempt']==context['attempt']:
            if old['pending'] and context['pending'] and old['challenge']!=context['challenge']:raise ValueError('recorded pending dispute changed')
            if old['reference'] and not context['terminated'] and (old['reference']!=context['reference'] or old['hashes']!=context['hashes'] or old['roster']!=context['roster'] or old['public_values']!=context['public_values']):
                raise ValueError('committed setup context changed')
            if old['active'] and (not context['active'] or old['config']['subscribers']!=cfg['subscribers']):
                raise ValueError('active sensing roster changed')
        for local_task,attempt in tuple(self.task_keys._attempts):
            if local_task!=task:continue
            if attempt<context['attempt'] or context['terminated'] or (context['rejected'] and context['timestamp']>=cfg['setupEnd']):
                self.task_keys._attempts.pop((local_task,attempt),None)
                self.key_mismatches.pop((local_task,attempt),None)
            elif attempt==context['attempt'] and context['rejected']:
                self.task_keys.reject(task,attempt,retain_exponent=context['challenge'][1]==self.enrollment.address)
        if 'evidence_epoch' in context:
            index=context['evidence_epoch'];scope=(task,context['attempt'],index)
            frozen=(context['evidence_state'],(context['aggregate_cid'],context['records']))
            if context['evidence_state'] not in (1,2):raise ValueError('evidence not frozen')
            if scope in self.evidence_views and self.evidence_views[scope]!=frozen:raise ValueError('frozen records changed')
            self.evidence_views[scope]=frozen
        self.task_views[task]=context
        return True

    def _task_view(self,task,setup=False):
        from eth_utils import to_checksum_address
        view=self.task_views.get(to_checksum_address(task))
        if view is None:raise ValueError('SP authoritative context required')
        if setup and (view['rejected'] or view['terminated'] or view['timestamp']>=view['config']['setupEnd']):
            raise ValueError('rejected/terminated/expired setup')
        return view

    def _task_setup(self,view):
        from crypto.task_gdh import Setup
        cfg=view['config'];ns=len(cfg['subscribers'])
        return Setup(view['task'],view['attempt'],cfg['serviceProvider'],tuple(cfg['subscribers']),
                     tuple(view['roster'][ns:-1]),self.enrollment.address,tuple(view['public_values']))

    def task_dh_public(self,task):
        from crypto.task_gdh import enclave_dh_digest
        view=self._task_view(task,setup=True);attempt=view['attempt'];task=view['task']
        value=self.task_keys.public(task,attempt)
        if view['enclave_dh'] and view['enclave_dh']!=value:raise ValueError('registered enclave DH mismatch')
        return {'public':value,'signature':self.enrollment.sign_digest(enclave_dh_digest(task,attempt,value))}

    def task_gdh_accept(self,task,attempt,blob):
        from protocol.evidence import cid_for
        view=self._task_view(task,setup=True)
        if view['attempt']!=attempt or not view['reference'] or cid_for(blob)!=view['reference']:
            raise ValueError('wrong attempt/registered group information')
        checked=self.task_keys.accept_information(self._task_setup(view),blob,view['hashes'])
        self.key_mismatches[(view['task'],attempt)]=tuple(f['group'] for f in checked.get('failures',[]) if f['reason']=='MASTER_HASH_MISMATCH')
        return checked

    def task_gdh_status(self,task,attempt):
        view=self._task_view(task)
        return self.task_keys.status(view['task'],attempt)

    def verify_key_dispute(self,task,attempt,group,blob):
        from crypto.key_dispute import exponent_aad,open_exponent,dispute_context,result_body,ExponentEvidenceError
        from crypto.task_gdh import decode_information
        from crypto.parameters import P,G,element,fixed
        from protocol.evidence import cid_for
        view=self._task_view(task);d=view['challenge'];scope=(view['task'],attempt,group)
        if (attempt!=view['attempt'] or not view['rejected'] or not view['pending'] or view['terminated']
                or d[3]!=group or d[9] or view['timestamp']>=view['config']['setupEnd']):
            raise ValueError('authoritative pending rejected dispute required')
        if d[7]!=view['reference'] or cid_for(blob)!=d[7] or d[6]!=view['hashes'][group]:raise ValueError('committed dispute evidence')
        setup=self._task_setup(view);records=decode_information(setup,blob,view['hashes'])
        if d[2]!=setup.controller or bytes(d[4])!=setup.public(d[1]) or bytes(d[5])!=setup.public(d[2]):raise ValueError('relayed dispute public context')
        index,members,values,commitment=records[group]
        if members[0].lower()!=d[2].lower() or d[1].lower() not in [m.lower() for m in members[1:]]:raise ValueError('dispute group context')
        context=dispute_context(view['task'],attempt,view['identity'][2],d)
        if scope in self.key_results:
            saved_context,reply=self.key_results[scope]
            if saved_context!=context:raise ValueError('dispute evidence changed')
            return reply
        enclave_challenge=d[0]==view['config']['serviceProvider'];unsupported=False;exponent=None
        if enclave_challenge:
            if d[1]!=self.enrollment.address or d[8]:raise ValueError('enclave dispute identity')
            if group not in self.key_mismatches.get((view['task'],attempt),()):raise ValueError('no genuine enclave mismatch detected')
            state=self.task_keys._attempts.get((view['task'],attempt))
            if state is None or not state.rejected or state.public!=d[4]:raise ValueError('rejected local exponent unavailable')
            exponent=state.exponent
        else:
            if d[0]!=d[1] or len(d[8])!=432:raise ValueError('recorded participant ciphertext context')
            private=self.encryption_private
            if private is None or not private.has_private() or private.curve!='Curve25519' or private.public_key().export_key(format='raw')!=bytes(view['encryption_key']):
                raise ValueError('pinned private encryption key unavailable')
            aad=exponent_aad(self.domain.chain_id,self.domain.contract,view['task'],attempt,group,d[1],d[2],view['identity'][2])
            try:
                plaintext=open_exponent(private,d[8],aad)
            except ExponentEvidenceError:
                unsupported=True
            else:
                exponent=int.from_bytes(plaintext,'big');del plaintext
        try:
            if exponent is not None:
                unsupported=pow(G,exponent,P)!=element(d[4],public=True)
                if not unsupported:
                    pair=pow(element(d[5],public=True),exponent,P)
                    slot=[m.lower() for m in members].index(d[1].lower())-1
                    master=pow(element(values[slot]),pair,P)
                    unsupported=keccak(fixed(master))==commitment
                    del pair,master
            if enclave_challenge and unsupported:raise ValueError('unexpected enclave verification inconsistency')
            outcome=1 if unsupported else 2
            body=result_body(self.domain.chain_id,self.domain.contract,context,outcome)
            reply={'body':body,'signature':self.enrollment.sign_digest(keccak(body))}
            self.key_results[scope]=(context,reply)
            return reply
        finally:
            del exponent
            self.task_keys._attempts.pop((view['task'],attempt),None)
            self.key_mismatches.pop((view['task'],attempt),None)

    def task_evidence_process(self,task,e,blobs):
        from protocol.evidence_workflow import open_cohort
        view=self._task_view(task)
        if not view['active'] or view['terminated'] or view['rejected']:raise ValueError('sensing context unavailable')
        scope=(view['task'],view['attempt'],e)
        state,(aggregate,rows)=self.evidence_views[scope]
        from protocol.evidence_workflow import FrozenRecords
        records=FrozenRecords(rows,aggregate)
        if state!=1:return {'ok':False,'status':'INCOMPLETE','failures':[]}
        setup=self._task_setup(view);epoch=view['config']['epochs'][e]
        result,matrices=open_cohort(setup,epoch,records,blobs,lambda group:self.task_keys.master(setup,group))
        if result['ok']:self.evidence_cohorts[scope]=matrices
        else:self.evidence_cohorts.pop(scope,None)
        return result  # No decrypted matrix, EMK, TMK, mask, score or signed numerical result.

    def accept_claim(self,task,e,body,digest,challenge_end):
        from protocol.claim import Claim
        from crypto.reports import Header
        view=self._task_view(task);setup=self._task_setup(view);epoch=view['config']['epochs'][e]
        if not view['active'] or view['terminated'] or view['rejected']:raise ValueError('inactive claim context')
        if self.evidence_views[(view['task'],view['attempt'],e)][0]!=1:raise ValueError('claim requires complete frozen evidence')
        context=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],epoch[5],epoch[6]).context()
        claim=Claim.decode(body).validate(context,setup.subscribers[e%len(setup.subscribers)],len(setup.publishers),epoch[5])
        if claim.digest!=digest or challenge_end>epoch[3]+epoch[4] or challenge_end<=view['timestamp']:raise ValueError('accepted claim digest/deadline')
        scope=(view['task'],view['attempt'],e)
        if scope in self.runtime_claims and self.runtime_claims[scope]!=(claim,challenge_end):raise ValueError('accepted claim immutable')
        self.runtime_claims[scope]=(claim,challenge_end)
        return True

    def verify_epoch(self,task,e,blobs):
        from protocol.adjudication import VerificationResult,VALID,INVALID_INPUT,ExecutionFailure
        view=self._task_view(task);scope=(view['task'],view['attempt'],e)
        claim,deadline=self.runtime_claims[scope]
        if scope in self.runtime_results:
            result=self.runtime_results[scope]
            return {'body':result.body(),'signature':result.signature}
        if view['timestamp']>=deadline:raise ExecutionFailure('mandatory verification missed the challenge deadline')
        processed=self.task_evidence_process(task,e,blobs)
        aggregate,rows=self.evidence_views[scope][1]
        from protocol.evidence_workflow import FrozenRecords
        records=FrozenRecords(rows,aggregate);setup=self._task_setup(view);epoch=view['config']['epochs'][e]
        if processed['ok']:
            matrices=self.evidence_cohorts[scope]
            actual=validate(dict(zip(setup.publishers,matrices)),setup.publishers,epoch[8],epoch[9],epoch[10])
            self.validation_runs+=1
            result=VerificationResult(claim.context,view['identity'][2],claim.digest,VALID,actual.acceptance,actual.scores,(0,)*len(records))
        else:
            if any(f['status']!='INVALID_AUTHENTICATED' for f in processed['failures']):
                raise ExecutionFailure('required authoritative evidence or retained key unavailable')
            flags=tuple(int(any(f['publisher']==p for f in processed['failures'])) for p in setup.publishers)
            if not any(flags):raise ExecutionFailure('no authenticated evidence defect established')
            defects=tuple((i,records.aggregate_cid,records[i][2]) for i,v in enumerate(flags) if v)
            result=VerificationResult(claim.context,view['identity'][2],claim.digest,INVALID_INPUT,(),(),flags,defects)
        result=replace(result,signature=self.enrollment.sign_digest(keccak(result.body())))
        self.runtime_results[scope]=result
        return {'body':result.body(),'signature':result.signature}

    def publisher_response(self,task,e,publisher):
        from eth_utils import to_checksum_address
        from protocol.adjudication import VALID,VERIFY_TYPES,ExecutionFailure
        view=self._task_view(task);scope=(view['task'],view['attempt'],e)
        if view['timestamp']>=self.runtime_claims[scope][1]:raise ValueError('assurance window expired')
        result=self.runtime_results.get(scope)
        if result is None:raise ExecutionFailure('mandatory verification has not completed')
        setup=self._task_setup(view);index=setup.publishers.index(to_checksum_address(publisher))
        A=result.acceptance[index] if result.outcome==VALID else ()
        S=result.scores[index] if result.outcome==VALID else ()
        body=abi(VERIFY_TYPES,['VERIFY',result.context,result.version,result.claim,publisher,result.outcome,A,S])
        return {'body':body,'signature':self.enrollment.sign_digest(keccak(body))}

    def status(self):
        return {'pid':os.getpid(),'mode':MODE,'validation_runs':self.validation_runs,'completed':len(self.runtime_results)}

OPERATIONS={'identity','service_identity_registration','task_dh_public','task_gdh_accept','task_gdh_status','task_context','task_evidence_process','encryption_key_registration','verify_key_dispute','accept_claim','verify_epoch','publisher_response','status'}

def main():
    worker=Worker(sys.argv[1],**(json.loads(sys.argv[2]) if len(sys.argv)>2 else {}))
    for line in sys.stdin:
        request_id=None
        try:
            request=loads(line);request_id=request['id'];op=request['op']
            if op=='shutdown':print(dumps({'id':request_id,'ok':True,'value':True}),flush=True);return
            if op not in OPERATIONS:raise ValueError('operation forbidden; no key import/export')
            result=getattr(worker,op)(**request['args']);response={'id':request_id,'ok':True,'value':result}
        except Exception as exc:response={'id':request_id,'ok':False,'error':type(exc).__name__+': '+str(exc)}
        print(dumps(response),flush=True)


if __name__=='__main__':main()
