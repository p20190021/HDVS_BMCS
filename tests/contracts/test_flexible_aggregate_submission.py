"""Phase4.6D Tests A-D; one prepared cohort/file per epoch, no performance campaign."""
import json,time,uuid
from pathlib import Path
from brownie import accounts,web3,chain
import pytest
from test_study_economics import live,form,establish,readings,advance,OUT
from crypto.codec import Signer,abi
from crypto.nonce import NonceStore
from protocol.evidence_workflow import generate_report,publish_aggregate,submit_batches
from protocol.storage import IPFSStorage
from protocol.runtime import assess_epoch,submit_claim,RuntimeService,WorkerPool
from eth_utils import keccak

def test_flexible_aggregate_tests_A_B_C_D(live):
    data=form(live,ns=1,np=6,ne=3);broker,worker,c,subs,pubs,cfg,actors=data;setup,_,_,_=establish(data)
    pool=WorkerPool();pool.add(worker);ipfs=IPFSStorage('http://127.0.0.1:15001',events=[]);service=RuntimeService(web3,broker.address,ipfs,pool)
    journal=OUT/('nonces-'+uuid.uuid4().hex+'.sqlite');nonces=NonceStore.create(journal);handles={};results=[];D={}
    def reject(call):
        with pytest.raises(Exception):call.call({'from':accounts[0].address})
    for e,case in enumerate(('A','B','C')):
        epoch=cfg[-1][e];originals=readings(6,5);packets=[]
        for i,p in enumerate(setup.publishers):
            a=next(a for a in pubs if a.address==p)
            packets.append(generate_report(actors[p],setup,epoch,originals[i],Signer(a.private_key),nonces,handles))
        before_puts=sum(v['operation']=='block/put' for v in ipfs.events);reference,rows=publish_aggregate(setup,epoch,packets,ipfs)
        assert sum(v['operation']=='block/put' for v in ipfs.events)==before_puts+1
        reject(c.functions.submitBatchData(1,e,reference[4:],rows));D['before_collection_rejected']=True
        advance(epoch[1]);full=c.functions.submitBatchData(1,e,reference[4:],rows).estimate_gas({'from':accounts[0].address})
        one=c.functions.submitBatchData(1,e,reference[4:],rows[:1]).estimate_gas({'from':accounts[0].address})
        normal_budget=min(16777216,web3.eth.get_block('latest').gasLimit)
        budget=((full*110+99)//100+(one*110+99)//100)//2 if case=='C' else normal_budget
        observations=[]
        def partial(call,receipt,row):
            if case!='B' or len(observations)!=1:return
            assert c.functions.submissionCount(e).call()==3 and bytes(c.functions.aggregateCID(e).call())==reference[4:]
            c.functions.submitBatchData(1,e,reference[4:],rows[3:]).call({'from':accounts[0].address})
            reject(c.functions.submitBatchData(1,e,keccak(b'different aggregate'),rows[3:]));D['CID_replacement_rejected']=True
            reject(c.functions.submitBatchData(1,e,reference[4:],rows[:1]));D['cross_batch_duplicate_rejected']=True
            bad=list(rows[3:]);p,(hd,hc,sig)=bad[0];bad[0]=(p,(hd,hc,bytes(65)))
            reject(c.functions.submitBatchData(1,e,reference[4:],bad));D['invalid_signature_rejected']=True
            reject(c.functions.submitBatchData(1,e,reference[4:],[]));D['empty_batch_rejected']=True
            # Full file is already pinned; only blockchain registration is partial.
            snapshot=web3.provider.make_request('evm_snapshot',[])['result']
            try:
                seconds=max(0,epoch[2]-web3.eth.get_block('latest').timestamp)
                web3.provider.make_request('evm_increaseTime',[seconds]);web3.provider.make_request('evm_mine',[])
                assert c.functions.evidenceState(e).call()==2;D['partial_registration_not_complete_at_freeze']=True
                reject(c.functions.submitBatchData(1,e,reference[4:],rows[3:]));D['after_freeze_submission_rejected']=True
            finally:
                assert web3.provider.make_request('evm_revert',[snapshot])['result'];chain.sleep(0)
        start=time.perf_counter_ns()
        receipts=submit_batches(web3,c,accounts[0].address,1,e,reference,rows,budget,max_batch_size=3 if case=='B' else None,observations=observations,on_receipt=partial)
        elapsed=(time.perf_counter_ns()-start)/1e6
        if case=='A':assert [r['record_count'] for r in observations]==[6]
        if case=='B':assert [r['record_count'] for r in observations]==[3,3]
        if case=='C':
            assert len(receipts)>1 and observations[0]['estimation_attempts'][0]['record_count']==6
            assert observations[0]['estimation_attempts'][0]['gas_allowance']>budget
        assert c.functions.submissionCount(e).call()==6 and bytes(c.functions.aggregateCID(e).call())==reference[4:]
        assert c.functions.evidenceState(e).call()==0;advance(epoch[2]);assert c.functions.evidenceState(e).call()==1
        get_count=sum(v['operation']=='block/get' for v in ipfs.events)
        claim,recovered=assess_epoch(actors[subs[0].address],web3,broker.address,c.address,e,ipfs)
        assert recovered==originals and sum(v['operation']=='block/get' for v in ipfs.events)==get_count+1
        submit_claim(web3,broker.address,c.address,e,claim,subs[0].address);verified=service.process_epoch(c.address,e)
        assert verified.output()==claim.outputs()
        status=worker.task_gdh_status(c.address,1);assert 0 not in status['checked_groups']
        advance(c.functions.epochClaim(e).call()[2]);service.finalize_epoch(c.address,e)
        txs=[]
        for receipt in receipts:
            tx=web3.eth.get_transaction(receipt.transactionHash);txs.append({'transaction':dict(tx),'receipt':dict(receipt)})
        results.append({'case':case,'publisher_records_per_transaction':[r['record_count'] for r in observations],'transaction_count':len(receipts),'observations':observations,'normal_budget_unchanged':normal_budget,'functional_budget':budget,'aggregate_cid':reference.hex(),'IPFS_publications':1,'subscriber_logical_retrievals':1,'numerical_and_original_recovery':'PASS','mandatory_independent_verification':'PASS','actual_gas':sum(r.gasUsed for r in receipts),'calldata_bytes':sum(r['calldata_bytes'] for r in observations),'registration_elapsed_ms':elapsed,'transactions':txs})
    result={'status':'PASS','implementation':'production','Tests_A_B_C':results,'Test_D':D,'scope':'Functional checks only; TestB elapsed includes partial-state diagnostics, not comparative timing'}
    target=Path('archive/source_changes/phase4_6D/production_tests.json')
    target.write_text(json.dumps(result,indent=2,default=lambda v:'0x'+v.hex() if isinstance(v,bytes) else dict(v)))
