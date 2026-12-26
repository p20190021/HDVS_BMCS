"""Finalized task-attempt GDH. Variable-time functional simulation, not hardware.

Public serialization contains no private exponent, pairwise residue or master.
Superseded per-group wire/ACK classes are archived; one pair per task attempt.
"""
from dataclasses import dataclass, field
from math import gcd
import secrets
from eth_utils import keccak, to_checksum_address
from .codec import abi, canonical_decode
from .parameters import P, Q, R, G, WIDTH, element, fixed
from protocol.foundations import canonical_roster

FILE_ABI = '(address,uint64,(uint32,address[],bytes[],bytes32)[])'


def enclave_dh_digest(task, attempt, public):
    if not 0 < attempt < 2**64:
        raise ValueError('attempt')
    element(public, public=True)
    return keccak(abi(['address', 'uint64', 'bytes'], [to_checksum_address(task), attempt, public]))


@dataclass(frozen=True)
class Setup:
    task: str
    attempt: int
    sp: str
    subscribers: tuple
    publishers: tuple
    enclave: str
    public_values: tuple

    def __post_init__(self):
        for name in ('task', 'sp', 'enclave'):
            object.__setattr__(self, name, to_checksum_address(getattr(self, name)))
        object.__setattr__(self, 'subscribers', canonical_roster(self.subscribers))
        object.__setattr__(self, 'publishers', canonical_roster(self.publishers))
        object.__setattr__(self, 'public_values', tuple(bytes(v) for v in self.public_values))
        members = (*self.subscribers, *self.publishers, self.enclave)
        if not 0 < self.attempt < 2**64 or len(self.publishers) < 2 or not int(self.task, 16):
            raise ValueError('task/attempt/minimum cohort')
        if len(set(members)) != len(members) or self.sp in members or not int(self.sp, 16) or not int(self.enclave, 16):
            raise ValueError('overlapping/invalid roles')
        if len(members) != len(self.public_values):
            raise ValueError('registered public roster')
        for value in self.public_values:
            element(value, public=True)

    @property
    def controller(self): return self.subscribers[0]

    @property
    def members(self): return (*self.subscribers, *self.publishers, self.enclave)

    @property
    def groups(self):
        return ((*self.subscribers, *self.publishers), *(tuple((*self.subscribers, p, self.enclave)) for p in self.publishers))

    def public(self, member): return self.public_values[self.members.index(to_checksum_address(member))]


class GroupInformationError(ValueError):
    def __init__(self, reason, group=None):
        self.reason, self.group = reason, group
        super().__init__(reason)


def encode_information(setup, records):
    return abi([FILE_ABI], [(setup.task, setup.attempt, records)])


def decode_information(setup, blob, committed_hashes):
    try:
        task, attempt, records = canonical_decode([FILE_ABI], blob)[0]
    except Exception as exc:
        raise GroupInformationError('MALFORMED_FILE') from exc
    if to_checksum_address(task) != setup.task or attempt != setup.attempt:
        raise GroupInformationError('STALE_OR_WRONG_CONTEXT')
    if len(records) != len(setup.groups) or len(committed_hashes) != len(records):
        raise GroupInformationError('INCOMPLETE_GROUPS')
    for i, (index, members, values, commitment) in enumerate(records):
        if index != i or tuple(to_checksum_address(m) for m in members) != setup.groups[i] or len(values) != len(members)-1:
            raise GroupInformationError('GROUP_MEMBERSHIP_OR_ORDER', i)
        if commitment == bytes(32) or commitment != committed_hashes[i]:
            raise GroupInformationError('COMMITMENT_RECORD_MISMATCH', i)
        try:
            for value in values: element(value)  # Intermediate Y need not have full order.
        except ValueError as exc:
            raise GroupInformationError('INVALID_INTERMEDIATE', i) from exc
    return records


@dataclass(repr=False)
class _Attempt:
    exponent: int = field(repr=False)
    public: bytes
    masters: dict = field(default_factory=dict, repr=False)
    generated_file: bytes = field(default=b'', repr=False)
    checked: bool = False
    roster: bytes = b''
    rejected: bool = False


