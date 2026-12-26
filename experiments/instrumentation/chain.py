"""Receipt instrumentation and explicit reference/extended local gas profiles."""
import time
from dataclasses import dataclass,asdict
from web3 import Web3
from experiments.baselines.shared.runtime import Chain,transaction_hash_from_error,json_default
from .records import CURRENT

@dataclass(frozen=True)
class Profile:
    name:str='reference-cap'
    transaction_cap:int=16777216
    rpc:str='http://127.0.0.1:18547'
    fork:str='shanghai'
    native_eip7825:bool=False
    @classmethod
    def extended(cls,rpc='http://127.0.0.1:18548',cap=200000000):return cls('extended-local-characterization',cap,rpc)

class MeasuredChain(Chain):
    def __init__(self,profile,output,records):
        self.profile=profile;self.records=records
        super().__init__(profile.rpc,output)
        if profile.name!='reference-cap':self.w3.middleware_onion.remove('hdvs-reference-transaction-cap')
        self.records.emit('environment',operation='chain_profile',profile=asdict(profile),client=self.w3.client_version,block_gas_limit=self.w3.eth.get_block('latest').gasLimit,scope='Shanghai cap-enforced approximation, not native Fusaka')
    def send(self,fn,who=None,value=0,label=None,success=True):
        allowance=min(self.profile.transaction_cap,self.w3.eth.get_block('latest').gasLimit);start=time.perf_counter_ns();operation=label or getattr(fn,'fn_name','deployment')
        try:h=fn.transact({'from':who or self.owner,'value':value,'gas':allowance})
        except ValueError as exc:
            h=transaction_hash_from_error(exc)
            if h is None:
                self.records.emit('transaction',operation=operation,status='NOT_MINED',failure_class='rpc_or_inclusion_failure',profile=self.profile.name,error_type=type(exc).__name__);raise
        receipt=self.w3.eth.wait_for_transaction_receipt(h);end=time.perf_counter_ns();tx=self.w3.eth.get_transaction(h)
        row={'operation':operation,'transaction':receipt.transactionHash.hex(),'status':receipt.status,'gas_used':receipt.gasUsed,'calldata_bytes':len(tx['input']),'gas_allowance':tx['gas'],'submit_to_receipt_seconds':(end-start)/1e9,'transaction_record':dict(tx),'receipt':dict(receipt)}
        self.transactions.append(row);self.flush();block=self.w3.eth.get_block(receipt.blockNumber)
        failure='negative_probe' if not success else ('gas_exhaustion' if not receipt.status and receipt.gasUsed==tx['gas'] else ('revert' if not receipt.status else None))
        self.records.emit('transaction_summary' if hasattr(self,'observer') else 'transaction',operation=operation,transaction_hash=receipt.transactionHash.hex(),task=tx['to'],actor=tx['from'],receipt_status=receipt.status,status='SUCCESS' if receipt.status else 'FAILED',gas_used=receipt.gasUsed,gas_allowance=tx['gas'],calldata_bytes=len(tx['input']),block_gas_limit=block.gasLimit,start_ns=start,end_ns=end,submit_to_receipt_seconds=(end-start)/1e9,profile=self.profile.name,fork=self.profile.fork,failure_class=failure,raw_receipt_reference='transactions.json#'+receipt.transactionHash.hex())
        assert tx['gas']<=self.profile.transaction_cap and receipt.status==int(success),operation
        return receipt

class Clock:
    def __init__(self,chain,logical=True):self.chain=chain;self.records=chain.records;self.logical=logical
    def advance(self,w3,target):
        start=time.perf_counter_ns();seconds=max(0,int(target)-w3.eth.get_block('latest').timestamp)
        if self.logical:
            if seconds:w3.provider.make_request('evm_increaseTime',[seconds]);w3.provider.make_request('evm_mine',[])
        else:
            while w3.eth.get_block('latest').timestamp<target:
                time.sleep(min(1,max(0,target-w3.eth.get_block('latest').timestamp)));w3.provider.make_request('evm_mine',[])
        self.records.emit('clock',operation='logical_clock_advance' if self.logical else 'enforced_idle_wait',start_ns=start,end_ns=time.perf_counter_ns(),virtual_seconds_advanced=seconds if self.logical else 0,actual_idle_seconds=(time.perf_counter_ns()-start)/1e9 if not self.logical else 0,virtual_seconds_added_to_latency=False)
