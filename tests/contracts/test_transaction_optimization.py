"""Phase4.4C targeted creator/configuration/packed-output regression entry points."""
from pathlib import Path
import pytest
from brownie import accounts,web3
import test_study_economics as previous
from test_study_economics import live,form,send,advance
from protocol.deployment import create_task,enforce_transaction_cap
from protocol.key_setup import admit_member
from protocol.foundations import encode_task_config
from eth_utils import keccak

def test_creation_is_unfunded_creator_first_and_variable_configuration_roundtrips(live):
    b,w,initial,subs,pubs,cfg,actors=form(live,ns=2,np=2)
    terms=list(cfg);terms[0]=keccak(b'variable compact task terms')
    epochs=list(cfg[-1]);p=list(epochs[0]);p[6]=20;epochs.append(tuple([2,p[1]+1000,p[2]+1000,p[3]+1000,123,2,20,1,2,7000,8000]));terms[-1]=tuple(epochs);terms=tuple(terms)
    c,r=create_task(web3,b,actors[subs[0].address],terms)
    assert web3.eth.get_transaction(r.transactionHash)['value']==0
    assert c.functions.subscriberRoster().call()==[] and int(c.functions.currentGC().call(),16)==0
    assert c.functions.funds(subs[0].address).call()[6]==0
    assert bytes(c.functions.attemptDHPublic(1,subs[0].address).call())==b''
    assert bytes(c.functions.config().call())==encode_task_config(terms)
    amount=c.functions.requiredAdvance(True).call()
    send(c.functions.subscribeWithDH(1,actors[subs[1].address].public(c.address,1)),subs[1],amount,label='creator_position_frontrun_rejected',success=False)
    admit_member(actors[subs[0].address],web3,b.address,c.address,'subscriber')
    admit_member(actors[subs[1].address],web3,b.address,c.address,'subscriber')
    assert c.functions.subscriberRoster().call()==[a.address for a in subs]
    assert c.functions.currentGC().call()==subs[0].address
    assert bytes(c.functions.config().call())==encode_task_config(terms)
    empty=list(terms);empty[0]=keccak(b'unsubscribed task');empty,_=create_task(web3,b,actors[subs[0].address],tuple(empty))
    advance(terms[4]);send(empty.functions.selectPublishers(),accounts[0],label='unfunded_selection_rejected',success=False)
    send(empty.functions.terminateSetup(),accounts[0],label='unsubscribed_deadline_termination')
    assert empty.functions.terminationReason().call()==2
    send(empty.functions.payment(),accounts[0],label='unfunded_task_terminal_accounting')
    enforce_transaction_cap(web3)
    with pytest.raises(ValueError,match='transaction gas cap'):
        web3.eth.send_transaction({'from':accounts[0].address,'to':accounts[0].address,'gas':16777217})