class TaskParticipant:
    def __init__(self, address):
        self.address = to_checksum_address(address)
        if not int(self.address, 16): raise ValueError('owner identity')
        self._attempts = {}

    def public(self, task, attempt):
        task = to_checksum_address(task)
        if not int(task, 16) or not 0 < attempt < 2**64: raise ValueError('task/attempt')
        key = (task, attempt)
        if key not in self._attempts:
            while True:
                x = secrets.randbelow(Q-2)+2
                if gcd(x, Q) == 1: break
            self._attempts[key] = _Attempt(x, fixed(pow(G, x, P)))
        if self._attempts[key].rejected: raise ValueError('rejected attempt')
        return self._attempts[key].public

    def _local(self, setup):
        state = self._attempts.get((setup.task, setup.attempt))
        if self.address not in setup.members or state is None or state.rejected or state.public != setup.public(self.address):
            raise ValueError('not authorized or registered local key replaced')
        roster = keccak(abi(['address[]', 'bytes[]'], [setup.members, setup.public_values]))
        if state.roster and state.roster != roster: raise ValueError('attempt roster changed')
        state.roster = roster
        return state

    @staticmethod
    def _product(values):
        product = 1
        for value in values:
            if value % R == 0: raise ValueError('degenerate pairwise residue')
            product = product*value % Q
        if product in (0, R): raise ValueError('degenerate exponent product')
        return product

    def build_information(self, setup):
        state = self._local(setup)
        if self.address != setup.controller: raise ValueError('GC only')
        if state.generated_file: return state.generated_file
        pairs = {m: pow(element(setup.public(m), True), state.exponent, P) for m in setup.members if m != self.address}
        records = []
        for group, members in enumerate(setup.groups):
            peers = members[1:]
            values = tuple(fixed(pow(G, self._product(pairs[j] for j in peers if j != m), P)) for m in peers)
            master = fixed(pow(G, self._product(pairs[m] for m in peers), P))
            element(master)
            for y in values: element(y)
            state.masters[group] = master
            records.append((group, members, values, keccak(master)))
        state.generated_file = encode_information(setup, records)
        return state.generated_file

    def accept_information(self, setup, blob, committed_hashes):
        state = self._local(setup)
        # A failed check revokes local usability; no inference of participant guilt.
        state.checked = False
        try:
            records = decode_information(setup, blob, committed_hashes)
        except GroupInformationError as exc:
            return {'ok': False, 'failures': [{'group': exc.group, 'reason': exc.reason, 'fault_attributed': False}]}
        derived = {}; failures = []
        pair = None
        if self.address != setup.controller:
            pair = pow(element(setup.public(setup.controller), True), state.exponent, P)
            if pair % R == 0: raise ValueError('degenerate pairwise residue')
        for group, members, values, commitment in records:
            members = tuple(to_checksum_address(m) for m in members)
            if self.address not in members: continue
            if self.address == setup.controller:
                if blob != state.generated_file: raise ValueError('GC file replaced')
                master = state.masters[group]
            else:
                master = fixed(pow(element(values[members.index(self.address)-1]), pair, P))
                element(master)
            if keccak(master) != commitment:
                failures.append({'group': group, 'reason': 'MASTER_HASH_MISMATCH', 'fault_attributed': False})
            else: derived[group] = master
        if not failures:
            state.masters = derived;state.checked = True
        return {'ok': not failures, 'checked_groups': tuple(derived), 'failures': failures}

    def master(self, setup, group):
        state = self._local(setup)
        if not state.checked or group not in state.masters: raise ValueError('key not locally verified/authorized')
        return state.masters[group]

    def reject(self, task, attempt, retain_exponent=False):
        """Called after authoritative invalidation; retain only a pending enclave dispute exponent where needed."""
        state = self._attempts.get((to_checksum_address(task), attempt))
        if state is not None:
            state.rejected = True; state.checked = False
            state.masters.clear(); state.generated_file = b''
            if not retain_exponent:self._attempts.pop((to_checksum_address(task),attempt),None)

    def encrypted_challenge(self,setup,group,public,aad):
        """Owner-local encryption before atomic invalidation; no plaintext-export API."""
        from .key_dispute import seal_exponent
        state=self._local(setup)
        if not 0<=group<len(setup.groups) or self.address not in setup.groups[group][1:]:raise ValueError('challenge group eligibility')
        return seal_exponent(public,fixed(state.exponent),aad)

    def status(self, task, attempt):
        state = self._attempts.get((to_checksum_address(task), attempt))
        return {'present': state is not None, 'locally_checked': bool(state and state.checked),
                'checked_groups': tuple(state.masters) if state and state.checked else ()}
