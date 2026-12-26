"""Independent direct reading of Algorithm2; returns outcomes, never secret material."""
from eth_utils import keccak

def from_pair(prime,width,pair,intermediate,committed,enclave=False):
    value=pow(int.from_bytes(intermediate,'big'),pair,prime)
    matches=keccak(value.to_bytes(width,'big'))==committed
    if matches and enclave:raise ValueError('matching enclave must not challenge')
    return 1 if matches else 2

def outcome(prime,generator,width,exponent,public,controller,intermediate,committed):
    if pow(generator,exponent,prime)!=int.from_bytes(public,'big'):return 1
    return from_pair(prime,width,pow(int.from_bytes(controller,'big'),exponent,prime),intermediate,committed)
