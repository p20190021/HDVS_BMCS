"""Phase4.4D focused registration, confidentiality and signed-enforcement checks."""
import json
from dataclasses import replace
import pytest
from brownie import accounts,web3,chain
import test_study_economics as old
from test_study_economics import live,form,establish,send,advance
from protocol.deployment import create_task
from protocol.key_setup import task_snapshot,recorded_setup,activation_after_public_checks,participant_key_challenge,process_setup_challenges,admit_member
from enclave.process import EmulatorProcess
from enclave.service import ServiceDomain
from crypto.codec import Signer,canonical_decode
from crypto.key_dispute import seal_exponent,exponent_aad,RESULT_TYPES,dispute_context
from crypto.task_gdh import FILE_ABI
from crypto.parameters import P,G,WIDTH
from key_generation_reference import outcome as reference_outcome
from eth_utils import keccak


def test_encryption_registration_authentication_immutability_and_pinned_history(live):
    b,w,c,subs,pubs,cfg,actors=form(live,ns=2,np=2)
    sp=accounts[0].address;key1=bytes(b.functions.enclaveEncryptionKey(sp,1).call())
    assert key1!=bytes(32)
    with EmulatorProcess(sp,registry_domain=ServiceDomain(chain.id,b.address)) as replacement:
        send(b.functions.requestRegistrationNonce(),accounts[0]);r=replacement.service_identity_registration(sp,bytes(b.functions.registrationNonce(sp).call()))
        send(b.functions.registerSimulatedIdentity(r['public_key'],r['signature']),accounts[0])
        reply=replacement.encryption_key_registration(sp,2);key=reply['public_key'];sig=reply['signature']
        send(b.functions.registerEnclaveEncryptionKey(bytes([key[0]^1])+key[1:],sig),accounts[0],label='substitute_encryption_key_rejected',success=False)
        send(b.functions.registerEnclaveEncryptionKey(key,Signer().sign_digest(keccak(b'not enclave'))),accounts[0],label='unauthorized_encryption_signature_rejected',success=False)
        wrong_version=replacement.encryption_key_registration(sp,1)
        send(b.functions.registerEnclaveEncryptionKey(key,wrong_version['signature']),accounts[0],label='wrong_encryption_version_rejected',success=False)
        send(b.functions.registerEnclaveEncryptionKey(key,sig),accounts[0],label='replacement_encryption_key_registration')
        send(b.functions.registerEnclaveEncryptionKey(key,sig),accounts[0],label='encryption_key_overwrite_rejected',success=False)
        assert bytes(b.functions.enclaveEncryptionKey(sp,1).call())==key1
        assert c.functions.enclaveIdentity().call()[2]==1
        assert bytes(task_snapshot(web3,b.address,c.address)['encryption_key'])==key1
        assert len(w.task_dh_public(c.address)['public'])==384
        assert set(reply)=={'public_key','signature'}


def test_registration_keeps_encoding_checks_and_offchain_element_validation(live):
    b,w,prior,subs,pubs,cfg,actors=form(live,ns=2,np=2)
    values=list(cfg);values[0]=keccak(b'public element validation remains offchain');c,_=create_task(web3,b,actors[subs[0].address],tuple(values))
    amount=c.functions.requiredAdvance(True).call()
    send(c.functions.subscribeWithDH(1,bytes(383)),subs[0],amount,label='wrong_DH_encoding_rejected',success=False)
    send(c.functions.subscribeWithDH(1,bytes(384)),subs[0],amount,label='encoded_malformed_subscriber_DH_registered')
    for i,a in enumerate(pubs):
        value=bytes(384) if i==0 else actors[a.address].public(c.address,1)
        send(c.functions.reservePublisherWithDH(1,value),a,c.functions.requiredAdvance(False).call(),label='representation_only_publisher_registration')
    advance(cfg[4]);send(c.functions.selectPublishers(),accounts[0])
    value=w.task_dh_public(c.address);send(c.functions.registerEnclaveDH(value['public'],value['signature']),accounts[0],label='signed_enclave_registration')
    with pytest.raises(ValueError,match='group element'):recorded_setup(web3,b.address,c.address)
    with pytest.raises(ValueError,match='group element'):activation_after_public_checks(web3,b.address,c.address,old.LocalCAS(old.OUT/'not_used'))
    send(c.functions.activateSetup(),subs[0],label='non_SP_activation_rejected',success=False)
    assert not c.functions.keyActive().call() and not any(c.functions.excluded(a.address).call() for a in [*subs,*pubs])


