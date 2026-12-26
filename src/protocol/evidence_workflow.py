"""One aggregate per epoch; authoritative enclave opening and lightweight subscriber use."""
from dataclasses import dataclass
from crypto.reports import Header,Evidence,decrypt_report,decrypt_payload,encrypt_report,InvalidReport,UnboundReport
from crypto.mask import mask_matrix,transform,recover
from crypto.keys import epoch_key
from crypto.codec import verify_digest
from eth_utils import keccak
from protocol.storage import retrieve,EvidenceUnavailable,ContentMismatch
from protocol.evidence import operation,encode_aggregate,extract_aggregate,cid_for

class FrozenRecords(tuple):
    def __new__(cls,rows,aggregate_cid):
        obj=super().__new__(cls,rows);obj.aggregate_cid=bytes(aggregate_cid);return obj

@dataclass(frozen=True)
class PreparedReport:
    header:Header
    mask:tuple
    key:bytes
    handle:object

def prepare_report(participant,setup,epoch,nonces,handles):
    if participant.address not in setup.publishers:raise ValueError('selected publisher required')
    header=Header(setup.task,setup.attempt,epoch[0],participant.address,epoch[5],epoch[6])
    mask=mask_matrix(epoch_key(participant.master(setup,0),'TRANSFORM',header.context()),header.context(),header.m,header.n)
    key=header.key(participant.master(setup,setup.publishers.index(participant.address)+1));key_id=keccak(key)
    if key_id not in handles:handles[key_id]=nonces.register_fresh_key(key)
    return PreparedReport(header,mask,key,handles[key_id])

def generate_report(participant,setup,epoch,readings,signer,nonces,handles,prepared=None,events=None):
    if participant.address not in setup.publishers or signer.address!=participant.address:raise ValueError('selected publisher required')
    prepared=prepared or prepare_report(participant,setup,epoch,nonces,handles)
    header=Header(setup.task,setup.attempt,epoch[0],participant.address,epoch[5],epoch[6])
    if prepared.header!=header:raise ValueError('prepared report context')
    with operation(events,'publisher_transformation',participant.address):matrix=transform(readings,prepared.mask)
    return header,encrypt_report(None,header,matrix,signer,nonces,prepared.handle,key=prepared.key,events=events)

def publish_aggregate(setup,epoch,packets,storage,events=None):
    """SP accepts ciphertext-only (header,evidence) packets; has no key argument."""
    if tuple(h.publisher for h,v in packets)!=setup.publishers:raise ValueError('complete selected publisher cohort required')
    from crypto.codec import abi,canonical_decode
    received=[]
    for header,value in packets:
        expected=Header(setup.task,setup.attempt,epoch[0],header.publisher,epoch[5],epoch[6])
        if header!=expected:raise ValueError('publisher submission context')
        with operation(events,'publisher_to_SP_transmission',header.publisher):
            wire=abi(['address','bytes','bytes32','bytes32','bytes'],[header.publisher,value.blob,value.hD,value.hC,value.signature])
            publisher,blob,hd,hc,sig=canonical_decode(['address','bytes','bytes32','bytes32','bytes'],wire)
            received.append((header,Evidence(blob,hc,hd,sig)))
        with operation(events,'SP_authentication',header.publisher):
            verify_digest(received[-1][1].digest(header),sig,header.publisher)
            if keccak(blob)!=hc:raise UnboundReport('ciphertext differs from signed publisher commitment')
    with operation(events,'SP_aggregation'):aggregate=encode_aggregate(setup.publishers,[v.blob for h,v in received])
    with operation(events,'aggregate_IPFS_publication'):
        reference=storage.put(aggregate)
        if reference!=cid_for(aggregate):raise ContentMismatch('aggregate publication CID')
    return reference,[v.submission(h) for h,v in received]

def read_epoch(web3,broker,task,e):
    from protocol.key_setup import read_setup,recorded_setup
    c,cfg,signer=read_setup(web3,broker,task);setup=recorded_setup(web3,broker,task)
    state=c.functions.evidenceState(e).call()
    if not c.functions.keyActive().call() or c.functions.terminationReason().call() or not state:raise ValueError('epoch not authoritatively frozen')
    reference=bytes(c.functions.aggregateCID(e).call())
    records=FrozenRecords(tuple((p,*(bytes(v) for v in c.functions.evidenceRecord(e,p).call())) for p in setup.publishers),reference)
    return c,cfg,setup,state,records

def retrieve_blobs(storage,records):
    try:return [retrieve(storage,b'\x01\x55\x12\x20'+records.aggregate_cid)]
    except ContentMismatch as exc:return [{'status':'NON_AUTHORITATIVE','reason':str(exc)}]
    except EvidenceUnavailable as exc:return [{'status':'UNAVAILABLE','reason':str(exc)}]

