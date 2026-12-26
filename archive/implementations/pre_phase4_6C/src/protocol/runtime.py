"""Minimal accepted-claim workflow, signed comparison, assurance and pinned worker lifetime."""
from protocol.deployment import transaction_gas
from time import perf_counter
from dataclasses import dataclass
from eth_utils import keccak,to_checksum_address
from crypto.reports import Header
from crypto.codec import verify_digest,canonical_decode,abi
from validation.relation import validate,ValidationResult
from .claim import Claim,OUTPUT_TYPES,unpack_output
from .adjudication import VerificationResult,VALID,INVALID_INPUT,ExecutionFailure,needs_adjudication,publisher_request_digest
from .evidence_workflow import open_cohort,recover_epoch,read_epoch,retrieve_blobs
from .key_setup import read_setup

class ContractIntegrationBlocked(RuntimeError):pass


def require_runtime(contract):
    if not {'uploadResult','epochClaim','adjudicate','finalizeEpoch'}<={a.get('name') for a in contract.abi}:
        raise ContractIntegrationBlocked('runtime ABI unavailable; no accepted claim or adjudication is simulated')


def mark(events,event,task,e,actor=None):
    if events is not None:events.append({'event':event,'task':task,'epoch_index':e,'actor':actor,'at':perf_counter()})


@dataclass(frozen=True)
class RecoveredEpoch:
    context:bytes
    originals:tuple


def recover_subscriber_epoch(participant,web3,broker,task,e,storage,events=None):
    """Original recovery has no claim, verifier or settlement dependency."""
    _,cfg,setup,state,records=read_epoch(web3,broker,task,e)
    if participant.address not in setup.subscribers or state!=1:raise ExecutionFailure('complete authorized cohort required')
    blobs=retrieve_blobs(storage,records);mark(events,'evidence_retrieved',task,e,participant.address)
    result,matrices=open_cohort(setup,cfg['epochs'][e],records,blobs,lambda group:participant.master(setup,group))
    if not result['ok']:raise ExecutionFailure('complete authenticated originals unavailable')
    originals=recover_epoch(participant,setup,cfg['epochs'][e],matrices);mark(events,'data_recovered',task,e,participant.address)
    epoch=cfg['epochs'][e];context=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],epoch[5],epoch[6]).context()
    return RecoveredEpoch(context,originals)


def assess_epoch(participant,web3,broker,task,e,storage,consume=None,events=None,recovered=None):
    """Assigned validator computes on transformed data; other consumers read its initial claim."""
    c,cfg,setup,state,records=read_epoch(web3,broker,task,e)
    if participant.address not in setup.subscribers:raise ValueError('authorized subscriber required')
    epoch=cfg['epochs'][e];N=len(setup.publishers);m=epoch[5]
    context=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],m,epoch[6]).context()
    validator=setup.subscribers[e%len(setup.subscribers)]
    if participant.address!=validator:
        cached=recovered if recovered is not None else recover_subscriber_epoch(participant,web3,broker,task,e,storage,events)
        if cached.context!=context:raise ValueError('recovered-data task/epoch context')
        originals=cached.originals
        claim,_=read_claim(c,cfg,setup,e,pending=False)
        mark(events,'initial_quality_available',task,e,participant.address)
        if consume is not None:
            consume(originals,ValidationResult(setup.publishers,claim.acceptance,claim.scores))
            mark(events,'application_consumed',task,e,participant.address)
        return None,originals
    if state!=1:raise ExecutionFailure('complete frozen cohort required')
    blobs=retrieve_blobs(storage,records);mark(events,'evidence_retrieved',task,e,participant.address)
    result,matrices=open_cohort(setup,epoch,records,blobs,lambda group:participant.master(setup,group))
    if not result['ok']:
        failures=result.get('failures',[])
        if not failures or any(f['status']!='INVALID_AUTHENTICATED' for f in failures):
            raise ExecutionFailure('complete authoritative evidence required for assessment')
        flags=tuple(int(any(f.get('publisher')==p for f in failures)) for p in setup.publishers)
        if not any(flags):raise ExecutionFailure('no authenticated publisher defect established')
        A=S=tuple((0,)*m for _ in range(N));originals=None
    else:
        actual=validate(dict(zip(setup.publishers,matrices)),setup.publishers,epoch[8],epoch[9],epoch[10])
        A,S,flags=actual.acceptance,actual.scores,(0,)*N
        mark(events,'initial_quality_assessed',task,e,participant.address)
        originals=recover_epoch(participant,setup,epoch,matrices);mark(events,'data_recovered',task,e,participant.address)
        if consume is not None:
            consume(originals,actual);mark(events,'application_consumed',task,e,participant.address)
    return Claim(context,validator,A,S,flags),originals