def test_atomic_ciphertext_and_confirmed_event(live):
    data=form(live,ns=2,np=2,reserves=2);b,w,c,subs,pubs,cfg,actors=data;setup,store,hashes,blob=establish(data,activate=False)
    assert w.task_gdh_status(c.address,1)['locally_checked']
    assert not c.events.SetupChallenged().get_logs(fromBlock=0,toBlock='latest')
    before=tuple(c.functions.keyChallenge(1).call())
    for value in (b'',bytes(383),bytes(431),bytes(433)):
        send(c.functions.keyGenerationChallenge(1,0,value),pubs[0],label='invalid_cipher_length_rejected',success=False)
        assert not c.functions.setupRejected().call() and not c.functions.setupDisputePending().call()
        assert tuple(c.functions.keyChallenge(1).call())==before
    send(c.functions.keyGenerationChallenge(1,1,bytes(432)),accounts[0],label='nonempty_enclave_cipher_rejected',success=False)
    send(c.functions.keyGenerationChallenge(1,3,bytes(432)),pubs[2],label='out_of_group_reserve_challenge_rejected',success=False)
    assert tuple(c.functions.keyChallenge(1).call())==before and not c.functions.setupRejected().call()
    call=participant_key_challenge(actors[pubs[0].address],web3,b.address,c.address,1,0)
    with pytest.raises(ValueError):w.verify_key_dispute(c.address,1,0,blob)
    receipt=send(call,pubs[0],label='atomic_challenge_and_encrypted_evidence')
    assert len(c.functions.keyChallenge(1).call()[6])==432 and c.functions.setupRejected().call()
    events=[]
    for result in process_setup_challenges(web3,b.address,c.address,receipt,store,w,events):old.record('event_driven_KG_resolution',result)
    assert events[0]['status']=='PROCESSED' and events[0]['outcome']==1
    assert process_setup_challenges(web3,b.address,c.address,receipt,store,w,events)==[]
    assert events[-1]['status']=='IGNORED_RESOLVED_OR_OBSOLETE'
    (old.OUT/'confirmed_event_and_replay.json').write_text(json.dumps(events,indent=2))
    assert c.functions.excluded(pubs[0].address).call() and c.functions.setupAttempt().call()==2


def test_wrong_exponent_context_and_signed_result_guards(live):
    data=form(live,ns=2,np=2,reserves=1);b,w,c,subs,pubs,cfg,actors=data;setup,store,hashes,blob=establish(data,activate=False)
    who=pubs[0];wrong=actors[who.address]._attempts[(c.address,1)].exponent+1
    rec=canonical_decode([FILE_ABI],blob)[0][2][0];intermediate=rec[2][setup.groups[0].index(who.address)-1]
    expected=reference_outcome(P,G,WIDTH,wrong,setup.public(who.address),setup.public(setup.controller),intermediate,rec[3]);assert expected==1
    aad=exponent_aad(chain.id,b.address,c.address,1,0,who.address,setup.controller,1)
    public=bytes(b.functions.enclaveEncryptionKey(accounts[0].address,1).call());encrypted=seal_exponent(public,wrong.to_bytes(384,'big'),aad);del wrong
    receipt=send(c.functions.keyGenerationChallenge(1,0,encrypted),who,label='combined_wrong_exponent_challenge')
    before=[tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]]
    with pytest.raises(ValueError):w.verify_key_dispute(c.address,1,1,blob)
    with pytest.raises(ValueError):w.verify_key_dispute(c.address,1,0,blob+b'changed')
    context=task_snapshot(web3,b.address,c.address);w.relay_task_context(context)
    altered=dict(context);altered['challenge']=list(context['challenge']);altered['challenge'][8]=bytes(432)
    with pytest.raises(ValueError,match='pending dispute changed'):w.relay_task_context(altered)
    altered=dict(context);altered['encryption_key']=bytes(32)
    with pytest.raises(ValueError,match='identity/domain'):w.relay_task_context(altered)
    assert before==[tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]]
    wire=w.verify_key_dispute(c.address,1,0,blob);assert canonical_decode(RESULT_TYPES,wire['body'])[-1]==1
    assert set(wire)=={'body','signature'} and not w.task_gdh_status(c.address,1)['present']
    with pytest.raises(ValueError,match='forbidden'):w.call('task_disclose_rejected',task=c.address,attempt=1,group=0)
    send(c.functions.keyResolver(2,wire['signature']),accounts[0],label='modified_signed_KG_outcome_rejected',success=False)
    send(c.functions.keyResolver(1,wire['signature']),who,label='non_SP_KG_resolution_rejected',success=False)
    for result in process_setup_challenges(web3,b.address,c.address,receipt,store,w):old.record('event_driven_wrong_exponent_resolution',result)
    send(c.functions.keyResolver(1,wire['signature']),accounts[0],label='replayed_KG_result_rejected',success=False)
    assert c.functions.keyChallenge(1).call()[7]==expected


