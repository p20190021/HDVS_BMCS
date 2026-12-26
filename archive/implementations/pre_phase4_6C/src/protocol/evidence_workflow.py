"""Finalized evidence generation/retrieval and evidence-only gas-aware batching."""
from crypto.reports import Header,Evidence,decrypt_report,encrypt_report,InvalidReport,UnboundReport
from crypto.mask import mask_matrix,transform,recover
from crypto.keys import epoch_key
from eth_utils import keccak
from protocol.storage import retrieve,EvidenceUnavailable,ContentMismatch


def generate_report(participant,setup,epoch,readings,signer,storage,nonces,handles):
    if participant.address not in setup.publishers or signer.address!=participant.address:raise ValueError('selected publisher required')
    group=setup.publishers.index(participant.address)+1
    header=Header(setup.task,setup.attempt,epoch[0],participant.address,epoch[5],epoch[6])
    mask=mask_matrix(epoch_key(participant.master(setup,0),'TRANSFORM',header.context()),header.context(),header.m,header.n)
    master=participant.master(setup,group);key=header.key(master)
    key_id=keccak(key)
    if key_id not in handles:handles[key_id]=nonces.register_fresh_key(key)
    return header,encrypt_report(master,header,transform(readings,mask),signer,storage,nonces,handles[key_id])


def read_epoch(web3,broker,task,e):
    from protocol.key_setup import read_setup,recorded_setup
    c,cfg,signer=read_setup(web3,broker,task);setup=recorded_setup(web3,broker,task)
    if not c.functions.keyActive().call() or c.functions.terminationReason().call() or not c.functions.evidenceState(e).call():
        raise ValueError('epoch not authoritatively frozen')
    records=[]
    for publisher in setup.publishers:
        digest,hd,hc,signature=c.functions.evidenceRecord(e,publisher).call()
        records.append((publisher,bytes(digest),bytes(hd),bytes(hc),bytes(signature)))
    return c,cfg,setup,c.functions.evidenceState(e).call(),records


def open_cohort(setup,epoch,records,blobs,master_for):
    """Internal plaintext return; caller must keep enclave results inside its process."""
    if tuple(x[0] for x in records)!=setup.publishers or len(blobs)!=len(records):raise ValueError('complete canonical cohort required')
    matrices=[];failures=[]
    for index,(publisher,digest,hd,hc,signature) in enumerate(records):
        header=Header(setup.task,setup.attempt,epoch[0],publisher,epoch[5],epoch[6])
        blob=blobs[index]
        if isinstance(blob,dict):
            if blob.get('status') not in ('UNAVAILABLE','NON_AUTHORITATIVE'):raise ValueError('storage failure cannot establish publisher fault')
            failures.append({'publisher':publisher,'status':blob['status'],'reason':blob['reason']});matrices.append(None);continue
        try:
            master=master_for(index+1)
        except ValueError:
            failures.append({'publisher':publisher,'status':'UNAVAILABLE','reason':'RETAINED_KEY_UNAVAILABLE'});matrices.append(None);continue
        try:
            matrix=decrypt_report(master,header,Evidence(blob,b'\x01\x55\x12\x20'+digest,hc,hd,signature))
            matrices.append(matrix)
        except UnboundReport as exc:
            failures.append({'publisher':publisher,'status':'NON_AUTHORITATIVE','reason':str(exc)});matrices.append(None)
        except InvalidReport as exc:
            failures.append({'publisher':publisher,'status':'INVALID_AUTHENTICATED','reason':str(exc)});matrices.append(None)
    return {'ok':not failures,'failures':failures},tuple(matrices) if not failures else None


def retrieve_blobs(storage,records):
    blobs=[]
    for publisher,digest,hd,hc,signature in records:
        try:blobs.append(retrieve(storage,b'\x01\x55\x12\x20'+digest))
        except ContentMismatch as exc:blobs.append({'status':'NON_AUTHORITATIVE','reason':str(exc)})
        except EvidenceUnavailable as exc:blobs.append({'status':'UNAVAILABLE','reason':str(exc)})
    return blobs


def recover_epoch(participant,setup,epoch,matrices):
    header=Header(setup.task,setup.attempt,epoch[0],setup.publishers[0],epoch[5],epoch[6])
    mask=mask_matrix(epoch_key(participant.master(setup,0),'TRANSFORM',header.context()),header.context(),header.m,header.n)
    return tuple(recover(matrix,mask) for matrix in matrices)


def consume_epoch(participant,web3,broker,task,e,storage):
    """Authenticated original recovery only; application use also requires initial quality."""
    c,cfg,setup,state,records=read_epoch(web3,broker,task,e)
    if participant.address not in setup.subscribers:raise ValueError('authorized subscriber required')
    if state!=1:return {'ok':False,'status':'INCOMPLETE','failures':[]},None
    result,matrices=open_cohort(setup,cfg['epochs'][e],records,retrieve_blobs(storage,records),lambda group:participant.master(setup,group))
    return (result,recover_epoch(participant,setup,cfg['epochs'][e],matrices)) if result['ok'] else (result,None)


def submit_batches(web3,contract,sp,attempt,e,submissions,gas_budget,margin=110):
    """One batch preferred; halve only evidence prefixes, estimate actual calldata/state each time."""
    if margin<100 or gas_budget<=0:raise ValueError('gas safety policy')
    budget=min(gas_budget,web3.eth.get_block('latest').gasLimit);pending=list(submissions);receipts=[]
    while pending:
        from protocol.foundations import TASK_CONFIG_ABI
        from crypto.codec import canonical_decode
        cfg=canonical_decode([TASK_CONFIG_ABI],bytes(contract.functions.config().call()))[0];deadline=cfg[-1][e][2]
        if web3.eth.get_block('latest').timestamp>=deadline:raise ValueError('original submission deadline expired')
        count=len(pending)
        while True:
            call=contract.functions.submitBatchData(attempt,e,pending[:count])
            try:
                allowance=(call.estimate_gas({'from':sp})*margin+99)//100
                if allowance>budget:raise ValueError('batch exceeds gas budget')
                break
            except Exception:
                if count==1:raise
                count=max(1,count//2)
        tx=call.transact({'from':sp,'gas':allowance,'gasPrice':web3.eth.gas_price})
        receipt=web3.eth.wait_for_transaction_receipt(tx)
        if receipt.status!=1:raise ValueError('evidence batch failed atomically')
        receipts.append(receipt);pending=pending[count:]
    return receipts
