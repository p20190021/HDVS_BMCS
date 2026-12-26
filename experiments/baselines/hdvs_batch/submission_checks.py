"""Read-only/reverted TestD probes against a genuinely partial registration state."""
from eth_utils import keccak

def partial_checks(w3,c,sp,e,reference,rows,registered_count,freeze_time):
    checks={};remaining=rows[registered_count:]
    assert 0<registered_count<len(rows) and c.functions.submissionCount(e).call()==registered_count
    c.functions.submitBatchData(1,e,reference[4:],remaining).call({'from':sp})
    def reject(label,cid,batch):
        try:c.functions.submitBatchData(1,e,cid,batch).call({'from':sp})
        except Exception:checks[label]=True
        else:raise AssertionError(label+' accepted')
    reject('CID_replacement_rejected',keccak(b'different aggregate'),remaining)
    reject('cross_batch_duplicate_rejected',reference[4:],rows[:1])
    bad=list(remaining);p,(hd,hc,sig)=bad[0];bad[0]=(p,(hd,hc,bytes(65)))
    reject('invalid_signature_rejected',reference[4:],bad)
    from protocol.evidence_submission import submit_batches
    observations=[];nonce=w3.eth.get_transaction_count(sp)
    try:submit_batches(w3,c,sp,1,e,reference,bad,min(16777216,w3.eth.get_block('latest').gasLimit),observations=observations)
    except Exception:checks['logical_revert_propagates_without_successful_splitting']=True
    else:raise AssertionError('logical signature failure treated as successful splitting')
    assert not observations and w3.eth.get_transaction_count(sp)==nonce
    reject('empty_batch_rejected',reference[4:],[])
    snapshot=w3.provider.make_request('evm_snapshot',[])['result']
    try:
        delta=max(0,freeze_time-w3.eth.get_block('latest').timestamp)
        w3.provider.make_request('evm_increaseTime',[delta]);w3.provider.make_request('evm_mine',[])
        assert c.functions.evidenceState(e).call()==2;checks['partial_registration_not_complete_at_freeze']=True
        reject('after_freeze_submission_rejected',reference[4:],remaining)
        assert bytes(c.functions.aggregateCID(e).call())==reference[4:]
    finally:assert w3.provider.make_request('evm_revert',[snapshot])['result']
    return checks