def read_claim(contract,cfg,setup,e,pending=True):
    require_runtime(contract)
    encoded,digest,deadline,state,incorrect,authoritative=contract.functions.epochClaim(e).call()
    if (pending and state!=1) or (not pending and state not in (1,2,3,4)):raise ExecutionFailure('initial claim unavailable')
    outputs=unpack_output(encoded,len(setup.publishers),cfg['epochs'][e][5])
    epoch=cfg['epochs'][e]
    context=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],epoch[5],epoch[6]).context()
    claim=Claim(context,setup.subscribers[e%len(setup.subscribers)],*outputs).validate(context,setup.subscribers[e%len(setup.subscribers)],len(setup.publishers),epoch[5])
    if claim.digest!=bytes(digest):raise ValueError('on-chain claim digest conformance')
    return claim,deadline


def submit_claim(web3,broker,task,e,claim,subscriber,events=None):
    """Subscriber-owned transaction; SP independent verification is a separate required operation."""
    c,cfg,setup,_,records=read_epoch(web3,broker,task,e);require_runtime(c)
    if to_checksum_address(subscriber)!=claim.validator:raise ValueError('assigned subscriber sender')
    epoch=cfg['epochs'][e]
    context=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],epoch[5],epoch[6]).context()
    claim.validate(context,c.functions.assignedValidator(e).call(),len(records),epoch[5])
    tx=c.functions.uploadResult(setup.attempt,e,abi(OUTPUT_TYPES,claim.outputs())).transact({'from':subscriber,'gas':transaction_gas(web3)})
    receipt=web3.eth.wait_for_transaction_receipt(tx)
    if receipt.status!=1:raise ExecutionFailure('claim transaction unsuccessful')
    mark(events,'claim_submitted',task,e,subscriber)
    return receipt


class WorkerPool:
    def __init__(self):self.workers={};self.tasks={};self.contracts={}
    def add(self,worker):
        if worker.address in self.workers and self.workers[worker.address] is not worker:raise ValueError('identity already routed')
        self.workers[worker.address]=worker
    def bind(self,web3,broker,task):
        c,cfg,signer=read_setup(web3,broker,task);task=c.address
        until=max(e[3]+e[4] for e in cfg['epochs'])
        if task in self.tasks and self.tasks[task][0]!=signer:raise ValueError('task-pinned identity changed')
        self.tasks[task]=(signer,until);self.contracts[task]=(c,len(cfg['epochs']))
        return self.for_task(task)
    def for_task(self,task):
        signer,_=self.tasks[to_checksum_address(task)];worker=self.workers.get(signer)
        if worker is None or worker.process.poll() is not None:raise ExecutionFailure('task-pinned worker unavailable; no recovery or migration')
        return worker
    def release(self,task,now):
        task=to_checksum_address(task)
        if now<self.tasks[task][1]:raise ValueError('verification/adjudication retention period')
        c,epochs=self.contracts[task]
        if any(c.functions.epochClaim(e).call()[3]<2 for e in range(epochs)):raise ValueError('pending epoch verification/disposition')
        del self.tasks[task];del self.contracts[task]  # Keep workers serving other pinned tasks.


