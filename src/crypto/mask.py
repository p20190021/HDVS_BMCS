"""Exact integer common additive masking; no semantic confidentiality guarantee."""
from decimal import Decimal, InvalidOperation
from Crypto.Protocol.KDF import HKDF
from Crypto.Hash import SHA256
from eth_utils import keccak
from .codec import abi

LOW = -(2**63)-(2**31)
HIGH = 2**63+2**31-2
MAX_CELLS = 1_000_000  # functional resource limit, not scientific workload parameter


def shape(m,n):
    if type(m)!=int or type(n)!=int or not 1<=m<=65535 or not 1<=n<=65535 or m*n>MAX_CELLS:
        raise ValueError("matrix resource/shape bounds")


def ingest(value,scale):
    if not 0<=scale<=9 or not isinstance(value,(str,int)) or isinstance(value,bool):raise ValueError("exact decimal input required")
    try:
        v=Decimal(value)
        if not v.is_finite():raise ValueError("nonfinite reading")
        num,den=v.as_integer_ratio()
        scaled,remainder=divmod(num*10**scale,den)
        if remainder or not -(2**31)<=scaled<2**31:raise ValueError("reading outside exact int32 domain")
        return scaled
    except InvalidOperation as e:raise ValueError("invalid decimal") from e



def mask_matrix(transform_key, context, m, n):
    """HKDFExpand only: a single HMAC-SHA256 block supplies each signed 64-bit mask."""
    from .keys import mac
    shape(m,n)
    if len(transform_key)!=32 or not isinstance(context,bytes):raise ValueError('mask context')
    return tuple(tuple(int.from_bytes(mac(transform_key,abi(['bytes','uint32','uint32'],
                     [context,x,y])+b'\x01')[:8],'big',signed=True) for y in range(n)) for x in range(m))


def checked_matrix(matrix,low,high):
    matrix=tuple(tuple(row) for row in matrix)
    if not matrix or not matrix[0]:raise ValueError("empty matrix")
    shape(len(matrix),len(matrix[0]))
    if any(len(row)!=len(matrix[0]) for row in matrix) or any(type(v)!=int or not low<=v<=high for row in matrix for v in row):
        raise ValueError("matrix encoding/range")
    return matrix


def transform(readings,mask):
    readings=checked_matrix(readings,-2**31,2**31-1);mask=checked_matrix(mask,-2**63,2**63-1)
    if len(readings)!=len(mask) or len(readings[0])!=len(mask[0]):raise ValueError("shape mismatch")
    return tuple(tuple(a+b for a,b in zip(row,k)) for row,k in zip(readings,mask))


def recover(transformed,mask):
    transformed=checked_matrix(transformed,LOW,HIGH);mask=checked_matrix(mask,-2**63,2**63-1)
    if len(transformed)!=len(mask) or len(transformed[0])!=len(mask[0]):raise ValueError("shape mismatch")
    result=tuple(tuple(a-b for a,b in zip(row,k)) for row,k in zip(transformed,mask))
    return checked_matrix(result,-2**31,2**31-1)
