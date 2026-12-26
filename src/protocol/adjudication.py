"""Two protocol outcomes only; operational failures are ordinary off-chain errors."""
from dataclasses import dataclass
from eth_utils import keccak,to_checksum_address
from crypto.codec import abi,canonical_decode,verify_digest
from .claim import OUTPUT_TYPES,check_outputs

VALID=0
INVALID_INPUT=1
DEFECT_TYPE='(uint32,bytes32,bytes32)[]'  # canonical slots, raw-CID digest, committed HC
RESULT_TYPES=['string','bytes','uint64','bytes32','uint8',*OUTPUT_TYPES,DEFECT_TYPE]
VERIFY_TYPES=['string','bytes','uint64','bytes32','address','uint8','uint8[]','uint16[]']

class ExecutionFailure(RuntimeError):
    """Assumed operational conditions not met: no signed result, scores or guilt."""

@dataclass(frozen=True)
class VerificationResult:
    context:bytes
    version:int
    claim:bytes
    outcome:int
    acceptance:tuple
    scores:tuple
    flags:tuple
    defects:tuple=()
    signature:bytes=b''

    def __post_init__(self):
        for name in ['acceptance','scores','defects']:
            object.__setattr__(self,name,tuple(tuple(row) for row in getattr(self,name)))
        object.__setattr__(self,'flags',tuple(self.flags))
    def body(self):return abi(RESULT_TYPES,['RESULT',self.context,self.version,self.claim,self.outcome,self.acceptance,self.scores,self.flags,self.defects])
    def output(self):return self.acceptance,self.scores,self.flags
    def validate(self,claim,version,signer,records,m):
        if self.context!=claim.context or self.version!=version or self.claim!=claim.digest or self.outcome not in (VALID,INVALID_INPUT):raise ValueError('result context/version/claim/outcome')
        verify_digest(keccak(self.body()),self.signature,signer)
        check_outputs(*self.output(),len(records),m,invalid_result=self.outcome==INVALID_INPUT)
        if self.outcome==VALID:
            if any(self.flags) or self.defects:raise ValueError('valid result representation')
        else:
            expected=tuple((i,records.aggregate_cid,record[2]) for i,record in enumerate(records) if self.flags[i])
            if self.defects!=expected:raise ValueError('authoritative defect references')
        return self
    @classmethod
    def decode(cls,body,signature):
        label,*fields=canonical_decode(RESULT_TYPES,body)
        if label!='RESULT':raise ValueError('result type')
        return cls(*fields,signature=signature)


def needs_adjudication(claim,result):
    if result.outcome==INVALID_INPUT:return True
    if result.outcome!=VALID:raise ValueError('unsupported protocol outcome')
    return result.output()!=claim.outputs()


def publisher_request_digest(context,claim,publisher):
    return keccak(abi(['string','bytes','bytes32','address'],['VERIFY_REQUEST',context,claim,to_checksum_address(publisher)]))


def verify_publisher_response(body,signature,context,version,claim,publisher,signer,m):
    fields=canonical_decode(VERIFY_TYPES,body)
    label,c,v,L,i,outcome,A,S=fields
    if (label,c,v,L,to_checksum_address(i))!=('VERIFY',context,version,claim,to_checksum_address(publisher)) or outcome not in (VALID,INVALID_INPUT):raise ValueError('publisher response context')
    if outcome==VALID:
        check_outputs((A,),(S,),(0,),1,m)
    elif A or S:raise ValueError('exception response must not invent scores')
    verify_digest(keccak(body),signature,signer)
    return outcome,tuple(A),tuple(S)