class RuntimeService:
    def __init__(self,web3,broker,storage,pool,events=None):
        self.web3=web3;self.broker=broker;self.storage=storage;self.pool=pool;self.events=events;self.results={};self.receipts=[]
    def process_epoch(self,task,e):
        mark(self.events,'independent_verification_started',task,e)
        c,cfg,setup,state,records=read_epoch(self.web3,self.broker,task,e)
        claim,deadline=read_claim(c,cfg,setup,e)
        worker=self.pool.bind(self.web3,self.broker,task)
        if self.web3.eth.get_block('latest').timestamp>=deadline:raise ExecutionFailure('mandatory verification deadline missed')
        worker.accept_claim(task,e,claim,deadline)
        try:wire=worker.verify_epoch(task,e,retrieve_blobs(self.storage,records))
        except (ValueError,RuntimeError) as exc:raise ExecutionFailure('mandatory independent verification unsuccessful') from exc
        result=VerificationResult.decode(wire['body'],wire['signature'])
        result.validate(claim,c.functions.enclaveIdentity().call()[2],worker.address,records,cfg['epochs'][e][5])
        self.results[(c.address,e)]=(claim,result)
        mark(self.events,'independent_verification_completed',task,e)
        if needs_adjudication(claim,result):
            tx=c.functions.adjudicate(setup.attempt,e,result.body(),result.signature).transact({'from':cfg['serviceProvider'],'gas':transaction_gas(self.web3)})
            receipt=self.web3.eth.wait_for_transaction_receipt(tx)
            if receipt.status!=1:raise ExecutionFailure('required atomic SP adjudication unsuccessful')
            self.receipts.append(('invalid_input_adjudication' if result.outcome==INVALID_INPUT else 'valid_mismatch_adjudication',receipt))
            mark(self.events,'adjudicated',task,e)
            mark(self.events,'finalized',task,e)
        return result
    def process_accepted_claims(self,task):
        c,cfg,_=read_setup(self.web3,self.broker,task);require_runtime(c)
        # Every accepted claim, including matching ones: no publisher complaint condition.
        for e in range(len(cfg['epochs'])):
            if c.functions.epochClaim(e).call()[3]==1:self.process_epoch(task,e)
    def publisher_assurance(self,task,e,publisher,request_signature):
        c,cfg,setup,state,records=read_epoch(self.web3,self.broker,task,e);require_runtime(c)
        cached=self.results.get((c.address,e))
        if cached is None:claim,deadline=read_claim(c,cfg,setup,e)
        else:
            claim,result=cached
            accepted=c.functions.epochClaim(e).call();deadline=accepted[2]
            if bytes(accepted[1])!=claim.digest:raise ValueError('retained accepted claim changed')
        publisher=to_checksum_address(publisher)
        if publisher not in setup.publishers or self.web3.eth.get_block('latest').timestamp>=deadline:raise ValueError('publisher assurance eligibility/window')
        verify_digest(publisher_request_digest(claim.context,claim.digest,publisher),request_signature,publisher)
        if cached is None:self.process_epoch(task,e)
        return self.pool.for_task(task).publisher_response(task,e,publisher)
    def finalize_epoch(self,task,e):
        c,cfg,_=read_setup(self.web3,self.broker,task);require_runtime(c)
        if c.functions.epochClaim(e).call()[3]==1:
            record=self.results.get((c.address,e))
            if record is None or record[1].outcome!=VALID or needs_adjudication(*record):raise ExecutionFailure('matching independent verification required before ordinary finalization')
        tx=c.functions.finalizeEpoch(e).transact({'from':cfg['serviceProvider'],'gas':transaction_gas(self.web3)})
        receipt=self.web3.eth.wait_for_transaction_receipt(tx)
        if receipt.status!=1:raise ExecutionFailure('epoch finalization unsuccessful')
        self.receipts.append(('ordinary_or_deadline_finalization',receipt))
        mark(self.events,'ordinary_finalization',task,e)
        mark(self.events,'finalized',task,e)
        return receipt


def authoritative_outputs(contract,cfg,e):
    """Recover exact zero fallback lazily; compact defect storage is not a reduced cohort."""
    encoded,_,_,state,_,corrected=contract.functions.epochClaim(e).call()
    if state not in (2,3,4,5,6):raise ValueError('epoch not terminal')
    N=cfg['publisherCount'];m=cfg['epochs'][e][5]
    if state in (5,6):return None  # Availability exceptions are not numerical assessments.
    A,S,f=unpack_output(corrected or encoded,N,m,empty=state==4)
    if state==4:A=S=tuple((0,)*m for _ in range(N))
    return tuple(tuple(row) for row in A),tuple(tuple(row) for row in S),tuple(f)
