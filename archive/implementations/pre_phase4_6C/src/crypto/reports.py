"""Finalized single publisher report: raw-master HKDF, exact AAD, AES-GCM and REPORT."""
from dataclasses import dataclass
import secrets
from Crypto.Cipher import AES
from eth_abi.exceptions import DecodingError
from eth_utils import keccak,to_checksum_address
from .codec import abi,canonical_decode,verify_digest
from .keys import epoch_key
from .mask import shape,checked_matrix,LOW,HIGH

HEADER_TYPE='(address,uint64,uint64,uint32,uint32,bytes32)'
ALGORITHM=keccak(text='HDVS-BMCS-V4E-ALGORITHM1-U10000-HALFUP-V1')
MAX_BLOB=40_000_000

class InvalidReport(ValueError):pass
class UnboundReport(ValueError):pass

@dataclass(frozen=True)
class Header:
    task:str
    attempt:int
    epoch:int
    publisher:str
    m:int
    n:int
    algorithm:bytes=ALGORITHM

    def __post_init__(self):
        shape(self.m,self.n)
        object.__setattr__(self,'task',to_checksum_address(self.task))
        object.__setattr__(self,'publisher',to_checksum_address(self.publisher))
        if not int(self.task,16) or not int(self.publisher,16) or not 0<self.attempt<2**64 or not 0<self.epoch<2**64 or self.algorithm!=ALGORITHM:
            raise ValueError('epoch context')

    def context(self):return abi(['address','uint64','uint64','uint32','uint32','bytes32'],[self.task,self.attempt,self.epoch,self.m,self.n,self.algorithm])
    def aad(self):return abi(['bytes','address'],[self.context(),self.publisher])
    def key(self,master):return epoch_key(master,'ENCRYPT',self.aad())

@dataclass(frozen=True)
class Evidence:
    blob:bytes
    cid:bytes
    hC:bytes
    hD:bytes
    signature:bytes

    def digest(self,header):
        return keccak(abi(['string','bytes','address','bytes','bytes32','bytes32'],['REPORT',header.context(),header.publisher,self.cid,self.hD,self.hC]))
    def submission(self,header):
        from protocol.evidence import check_cid
        check_cid(self.cid)
        return header.publisher,(self.cid[4:],self.hD,self.hC,self.signature)


def plaintext_hash(header,salt,matrix):
    return keccak(abi(['bytes','int128[][]','bytes32'],[header.aad(),matrix,salt]))


def encrypt_report(master,header,transformed,signer,storage,nonces,handle):
    from protocol.evidence import cid_for
    if signer.address!=header.publisher:raise ValueError('publisher signing identity')
    matrix=checked_matrix(transformed,LOW,HIGH)
    if (len(matrix),len(matrix[0]))!=(header.m,header.n):raise ValueError('report shape')
    salt=secrets.token_bytes(32);plain=abi(['int128[][]','bytes32'],[matrix,salt])
    key=header.key(master);nonce=nonces.reserve(key,handle)
    cipher=AES.new(key,AES.MODE_GCM,nonce=nonce,mac_len=16);cipher.update(header.aad())
    ciphertext,tag=cipher.encrypt_and_digest(plain)
    blob=abi(['bytes','bytes12','bytes'],[header.aad(),nonce,ciphertext+tag])
    reference=storage.put(blob)
    if reference!=cid_for(blob):raise ValueError('publication content reference')
    record=Evidence(blob,reference,keccak(blob),plaintext_hash(header,salt,matrix),b'')
    return Evidence(blob,reference,record.hC,record.hD,signer.sign_digest(record.digest(header)))


def decrypt_report(master,header,evidence):
    from protocol.evidence import cid_for
    try:verify_digest(evidence.digest(header),evidence.signature,header.publisher)
    except ValueError as exc:raise UnboundReport('unverified authoritative record') from exc
    if not isinstance(evidence.blob,bytes) or len(evidence.blob)>MAX_BLOB or cid_for(evidence.blob)!=evidence.cid:
        raise UnboundReport('storage response differs from authoritative CID')
    try:
        if keccak(evidence.blob)!=evidence.hC:raise ValueError('ciphertext commitment')
        aad,nonce,ct=canonical_decode(['bytes','bytes12','bytes'],evidence.blob)
        if aad!=header.aad() or len(ct)<16:raise ValueError('AAD/tag representation')
        cipher=AES.new(header.key(master),AES.MODE_GCM,nonce=nonce,mac_len=16);cipher.update(aad)
        plain=cipher.decrypt_and_verify(ct[:-16],ct[-16:])
        matrix,salt=canonical_decode(['int128[][]','bytes32'],plain)
        matrix=checked_matrix(matrix,LOW,HIGH)
        if (len(matrix),len(matrix[0]))!=(header.m,header.n):raise ValueError('matrix dimensions')
        if evidence.hD!=plaintext_hash(header,salt,matrix):raise ValueError('salted transformed commitment')
        return matrix
    except (ValueError,TypeError,OverflowError,DecodingError) as exc:
        # Decoder errors may contain plaintext padding bytes: never relay them to SP.
        raise InvalidReport('AUTHENTICATION_OR_REPORT_FORMAT') from exc
