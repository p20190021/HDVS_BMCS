"""Aggregate transport with production report AEAD, commitments and numerical domains."""
import secrets
from Crypto.Cipher import AES
from eth_utils import keccak,to_checksum_address
from crypto.codec import abi,canonical_decode,verify_digest
from crypto.reports import plaintext_hash
from crypto.mask import checked_matrix,LOW,HIGH

AGGREGATE_TYPES=['address[]','bytes[]']

def digest(header,hd,hc):
    return keccak(abi(['string','bytes','address','bytes32','bytes32'],['BATCH_REPORT_V1',header.context(),header.publisher,hd,hc]))

def encrypt(key,header,matrix,nonces,handle):
    salt=secrets.token_bytes(32);body=abi(['int128[][]','bytes32'],[matrix,salt])
    nonce=nonces.reserve(key,handle);cipher=AES.new(key,AES.MODE_GCM,nonce=nonce,mac_len=16);cipher.update(header.aad())
    ct,tag=cipher.encrypt_and_digest(body)
    blob=abi(['bytes','bytes12','bytes'],[header.aad(),nonce,ct+tag])
    return blob,plaintext_hash(header,salt,matrix),keccak(blob)

def decrypt(key,header,blob):
    # Subscriber intentionally verifies only aggregate CID, canonical context and AEAD.
    aad,nonce,ct=canonical_decode(['bytes','bytes12','bytes'],blob)
    if aad!=header.aad() or len(ct)<16:raise ValueError('report context/tag')
    cipher=AES.new(key,AES.MODE_GCM,nonce=nonce,mac_len=16);cipher.update(aad)
    body=cipher.decrypt_and_verify(ct[:-16],ct[-16:])
    matrix,salt=canonical_decode(['int128[][]','bytes32'],body);matrix=checked_matrix(matrix,LOW,HIGH)
    if len(matrix)!=header.m or len(matrix[0])!=header.n:raise ValueError('report dimensions')
    return matrix,salt

def extract(blob,publishers):
    roster,blobs=canonical_decode(AGGREGATE_TYPES,blob)
    if tuple(to_checksum_address(p) for p in roster)!=tuple(publishers) or len(blobs)!=len(publishers):raise ValueError('complete ordered aggregate cohort')
    return blobs

def authenticate(header,blob,hd,hc,signature):
    verify_digest(digest(header,hd,hc),signature,header.publisher)
    if keccak(blob)!=hc:raise ValueError('ciphertext commitment')
