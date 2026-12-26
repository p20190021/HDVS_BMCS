"""Observe real Web3 submissions/receipts, including unchanged production helpers."""
import inspect,time,json,threading
from .records import CURRENT
from experiments.baselines.shared.runtime import json_default,transaction_hash_from_error

def operation_name():
    frame=inspect.currentframe().f_back
    while frame:
        if frame.f_globals.get('__name__')=='experiments.instrumentation.chain' and isinstance(frame.f_locals.get('operation'),str):return frame.f_locals['operation']
        for name in ('fn','function','call'):
            value=frame.f_locals.get(name);op=getattr(value,'fn_name',None)
            if op:return op
        frame=frame.f_back
    return 'contract_creation_or_transfer'

class RPCObserver:
    def __init__(self,chain):self.chain=chain;self.records=chain.records;self.pending={};self.seen=set();self.lock=threading.Lock()
    def __enter__(self):
        eth=self.chain.w3.eth;self.original={name:getattr(eth,name) for name in ('send_transaction','send_raw_transaction','wait_for_transaction_receipt')}
        for name in ('send_transaction','send_raw_transaction'):
            def submit(*args,_name=name,**kw):
                scope=dict(CURRENT.get());op=scope.get('operation') or operation_name();start=time.perf_counter_ns()
                if _name=='send_transaction':
                    allowance=args[0].get('gas')
                    if allowance is None:raise ValueError('explicit gas allowance required')
                    allowance=int(allowance,16) if isinstance(allowance,str) else allowance
                else:
                    import rlp
                    raw=args[0];raw=bytes.fromhex(raw.removeprefix('0x')) if isinstance(raw,str) else bytes(raw)
                    if raw[0] in (1,2):fields=rlp.decode(raw[1:]);index=3 if raw[0]==1 else 4
                    else:fields=rlp.decode(raw);index=2
                    allowance=int.from_bytes(fields[index],'big')
                if allowance>self.chain.profile.transaction_cap:raise ValueError('submitted gas allowance exceeds selected experimental profile')
                try:h=self.original[_name](*args,**kw)
                except ValueError as exc:
                    h=transaction_hash_from_error(exc)
                    if h is None:
                        self.records.emit('transaction',operation=op,status='NOT_MINED',failure_class='rpc_or_inclusion_failure',profile=self.chain.profile.name);raise
                    with self.lock:self.pending[str(h).removeprefix('0x')]=(start,scope,op)
                    raise
                with self.lock:self.pending[h.hex().removeprefix('0x')]=(start,scope,op)
                return h
            setattr(eth,name,submit)
        def wait(h,*args,**kw):
            receipt=self.original['wait_for_transaction_receipt'](h,*args,**kw);key=receipt.transactionHash.hex().removeprefix('0x')
            with self.lock:
                if key in self.seen:return receipt
                self.seen.add(key);start,scope,op=self.pending.pop(key,(None,dict(CURRENT.get()),'unobserved_submission'))
            end=time.perf_counter_ns();tx=eth.get_transaction(receipt.transactionHash);block=eth.get_block(receipt.blockNumber)
            failure=('gas_exhaustion' if receipt.gasUsed==tx['gas'] else 'revert') if not receipt.status else None
            self.records.emit('transaction',**{**scope,'operation':op,'transaction_hash':receipt.transactionHash.hex(),'task':tx['to'],'actor':tx['from'],'receipt_status':receipt.status,'status':'SUCCESS' if receipt.status else 'FAILED','gas_used':receipt.gasUsed,'gas_allowance':tx['gas'],'calldata_bytes':len(tx['input']),'block_gas_limit':block.gasLimit,'start_ns':start,'end_ns':end,'submit_to_receipt_seconds':(end-start)/1e9 if start else None,'profile':self.chain.profile.name,'fork':self.chain.profile.fork,'failure_class':'negative_probe' if scope.get('negative_probe') else failure,'raw_receipt_reference':'receipts.jsonl#'+receipt.transactionHash.hex()})
            with self.records.lock:
                with (self.records.directory/'receipts.jsonl').open('a') as f:f.write(json.dumps({'transaction':dict(tx),'receipt':dict(receipt),'block_gas_limit':block.gasLimit},default=json_default)+'\n')
            assert tx['gas']<=self.chain.profile.transaction_cap
            return receipt
        eth.wait_for_transaction_receipt=wait;self.chain.observer=self;return self
    def __exit__(self,*args):
        for name,value in self.original.items():setattr(self.chain.w3.eth,name,value)
        del self.chain.observer