@pytest.mark.parametrize('defect',['tampered','wrong_aad'])
def test_attributable_invalid_ciphertext_is_unsupported_challenge(live,defect):
    data=form(live,ns=2,np=2,reserves=2);b,w,c,subs,pubs,cfg,actors=data;setup,store,hashes,blob=establish(data,activate=False)
    who=pubs[0];before={a.address:tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]}
    aad=exponent_aad(chain.id,b.address,c.address,1,1 if defect=='wrong_aad' else 0,who.address,setup.controller,1)
    public=bytes(b.functions.enclaveEncryptionKey(accounts[0].address,1).call());secret=actors[who.address]._attempts[(c.address,1)].exponent
    encrypted=seal_exponent(public,secret.to_bytes(384,'big'),aad);del secret
    if defect=='tampered':encrypted=encrypted[:-1]+bytes([encrypted[-1]^1])
    receipt=send(c.functions.keyGenerationChallenge(1,0,encrypted),who,label='combined_attributable_invalid_ciphertext')
    with pytest.raises(ValueError):w.verify_key_dispute(c.address,1,0,blob+b'non-authoritative')
    assert before=={a.address:tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]}
    wire=w.verify_key_dispute(c.address,1,0,blob);assert canonical_decode(RESULT_TYPES,wire['body'])[-1]==1
    for result in process_setup_challenges(web3,b.address,c.address,receipt,store,w):old.record('attributable_ciphertext_outcome1_resolution',result)
    recipients=set((*setup.subscribers,*setup.publishers))-{who.address}
    expected=old.gdh(before[who.address][1],old.TERMS,len(recipients))
    for a in [*subs,*pubs]:assert c.functions.funds(a.address).call()[4]==(expected['per_recipient'] if a.address in recipients else 0)
    assert c.functions.funds(accounts[0].address).call()[4]==old.TERMS.fkv
    assert c.functions.funds(who.address).call()[1]==0 and b.functions.reputationOf(who.address).call()==3000
    assert c.functions.excluded(who.address).call() and c.functions.publisherRoster().call()==[pubs[1].address,pubs[2].address]
    for member in (*c.functions.subscriberRoster().call(),*c.functions.publisherRoster().call()):
        admit_member(actors[member],web3,b.address,c.address,'subscriber' if member in c.functions.subscriberRoster().call() else 'publisher')
    fresh,_,_,_=establish(data);assert fresh.attempt==2 and c.functions.keyActive().call()


def test_unavailable_enclave_does_not_fabricate_guilt(live):
    from enclave.process import EmulatorUnavailable
    data=form(live,ns=2,np=2,reserves=1);b,w,c,subs,pubs,cfg,actors=data;setup,store,hashes,blob=establish(data,activate=False)
    receipt=send(participant_key_challenge(actors[pubs[0].address],web3,b.address,c.address,1,0),pubs[0],label='combined_challenge_before_worker_unavailability')
    before=[tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]];w.close()
    with pytest.raises(EmulatorUnavailable):process_setup_challenges(web3,b.address,c.address,receipt,store,w)
    assert c.functions.keyChallenge(1).call()[7]==0 and c.functions.setupDisputePending().call()
    assert before==[tuple(c.functions.funds(a.address).call()) for a in [*subs,*pubs,accounts[0]]]
    advance(cfg[5]);send(c.functions.terminateSetup(),accounts[0],label='infrastructure_existing_setup_timeout')
    send(c.functions.keyResolver(1,bytes(65)),accounts[0],label='resolution_after_termination_deadline_rejected',success=False)
    (old.OUT/'infrastructure_failure.json').write_text(json.dumps({'status':'OFF_CHAIN_EXECUTION_FAILURE','signed_outcome':None,'financial_changes':0}))
