"""Gas-aware registration of an already authenticated, single-file epoch aggregate."""
from time import perf_counter_ns
from .evidence import check_cid

def submit_batches(web3,contract,sp,attempt,e,aggregate_cid,submissions,gas_budget,margin=110,max_batch_size=None,observations=None,on_receipt=None):
    """Estimate each live-state batch; halve only gas-bound candidates, never logical failures."""
    if type(gas_budget)!=int or gas_budget<=0 or type(margin)!=int or margin<100:raise ValueError('gas safety policy')
    if max_batch_size is not None and (type(max_batch_size)!=int or max_batch_size<1):raise ValueError('maximum batch size must be at least one')
    check_cid(aggregate_cid);pending=list(submissions)
    if not pending:raise ValueError('nonempty publisher records required')
    from .foundations import TASK_CONFIG_ABI
    from crypto.codec import canonical_decode
    cfg=canonical_decode([TASK_CONFIG_ABI],bytes(contract.functions.config().call()))[0];deadline=cfg[-1][e][2]
    receipts=[]
    def check_deadline():
        block=web3.eth.get_block('latest')
        if block.timestamp>=deadline:raise ValueError('evidence submission deadline expired')
        return min(gas_budget,block.gasLimit)
    while pending:
        start=perf_counter_ns();budget=check_deadline();count=min(len(pending),max_batch_size or len(pending));trials=[]
        while True:
            call=contract.functions.submitBatchData(attempt,e,aggregate_cid[4:],pending[:count])
            try:estimate=call.estimate_gas({'from':sp})
            except Exception as exc:
                # Contract reverts (signatures/context/duplicates) must propagate unchanged.
                gas_failure=any(s in str(exc).lower() for s in ('out of gas','exceeds block gas limit','gas required exceeds allowance'))
                if not gas_failure:raise
                trials.append({'record_count':count,'status':'GAS_ESTIMATION_LIMIT','error_type':type(exc).__name__})
                if count==1:raise ValueError('single-publisher evidence batch cannot fit configured gas limit') from exc
                count=max(1,count//2);continue
            allowance=(estimate*margin+99)//100
            trials.append({'record_count':count,'estimated_gas':estimate,'gas_allowance':allowance,'budget':budget})
            if allowance<=budget:break
            if count==1:raise ValueError(f'single-publisher evidence batch requires {allowance} gas including margin; budget {budget}')
            count=max(1,count//2)
        # Recheck both the deadline and live block limit immediately before broadcasting.
        budget=check_deadline()
        if allowance>budget:raise ValueError('block gas budget changed before evidence submission')
        submit_start=perf_counter_ns()
        receipt=web3.eth.wait_for_transaction_receipt(call.transact({'from':sp,'gas':allowance,'gasPrice':web3.eth.gas_price}))
        receipt_end=perf_counter_ns()
        tx=web3.eth.get_transaction(receipt.transactionHash);end=perf_counter_ns()
        row={'transaction':receipt.transactionHash.hex(),'record_count':count,'estimated_gas':estimate,'gas_allowance':allowance,'gas_used':receipt.gasUsed,'calldata_bytes':len(tx['input']),'receipt_status':receipt.status,'start_ns':start,'end_ns':end,'batch_elapsed_ms':(end-start)/1e6,'submit_to_receipt_seconds':(receipt_end-submit_start)/1e9,'estimation_attempts':trials,'aggregate_cid':aggregate_cid.hex()}
        if observations is not None:observations.append(row)
        if receipt.status!=1:raise ValueError('evidence batch reverted; no pending publisher records removed')
        receipts.append(receipt);pending=pending[count:]
        if on_receipt is not None:on_receipt(call,receipt,row)
    return receipts
