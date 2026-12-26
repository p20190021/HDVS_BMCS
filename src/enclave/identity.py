"""Explicit separate-process simulation label and current source measurement."""
from pathlib import Path
from eth_utils import keccak

MODE='SIMULATED_TEE'
CONFIG=keccak(text='single-key/service-admission/no-key-import/functional-only/v2')


def measurement():
    root=Path(__file__).resolve().parents[1]
    paths=sorted(p for d in ('enclave','crypto','protocol','validation') for p in (root/d).glob('*.py'))
    return keccak(b''.join(str(p.relative_to(root)).replace('\\','/').encode()+b'\x00'+p.read_bytes() for p in paths))


