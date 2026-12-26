"""Validation-gated reconstruction using recipient-encrypted recovery information.

Random common additive reconstruction is a controlled Algorithm1 adaptation,
not Pub-SubMCS normalization or the proposed task-key-derived transformation.
"""
import secrets,time
from crypto.codec import abi,canonical_decode
from crypto.mask import transform,recover
from protocol.storage import retrieve
from eth_utils import keccak
from experiments.baselines.tpv.messages import seal,open_payload

RECOVERY=['int256[][]','bytes32']
def validation_inputs(task,e,publishers,storage):
    """Use committed Kubo bytes, never the publisher's in-memory fixture."""
    matrices=[];m=task.functions.rows().call();n=task.functions.columns().call()
    for publisher in publishers:
        ref=bytes(task.functions.reportReference(e,publisher).call())
        matrix=canonical_decode(['int256[][]'],retrieve(storage,ref))[0]
        if len(matrix)!=m or any(len(row)!=n for row in matrix):raise ValueError('committed matrix shape')
        flat=[v for row in matrix for v in row]
        if keccak(abi(['int256[]'],[flat]))!=bytes(task.functions.dataHash(e,publisher).call()):raise ValueError('committed validation input')
        matrices.append(flat)
    return matrices
def context(task,e,publisher,requester):
    return abi(['string','address','uint256','address','address'],['MOCV-RECOVERY-V1',task,e,publisher,requester])

def prepare(originals):
    m=len(originals[0]);n=len(originals[0][0]);mask=tuple(tuple(secrets.randbelow(2**64)-2**63 for y in range(n)) for x in range(m))
    transformed=[transform(matrix,mask) for matrix in originals]
    reconstruction=[abi(RECOVERY,[mask,secrets.token_bytes(32)]) for _ in originals]
    return transformed,reconstruction

def release(chain,task,e,publisher,body,recipients,keys,storage,events):
    if not task.functions.results(e).call():raise ValueError('reconstruction requires actual successful validation')
    if bytes(task.functions.recoveryHash(e,publisher).call())!=keccak(body):raise ValueError('committed recovery information')
    refs=[]
    for requester in recipients:
        blob=seal(keys[(publisher,requester)],body,context(task.address,e,publisher,requester),events,'publisher_reconstruction')
        refs.append(storage.put(blob))
    chain.send(task.functions.releaseReconstruction(e,refs),publisher)
    return refs

def consume(chain,task,e,publisher,requester,index,key,storage,events):
    ref=bytes(task.functions.reconstruction(e,publisher,index).call({'from':requester}))
    body=open_payload(key,retrieve(storage,ref),context(task.address,e,publisher,requester),events,'subscriber_reconstruction')
    if keccak(body)!=bytes(task.functions.recoveryHash(e,publisher).call()):raise ValueError('recovery commitment')
    matrix=canonical_decode(['int256[][]'],retrieve(storage,bytes(task.functions.reportReference(e,publisher).call())))[0]
    if keccak(abi(['int256[]'],[[v for row in matrix for v in row]]))!=bytes(task.functions.dataHash(e,publisher).call()):raise ValueError('numeric commitment')
    mask,salt=canonical_decode(RECOVERY,body)
    return recover(matrix,mask)
