"""Phase4.4B affected-mechanism regressions; real contracts, LocalCAS only for unit fixtures."""
from pathlib import Path
import pytest
from brownie import accounts,web3
import test_study_economics as previous
from test_study_economics import live,form,establish,evidence,send,advance
from protocol.deployment import create_task
from protocol.key_setup import admit_member,participant_key_challenge,resolve_from_registered_information
from protocol.runtime import recover_subscriber_epoch,assess_epoch,submit_claim,ExecutionFailure
from crypto.codec import abi
from eth_utils import keccak


def test_replacement_retains_selected_publisher_after_other_task_reputation_change(live):
    data=form(live,ns=2,np=2,reserves=2);b,w,c,subs,pubs,cfg,actors=data
    advance(cfg[4]);send(c.functions.selectPublishers(),accounts[0]);assert c.functions.publisherRoster().call()==[a.address for a in pubs[:2]]
    # A legitimate second task establishes a penalty against P1 before the first task's dispute.
    now=web3.eth.get_block('latest').timestamp;end=now+2000;start=end+100
    cfg2=(keccak(b'another independently funded task'),accounts[0].address,2,0,now+100,end,120,cfg[7],cfg[8],((1,start,start+20,start+40,30,5,10,0,1,5000,6666),))
    other,_=create_task(web3,b,actors[subs[0].address],cfg2)
    admit_member(actors[subs[0].address],web3,b.address,other.address,'subscriber')
    admit_member(actors[subs[1].address],web3,b.address,other.address,'subscriber')
    for a in (pubs[1],pubs[3]):admit_member(actors[a.address],web3,b.address,other.address,'publisher')
    otherdata=(b,w,other,subs,[pubs[1],pubs[3]],cfg2,actors)
    _,otherstore,_,_=establish(otherdata,activate=False)
    send(participant_key_challenge(actors[pubs[1].address],web3,b.address,other.address,1,0),pubs[1])
    send(resolve_from_registered_information(web3,b.address,other.address,1,0,otherstore,w),accounts[0])
    assert b.functions.reputationOf(pubs[1].address).call()<b.functions.reputationOf(pubs[2].address).call()
    setup,store,_,_=establish(data,activate=False)
    send(participant_key_challenge(actors[pubs[0].address],web3,b.address,c.address,1,0),pubs[0])
    send(resolve_from_registered_information(web3,b.address,c.address,1,0,store,w),accounts[0])
    assert c.functions.publisherRoster().call()==[pubs[1].address,pubs[2].address]
    assert c.functions.funds(pubs[2].address).call()[4]==0
    assert c.functions.funds(pubs[1].address).call()[4]>0
    for who in (*c.functions.subscriberRoster().call(),*c.functions.publisherRoster().call()):
        admit_member(actors[who],web3,b.address,c.address,'subscriber' if who in c.functions.subscriberRoster().call() else 'publisher')
    fresh,_,_,_=establish(data)
    assert fresh.attempt==2 and fresh.publishers==(pubs[1].address,pubs[2].address)


def test_nonassigned_validation_and_recovery_precede_claim(live,monkeypatch):
    data=form(live,ns=2,np=2);b,w,c,subs,pubs,cfg,actors=data;setup,storage,_,_=establish(data)
    expected=evidence(data,setup,storage,0);events=[];consumed=[]
    import protocol.runtime as runtime
    original=runtime.validate;runs=[]
    def counted(*args,**kwargs):runs.append(1);return original(*args,**kwargs)
    monkeypatch.setattr(runtime,'validate',counted)
    recovered=recover_subscriber_epoch(actors[subs[1].address],web3,b.address,c.address,0,storage,events)
    assert recovered.originals==expected and c.functions.epochClaim(0).call()[3]==0 and len(runs)==1
    assess_epoch(actors[subs[1].address],web3,b.address,c.address,0,storage,lambda data,q:consumed.append(data),events,recovered=recovered)
    assert consumed==[expected] and any(e['event']=='data_recovered' for e in events)
    claim,_=assess_epoch(actors[subs[0].address],web3,b.address,c.address,0,storage)
    submit_claim(web3,b.address,c.address,0,claim,subs[0].address)
    assess_epoch(actors[subs[1].address],web3,b.address,c.address,0,storage,lambda data,q:consumed.append(data),events,recovered=recovered)
    assert consumed==[expected,expected] and len(runs)==2
    assert c.functions.epochClaim(0).call()[3]==1
    import json
    (previous.OUT/'nonassigned_timing_events.json').write_text(json.dumps(events,indent=2))
    assert w.call('status')['validation_runs']==0  # No dependence on independent verification.
