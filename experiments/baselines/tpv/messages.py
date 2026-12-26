"""Dedicated TPV context/signature domain and ordinary AES-256-GCM delivery."""
import secrets,time
from Crypto.Cipher import AES
from crypto.codec import abi,canonical_decode
from eth_utils import keccak

DOMAIN=keccak(text='HDVS-COMPARISON-TPV-PRIMARY-V1')
def configuration(path,publishers,requesters,m,n,sigma,smt,mtv):
    return keccak(abi(['string','address[]','address[]','uint32','uint32','uint32','uint16','uint16'],[path,publishers,requesters,m,n,sigma,smt,mtv]))
def frozen_context(config,e,cohort):return keccak(abi(['bytes32','uint256','bytes32'],[config,e,cohort]))
def result_digest(chain,contract,version,e,frozen,output,flags):
    return keccak(abi(['bytes32','uint256','address','uint64','uint256','bytes32','bytes32','bytes32'],[DOMAIN,chain,contract,version,e,frozen,keccak(output),keccak(flags)]))
def aad(contract,e,config,publisher,recipient,direction):
    return abi(['string','address','uint256','bytes32','address','address','string'],['TPV-D-DELIVERY-V1',contract,e,config,publisher,recipient,direction])
def seal(key,body,context,events,role):
    start=time.perf_counter();nonce=secrets.token_bytes(12);a=AES.new(key,AES.MODE_GCM,nonce=nonce,mac_len=16);a.update(context);cipher,tag=a.encrypt_and_digest(body)
    blob=nonce+cipher+tag;events.append({'operation':'encrypt','role':role,'seconds':time.perf_counter()-start,'plaintext_bytes':len(body),'ciphertext_bytes':len(blob)})
    return blob
def open_payload(key,blob,context,events,role):
    start=time.perf_counter();a=AES.new(key,AES.MODE_GCM,nonce=blob[:12],mac_len=16);a.update(context)
    body=a.decrypt_and_verify(blob[12:-16],blob[-16:]);events.append({'operation':'decrypt','role':role,'seconds':time.perf_counter()-start,'plaintext_bytes':len(body),'ciphertext_bytes':len(blob)});return body

MATRIX=['int256[][]']
ASSESSED=['int256[][]','uint8[]','uint16[]']
