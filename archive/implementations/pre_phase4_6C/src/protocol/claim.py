"""Finalized direct subscriber claim; transaction sender authenticates the submitter."""
from dataclasses import dataclass
from eth_utils import keccak,to_checksum_address
from crypto.codec import abi,canonical_decode

OUTPUT_TYPES=['uint8[][]','uint16[][]','uint8[]']


def check_outputs(acceptance,scores,flags,N,m,invalid_result=False):
    if len(flags)!=N or any(type(x)!=int or x not in (0,1) for x in flags):raise ValueError('invalidity vector')
    if invalid_result:
        if acceptance or scores or not any(flags):raise ValueError('invalid input has no numerical recomputation')
        return
    if len(acceptance)!=N or len(scores)!=N or any(len(row)!=m for row in (*acceptance,*scores)):
        raise ValueError('complete output dimensions')
    for arow,srow in zip(acceptance,scores):
        for a,s in zip(arow,srow):
            if type(a)!=int or a not in (0,1) or type(s)!=int or not 0<=s<=10000 or (a==0 and s!=0):raise ValueError('output range/rejected score')
            if any(flags) and (a or s):raise ValueError('full-epoch invalid-input fallback')

@dataclass(frozen=True)
class Claim:
    context:bytes
    validator:str
    acceptance:tuple
    scores:tuple
    flags:tuple

    def __post_init__(self):
        object.__setattr__(self,'validator',to_checksum_address(self.validator))
        object.__setattr__(self,'acceptance',tuple(tuple(row) for row in self.acceptance))
        object.__setattr__(self,'scores',tuple(tuple(row) for row in self.scores))
        object.__setattr__(self,'flags',tuple(self.flags))

    def body(self):return abi(['string','bytes','address',*OUTPUT_TYPES],['CLAIM',self.context,self.validator,self.acceptance,self.scores,self.flags])
    @property
    def digest(self):return keccak(self.body())
    def outputs(self):return self.acceptance,self.scores,self.flags
    def validate(self,context,validator,N,m):
        if self.context!=context or self.validator!=to_checksum_address(validator):raise ValueError('claim context/assigned subscriber')
        check_outputs(*self.outputs(),N,m)
        return self
    @classmethod
    def decode(cls,body):
        label,context,validator,A,S,f=canonical_decode(['string','bytes','address',*OUTPUT_TYPES],body)
        if label!='CLAIM':raise ValueError('claim type')
        return cls(context,validator,A,S,f)


def unpack_output(encoded,count,rows,empty=False):
    """Lossless stored output; canonical CLAIM/RESULT wire formats remain unchanged."""
    value=bytes(encoded)
    expected=4+count+(0 if empty else 2*count*rows)
    if len(value)!=expected or int.from_bytes(value[:4],'big')!=count:raise ValueError('compact output dimensions')
    flags=tuple(value[4:4+count])
    if any(f>1 for f in flags):raise ValueError('compact output flags')
    if empty:return (),(),flags
    cells=[int.from_bytes(value[k:k+2],'big') for k in range(4+count,len(value),2)]
    A=tuple(tuple(cells[i*rows+j]>>14 for j in range(rows)) for i in range(count))
    S=tuple(tuple(cells[i*rows+j]&16383 for j in range(rows)) for i in range(count))
    if any(a>1 or score>10000 or (not a and score) or (any(flags) and (a or score)) for ar,sr in zip(A,S) for a,score in zip(ar,sr)):raise ValueError('compact output validity')
    return A,S,flags
