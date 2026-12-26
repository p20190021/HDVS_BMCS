"""RFC9180 HPKE and canonical service/dispute envelopes; no custom cryptographic primitive."""
from Crypto.Protocol import HPKE,DH
from eth_utils import keccak
from .codec import abi
INFO=b'HDVS-BMCS-KG-EXPONENT-HPKE-v1'
class ExponentEvidenceError(ValueError):
    """Authenticated recorded exponent evidence failed HPKE authentication/decoding."""

RESULT_TYPES=['string','uint256','address','bytes','uint8']

def encryption_key_digest(chain,broker,sp,version,key):
    return keccak(abi(['string','uint256','address','address','uint64','bytes32'],['ENCLAVE-ENCRYPTION-KEY',chain,broker,sp,version,key]))

def exponent_aad(chain,broker,task,attempt,group,challenger,gc,version):
    return abi(['string','uint256','address','address','uint64','uint32','address','address','uint64'],['KG-EXPONENT',chain,broker,task,attempt,group,challenger,gc,version])

def seal_exponent(public,plaintext,aad):
    if len(public)!=32 or len(plaintext)!=384:raise ValueError('HPKE key/exponent encoding')
    cipher=HPKE.new(receiver_key=DH.import_x25519_public_key(public),aead_id=HPKE.AEAD.AES256_GCM,info=INFO)
    return cipher.enc+cipher.seal(plaintext,auth_data=aad)

def open_exponent(private,ciphertext,aad):
    if len(ciphertext)!=432:raise ValueError('HPKE ciphertext encoding')
    try:
        cipher=HPKE.new(receiver_key=private,aead_id=HPKE.AEAD.AES256_GCM,enc=ciphertext[:32],info=INFO)
        plaintext=cipher.unseal(ciphertext[32:],auth_data=aad)
    except ValueError as exc:
        raise ExponentEvidenceError('recorded exponent evidence failed authentication') from exc
    if len(plaintext)!=384:raise ExponentEvidenceError('decrypted exponent encoding')
    return plaintext

def dispute_context(task,attempt,version,challenge):
    caller,challenger,gc,group,public,gc_public,master,reference,ciphertext,outcome,guilty=challenge
    return abi(['address','uint64','uint32','uint64','address','address',*(['bytes32']*5)],
        [task,attempt,group,version,challenger,gc,keccak(public),keccak(gc_public),keccak(reference),master,keccak(ciphertext)])

def result_body(chain,broker,context,outcome):
    return abi(RESULT_TYPES,['KG-RESULT',chain,broker,context,outcome])
