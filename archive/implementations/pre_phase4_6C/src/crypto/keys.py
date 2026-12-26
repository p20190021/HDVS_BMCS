"""Native library HKDF-SHA256/HMAC; context-separated P1 derivations."""
from Crypto.Protocol.KDF import HKDF
from Crypto.Hash import SHA256, HMAC
from eth_utils import keccak
from .codec import abi


def kdf(ikm, label, context, length=32):
    salt = keccak(abi(["string", "bytes"], ["KDF_SALT", context]))
    info = abi(["string", "string", "bytes"], ["KDF_INFO", label, context])
    return HKDF(ikm, length, salt, SHA256, context=info)


def mac(key, body):
    return HMAC.new(key, body, SHA256).digest()


def epoch_key(master, label, context):
    """Finalized epoch HKDF; raw GDH masters remain canonical 384-byte elements."""
    from .parameters import element
    element(master)
    if label not in ('TRANSFORM', 'ENCRYPT') or not isinstance(context, bytes):
        raise ValueError('epoch derivation context')
    return kdf(master, label, context)
