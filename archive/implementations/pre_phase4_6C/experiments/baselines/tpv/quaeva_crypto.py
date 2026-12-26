"""Concrete HPKE choice for QuaEva-A1; no production cryptography changes."""
import hashlib,time
from pathlib import Path
from Crypto.Protocol import HPKE,DH
from eth_utils import keccak
from crypto.codec import abi
from experiments.baselines.tpv.messages import MATRIX,ASSESSED

INFO=b'QUAEVA-A1-HPKE-X25519-SHA256-AES256GCM-v1'
SETUP=keccak(text='QUAEVA-A1-SIMULATED-SETUP-V1')
def program_hash():return hashlib.sha256((Path(__file__).resolve().parents[3]/'src/validation/relation.py').read_bytes()).digest()
def config_hash(c):return keccak(abi(['uint32','uint32','uint32','uint32','uint16','uint16','uint64'],[c['N'],c['m'],c['n'],c['sigma'],c['smt'],c['mtv'],c['epoch']]))
def setup_digest(c):return keccak(abi(['bytes32','uint256','bytes32','bytes32','bytes32','uint64','address','bytes32','address','bytes32','bytes32'],[SETUP,c['chain'],c['program'],c['configuration'],c['nonce'],c['epoch'],c['requester'],c['requester_enc'],c['enclave'],c['enclave_enc'],keccak(abi(['bytes[]'],[c['worker_keys']]))]))
def context(c,index,direction,cohort=bytes(32)):
    recipient=c['enclave_enc'] if direction=='ingress' else c['requester_enc']
    return abi(['string','uint256','address','uint64','uint32','address','bytes32','bytes32','bytes32','bytes32'],['QUAEVA-A1-'+direction.upper(),c['chain'],c['task'],c['epoch'],index,c['workers'][index],recipient,c['program'],c['configuration'],cohort])
def seal(public,body,aad):
    cipher=HPKE.new(receiver_key=DH.import_x25519_public_key(public),aead_id=HPKE.AEAD.AES256_GCM,info=INFO)
    return cipher.enc+cipher.seal(body,auth_data=aad)
def unseal(private,blob,aad):
    if len(blob)<48:raise ValueError('HPKE ciphertext length')
    cipher=HPKE.new(receiver_key=private,aead_id=HPKE.AEAD.AES256_GCM,enc=blob[:32],info=INFO)
    return cipher.unseal(blob[32:],auth_data=aad)
def submission_digest(c,index,ref,commitment):return keccak(abi(['bytes','bytes','bytes32'],[context(c,index,'ingress'),ref,commitment]))
def cohort_hash(records):return keccak(abi(['bytes[]','bytes32[]','bytes[]'],[[r['reference'] for r in records],[r['commitment'] for r in records],[r['signature'] for r in records]]))
def assessment_digest(c,cohort,output,flags,ciphers):return keccak(abi(['string','uint256','address','uint64','bytes32','bytes32','address','bytes32','bytes32','bytes32','bytes32','bytes32'],['QUAEVA-A1-ASSESSMENT',c['chain'],c['task'],c['epoch'],c['program'],c['configuration'],c['requester'],c['requester_enc'],cohort,keccak(output),keccak(flags),keccak(abi(['bytes32[]'],[[keccak(x) for x in ciphers]]))]))
def original_hash(matrix):return keccak(abi(MATRIX,[matrix]))
