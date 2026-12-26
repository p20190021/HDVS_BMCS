"""Local raw-CID content storage and public signed submission/custody records.
This is a functional local backend, NOT a running IPFS node or availability proof.
"""
from hashlib import sha256
from pathlib import Path
import os
import secrets
from contextlib import contextmanager
from time import perf_counter_ns
from eth_utils import keccak
from crypto.reports import MAX_BLOB

@contextmanager
def operation(events,name,actor=None):
    start=perf_counter_ns()
    try:yield
    finally:
        if events is not None:events.append({'event':'operation','operation':name,'actor':actor,'start_ns':start,'end_ns':perf_counter_ns()})

AGGREGATE_TYPES=['address[]','bytes[]']

def encode_aggregate(publishers,blobs):
    from crypto.codec import abi
    data=abi(AGGREGATE_TYPES,[publishers,blobs])
    if len(data)>MAX_BLOB:raise ValueError('aggregate exceeds actual storage resource limit')
    return data

def extract_aggregate(blob,publishers):
    from crypto.codec import canonical_decode
    from eth_utils import to_checksum_address
    if not isinstance(blob,bytes) or len(blob)>MAX_BLOB:raise ContentMismatch('aggregate representation/resource bound')
    try:roster,reports=canonical_decode(AGGREGATE_TYPES,blob)
    except Exception as exc:raise ContentMismatch('noncanonical aggregate') from exc
    if tuple(to_checksum_address(p) for p in roster)!=tuple(publishers) or len(reports)!=len(publishers):raise ContentMismatch('aggregate cohort/order')
    return tuple(reports)


class EvidenceUnavailable(OSError):
    """Absent/corrupt custody bytes are service inability, not publisher guilt."""


class ContentMismatch(EvidenceUnavailable):
    """Retrieved bytes are not the authoritative content; never publisher guilt."""


def cid_for(blob):return b'\x01\x55\x12\x20'+sha256(blob).digest()


def check_cid(cid):
    if not isinstance(cid,bytes) or len(cid)!=36 or cid[:4]!=b'\x01\x55\x12\x20':raise ValueError('noncanonical raw CIDv1')


class LocalCAS:
    def __init__(self,path):
        self.path=Path(path).resolve();self.path.mkdir(parents=True,exist_ok=True)

    def get(self,cid):
        check_cid(cid)
        path=self.path/cid.hex()
        try:
            if path.stat().st_size>MAX_BLOB:raise EvidenceUnavailable('oversized stored evidence')
            blob=path.read_bytes()
        except OSError as exc:raise EvidenceUnavailable('evidence unavailable') from exc
        if cid_for(blob)!=cid:raise ContentMismatch('stored bytes differ from content address')
        return blob

    def put(self,blob):
        if not isinstance(blob,bytes) or len(blob)>MAX_BLOB:raise ValueError('blob size/type')
        cid=cid_for(blob);dest=self.path/cid.hex()
        temp=self.path/('.pending-'+secrets.token_hex(16))
        try:
            with temp.open('xb') as f:f.write(blob);f.flush();os.fsync(f.fileno())
            try:os.link(temp,dest)  # atomic create, never replaces an existing CID
            except FileExistsError:
                if self.get(cid)!=blob:raise EvidenceUnavailable('content collision')
        finally:
            if temp.exists():temp.unlink()
        return cid


