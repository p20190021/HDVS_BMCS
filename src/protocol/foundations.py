"""Phase 4.3.1 shared identity encodings; no GDH/evidence/result formats."""
from dataclasses import dataclass
from eth_account.messages import encode_typed_data
from eth_utils import keccak, to_checksum_address
from crypto.codec import abi

EPOCH_CONFIG_ABI = '(uint64,uint64,uint64,uint64,uint64,uint32,uint32,uint8,uint32,uint16,uint16)'
ECONOMICS_ABI = '(uint256,uint256,uint256,uint256,uint256,uint256,uint32,uint32,uint32,uint16,uint16,uint16,uint256)'
TASK_CONFIG_ABI = '(bytes32,address,uint32,uint16,uint64,uint64,uint64,' + ECONOMICS_ABI + ',bytes,' + EPOCH_CONFIG_ABI + '[])'
TASK_CONFIG_FIELDS = ('taskId','serviceProvider','publisherCount','minimumReputation','membershipEnd','setupEnd','setupChallengeDuration','economics','sensingRequirements','epochs')
FIELD_PRIME = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F


def public_key_address(public_key):
    key = bytes(public_key)
    if len(key) != 64:
        raise ValueError('public key must be 64-byte big-endian x || y')
    x, y = int.from_bytes(key[:32], 'big'), int.from_bytes(key[32:], 'big')
    if x >= FIELD_PRIME or y >= FIELD_PRIME or y*y % FIELD_PRIME != (pow(x, 3, FIELD_PRIME)+7) % FIELD_PRIME:
        raise ValueError('invalid secp256k1 point')
    address = to_checksum_address(keccak(key)[-20:])
    if int(address, 16) == 0:
        raise ValueError('zero signing address')
    return address


def canonical_roster(addresses):
    """Normalize the committed protocol order; never silently sort/reorder it."""
    result = tuple(to_checksum_address(a) for a in addresses)
    if not result or len(set(result)) != len(result) or any(int(a, 16) == 0 for a in result):
        raise ValueError('nonempty unique nonzero roster required')
    return result


@dataclass(frozen=True)
class ServiceIdentity:
    sp: str
    public_key: bytes
    signer: str
    version: int
    mode: int

    def __post_init__(self):
        object.__setattr__(self, 'sp', to_checksum_address(self.sp))
        object.__setattr__(self, 'public_key', bytes(self.public_key))
        object.__setattr__(self, 'signer', to_checksum_address(self.signer))
        if int(self.sp, 16) == 0 or self.signer != public_key_address(self.public_key):
            raise ValueError('SP/key/address mismatch')
        if not 0 < self.version < 2**64 or self.mode not in (1, 2):
            raise ValueError('identity version/mode')


def encode_task_config(config):
    """Canonical immutable task terms; subscribers join through funded transactions."""
    return abi([TASK_CONFIG_ABI], [config])


def simulated_identity_message(chain_id, registry, sp, public_key, nonce):
    public_key_address(public_key)
    registry, sp = to_checksum_address(registry), to_checksum_address(sp)
    if not 0 < chain_id < 2**256 or not int(registry, 16) or not int(sp, 16) or len(nonce) != 32 or nonce == bytes(32):
        raise ValueError('simulation registration context')
    return encode_typed_data(full_message={
        'types': {
            'EIP712Domain': [{'name': 'name', 'type': 'string'}, {'name': 'version', 'type': 'string'},
                            {'name': 'chainId', 'type': 'uint256'}, {'name': 'verifyingContract', 'type': 'address'}],
            'SimulatedServiceIdentity': [{'name': 'sp', 'type': 'address'}, {'name': 'keyHash', 'type': 'bytes32'},
                                         {'name': 'nonce', 'type': 'bytes32'}]},
        'primaryType': 'SimulatedServiceIdentity',
        'domain': {'name': 'HDVS-BMCS-SimulatedIdentity', 'version': '1', 'chainId': chain_id, 'verifyingContract': registry},
        'message': {'sp': sp, 'keyHash': keccak(public_key), 'nonce': nonce}})


def sensing_requirements(sensor_types,intervals,frequency,duration):
    """Immutable task compatibility terms: sensor types, SIL, F and TD."""
    if not sensor_types or not intervals or frequency<=0 or duration<=0 or any(a>=b for a,b in intervals):
        raise ValueError('sensing requirements')
    return abi(['string[]','uint64[2][]','uint32','uint64'],[sensor_types,intervals,frequency,duration])
