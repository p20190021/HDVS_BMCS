"""Domain for current single-identity service registration."""
from dataclasses import dataclass
from eth_utils import to_checksum_address

@dataclass(frozen=True)
class ServiceDomain:
    chain_id:int
    contract:str
    def __post_init__(self):
        object.__setattr__(self,'contract',to_checksum_address(self.contract))
        if not 0<self.chain_id<2**256 or int(self.contract,16)==0:raise ValueError('service domain')
    def values(self):return self.chain_id,self.contract