def open_cohort(setup,epoch,records,blobs,master_for):
    """Authoritative/enclave path; retain authenticated-vs-operational distinction."""
    if tuple(x[0] for x in records)!=setup.publishers or len(blobs)!=1:raise ValueError('complete canonical aggregate required')
    if isinstance(blobs[0],dict):
        status=blobs[0]['status']
        if status not in ('UNAVAILABLE','NON_AUTHORITATIVE'):raise ValueError('storage failure status')
        return {'ok':False,'failures':[{'publisher':p,'status':status,'reason':blobs[0]['reason']} for p in setup.publishers]},None
    try:
        if cid_for(blobs[0])[4:]!=records.aggregate_cid:raise ContentMismatch('authoritative aggregate CID')
        reports=extract_aggregate(blobs[0],setup.publishers)
    except ContentMismatch as exc:return {'ok':False,'failures':[{'publisher':p,'status':'NON_AUTHORITATIVE','reason':str(exc)} for p in setup.publishers]},None
    matrices=[];failures=[]
    for index,(publisher,hd,hc,signature) in enumerate(records):
        header=Header(setup.task,setup.attempt,epoch[0],publisher,epoch[5],epoch[6])
        try:master=master_for(index+1)
        except ValueError:
            failures.append({'publisher':publisher,'status':'UNAVAILABLE','reason':'RETAINED_KEY_UNAVAILABLE'});matrices.append(None);continue
        try:matrices.append(decrypt_report(master,header,Evidence(reports[index],hc,hd,signature)))
        except UnboundReport as exc:failures.append({'publisher':publisher,'status':'NON_AUTHORITATIVE','reason':str(exc)});matrices.append(None)
        except InvalidReport as exc:failures.append({'publisher':publisher,'status':'INVALID_AUTHENTICATED','reason':str(exc)});matrices.append(None)
    return {'ok':not failures,'failures':failures},tuple(matrices) if not failures else None

@dataclass(frozen=True)
class PreparedSubscriber:
    context:bytes
    keys:tuple
    mask:tuple

def prepare_subscriber(participant,setup,epoch):
    if participant.address not in setup.subscribers:raise ValueError('authorized subscriber required')
    header=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],epoch[5],epoch[6]);context=header.context()
    return PreparedSubscriber(context,tuple(Header(setup.task,setup.attempt,epoch[0],p,epoch[5],epoch[6]).key(participant.master(setup,i+1)) for i,p in enumerate(setup.publishers)),mask_matrix(epoch_key(participant.master(setup,0),'TRANSFORM',context),context,header.m,header.n))

def subscriber_context(participant,web3,broker,task,e):
    from protocol.key_setup import read_setup
    from types import SimpleNamespace
    c,cfg,signer=read_setup(web3,broker,task)
    setup=SimpleNamespace(task=c.address,attempt=c.functions.setupAttempt().call(),publishers=tuple(c.functions.publisherRoster().call()),subscribers=tuple(cfg['subscribers']))
    if participant.address not in setup.subscribers or not c.functions.keyActive().call() or c.functions.terminationReason().call():raise ValueError('authorized active sensing task required')
    return c,cfg,setup,c.functions.evidenceState(e).call()

def subscriber_matrices(participant,web3,broker,task,e,storage,prepared=None,events=None):
    c,cfg,view,state=subscriber_context(participant,web3,broker,task,e)
    if state!=1:raise ValueError('complete frozen aggregate required')
    epoch=cfg['epochs'][e]
    if prepared is None:
        from protocol.key_setup import recorded_setup
        prepared=prepare_subscriber(participant,recorded_setup(web3,broker,task),epoch)
    expected=Header(task,view.attempt,epoch[0],view.publishers[0],epoch[5],epoch[6]).context()
    if prepared.context!=expected or len(prepared.keys)!=len(view.publishers):raise ValueError('prepared subscriber context')
    with operation(events,'aggregate_CID_read',participant.address):reference=b'\x01\x55\x12\x20'+bytes(c.functions.aggregateCID(e).call())
    with operation(events,'aggregate_IPFS_retrieval',participant.address):aggregate=retrieve(storage,reference)
    with operation(events,'aggregate_report_extraction',participant.address):blobs=extract_aggregate(aggregate,view.publishers)
    failures=[];matrices=[]
    with operation(events,'subscriber_decryption',participant.address):
        for i,p in enumerate(view.publishers):
            try:matrices.append(decrypt_payload(prepared.keys[i],Header(task,view.attempt,epoch[0],p,epoch[5],epoch[6]),blobs[i])[0])
            except InvalidReport:failures.append({'publisher':p,'status':'INVALID_AUTHENTICATED','reason':'AUTHENTICATION_OR_REPORT_FORMAT'});matrices.append(None)
    return c,cfg,view,prepared,{'ok':not failures,'failures':failures},tuple(matrices)

def recover_epoch(participant,setup,epoch,matrices):
    prepared=prepare_subscriber(participant,setup,epoch)
    return tuple(recover(matrix,prepared.mask) for matrix in matrices)

def consume_epoch(participant,web3,broker,task,e,storage):
    c,cfg,setup,prepared,result,matrices=subscriber_matrices(participant,web3,broker,task,e,storage)
    return (result,tuple(recover(m,prepared.mask) for m in matrices)) if result['ok'] else (result,None)

from .evidence_submission import submit_batches
