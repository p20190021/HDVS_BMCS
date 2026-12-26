"""Canonical ABI and canonical ECDSA for finalized DH/REPORT/RESULT messages."""
from eth_abi import encode,decode
from eth_utils import keccak,to_checksum_address
from eth_account import Account
CURVE_N=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

def abi(types,values):return encode(types,values)

def canonical_decode(types,data):
    result=decode(types,data,strict=True)
    if encode(types,result)!=data:raise ValueError('noncanonical ABI')
    return result

class Signer:
    def __init__(self, private_key=None):
        self._account = Account.create() if private_key is None else Account.from_key(private_key)
        self.address = self._account.address

    @property
    def public_key(self):
        from eth_keys import keys
        return keys.PrivateKey(bytes(self._account.key)).public_key.to_bytes()

    def sign_digest(self, digest):
        if not isinstance(digest, bytes) or len(digest)!=32: raise ValueError('digest must be bytes32')
        from eth_keys import keys
        sig=keys.PrivateKey(bytes(self._account.key)).sign_msg_hash(digest)
        return sig.r.to_bytes(32,'big')+sig.s.to_bytes(32,'big')+bytes([sig.v+27])


def verify_digest(digest, signature, expected):
    """Canonical ECDSA over the prescribed raw REPORT/DH digest, without an extra domain."""
    from eth_keys import keys
    if len(digest)!=32 or len(signature)!=65:raise ValueError('signature encoding')
    r,s,v=int.from_bytes(signature[:32],'big'),int.from_bytes(signature[32:64],'big'),signature[64]
    if not 0<r<CURVE_N or not 0<s<=CURVE_N//2 or v not in (27,28):raise ValueError('signature canonicality')
    from eth_keys.exceptions import BadSignature
    try:recovered=keys.Signature(vrs=(v-27,r,s)).recover_public_key_from_msg_hash(digest).to_checksum_address()
    except BadSignature as exc:raise ValueError('invalid report signature') from exc
    if recovered!=to_checksum_address(expected):raise ValueError('report signer')
