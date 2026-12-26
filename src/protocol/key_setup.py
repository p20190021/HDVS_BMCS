"""Read finalized task authority from a trusted configured chain connection."""
from protocol.deployment import transaction_gas
from pathlib import Path
import json
from eth_utils import to_checksum_address
from crypto.task_gdh import Setup


def read_setup(web3, broker, task):
    root = Path(__file__).resolve().parents[2]
    b = web3.eth.contract(address=to_checksum_address(broker), abi=json.loads((root/'build/contracts/BRSC.json').read_text())['abi'])
    c = web3.eth.contract(address=to_checksum_address(task), abi=json.loads((root/'build/contracts/TSSC.json').read_text())['abi'])
    if c.functions.broker().call() != b.address or b.functions.taskIndex(c.address).call() == 0:
        raise ValueError('untrusted task')
    from protocol.foundations import TASK_CONFIG_ABI,TASK_CONFIG_FIELDS
    from crypto.codec import canonical_decode
    values=canonical_decode([TASK_CONFIG_ABI],bytes(c.functions.config().call()))[0]
    cfg=dict(zip(TASK_CONFIG_FIELDS,values));cfg['serviceProvider']=to_checksum_address(cfg['serviceProvider']);cfg['subscribers']=tuple(c.functions.subscriberRoster().call())
    key, signer, version, mode = c.functions.enclaveIdentity().call()
    history = b.functions.serviceIdentityAt(cfg['serviceProvider'], version).call()
    if not b.functions.registeredSP(cfg['serviceProvider']).call() or history[1] != signer or bytes(history[0]) != bytes(key) or history[3] != mode:
        raise ValueError('task identity history')
    return c, cfg, signer


def recorded_setup(web3, broker, task):
    c, cfg, signer = read_setup(web3, broker, task)
    publishers=tuple(c.functions.publisherRoster().call())
    members=(*cfg['subscribers'],*publishers,signer)
    attempt=c.functions.setupAttempt().call()
    values=tuple(bytes(c.functions.attemptDHPublic(attempt,who).call()) for who in members)
    return Setup(c.address,attempt,cfg['serviceProvider'],cfg['subscribers'],publishers,signer,values)


def _discard_superseded_keys(participant, contract):
    # Only authoritative on-chain increments imply rejection of prior attempts.
    current = contract.functions.setupAttempt().call()
    for task, attempt in tuple(participant._attempts):
        if task == contract.address and attempt < current:
            participant.reject(task, attempt)


def admit_member(participant, web3, broker, task, role):
    """Atomic funded admission or zero-deposit fresh-key registration by its owner."""
    c, cfg, _ = read_setup(web3, broker, task)
    if role == 'subscriber':
        method = c.functions.subscribeWithDH
    elif role == 'publisher':
        if participant.address in cfg['subscribers'] or participant.address == cfg['serviceProvider']: raise ValueError('publisher role separation')
        method = c.functions.reservePublisherWithDH
    else: raise ValueError('SP/enclave are not participant admission roles')
    _discard_superseded_keys(participant, c)
    attempt = c.functions.setupAttempt().call()
    paid=c.functions.funds(participant.address).call()[6]!=0
    amount=0 if paid else c.functions.requiredAdvance(role=='subscriber').call()
    tx=method(attempt,participant.public(c.address,attempt)).transact({'from':participant.address,'value':amount,'gas':transaction_gas(web3)})
    receipt=web3.eth.wait_for_transaction_receipt(tx)
    if receipt.status!=1:raise ValueError('funded admission/fresh DH registration failed')
    return receipt


def publish_controller_information(participant, web3, broker, task, store):
    from crypto.task_gdh import FILE_ABI
    from crypto.codec import canonical_decode
    from protocol.evidence import cid_for
    setup = recorded_setup(web3, broker, task)
    blob = participant.build_information(setup)
    reference = store.put(blob)
    if reference != cid_for(blob): raise ValueError('publication content reference mismatch')
    records = canonical_decode([FILE_ABI], blob)[0][2]
    return reference, tuple(r[3] for r in records)


def verify_member_from_chain(participant, web3, broker, task, store):
    from protocol.storage import retrieve
    c, _, _ = read_setup(web3, broker, task)
    reference, hashes = c.functions.setupCommitment().call()
    if not c.functions.gdhGroupsRecorded().call() or not reference:
        raise ValueError('uncommitted setup')
    setup = recorded_setup(web3, broker, task)
    _discard_superseded_keys(participant, c)
    if c.functions.setupRejected().call() or c.functions.terminationReason().call():
        participant.reject(c.address, setup.attempt)
        raise ValueError('unusable setup')
    return participant.accept_information(setup, retrieve(store, bytes(reference)), tuple(bytes(h) for h in hashes))


def rejected_challenge(web3, broker, task, attempt, group):
    """Read recorded invalidation, never accept an SP-supplied boolean authorization."""
    c, cfg, signer = read_setup(web3, broker, task)
    output = next(a for a in c.abi if a.get('name') == 'keyChallenge')['outputs'][0]['components']
    d = dict(zip((f['name'] for f in output), c.functions.keyChallenge(attempt).call()))
    if (c.functions.setupAttempt().call() != attempt or not c.functions.setupRejected().call()
            or not c.functions.setupDisputePending().call() or c.functions.terminationReason().call()
            or d['group'] != group or not int(d['caller'], 16) or d['outcome']):
        raise ValueError('no matching unresolved invalidation')
    return c, cfg, signer, d


def participant_key_challenge(participant,web3,broker,task,attempt,group):
    """Owner-local HPKE before the single atomic challenge; no plaintext export."""
    from crypto.key_dispute import exponent_aad
    c,cfg,_=read_setup(web3,broker,task);setup=recorded_setup(web3,broker,task)
    if attempt!=setup.attempt or c.functions.keyActive().call() or c.functions.setupRejected().call() or not c.functions.gdhGroupsRecorded().call():raise ValueError('open pre-sensing setup required')
    root=Path(__file__).resolve().parents[2]
    b=web3.eth.contract(address=to_checksum_address(broker),abi=json.loads((root/'build/contracts/BRSC.json').read_text())['abi'])
    version=c.functions.enclaveIdentity().call()[2]
    public=bytes(b.functions.enclaveEncryptionKey(cfg['serviceProvider'],version).call())
    if public==bytes(32):raise ValueError('pinned enclave encryption key unavailable')
    aad=exponent_aad(web3.eth.chain_id,b.address,c.address,attempt,group,participant.address,setup.controller,version)
    ciphertext=participant.encrypted_challenge(setup,group,public,aad)
    return c.functions.keyGenerationChallenge(attempt,group,ciphertext)


def resolve_from_registered_information(web3,broker,task,attempt,group,store,worker):
    """Honest SP relays authoritative evidence and signed outcome; it performs no Algorithm2 math."""
    from protocol.storage import retrieve
    from crypto.codec import canonical_decode,verify_digest
    from crypto.key_dispute import RESULT_TYPES,dispute_context
    from eth_utils import keccak
    c,cfg,signer,d=rejected_challenge(web3,broker,task,attempt,group)
    wire=worker.verify_key_dispute(c.address,attempt,group,retrieve(store,bytes(d['informationReference'])))
    label,chain,broker_,context,outcome=canonical_decode(RESULT_TYPES,wire['body'])
    snapshot=task_snapshot(web3,broker,task)
    expected=dispute_context(c.address,attempt,snapshot['identity'][2],snapshot['challenge'])
    if label!='KG-RESULT' or chain!=web3.eth.chain_id or to_checksum_address(broker_)!=to_checksum_address(broker) or context!=expected:raise ValueError('signed key-result context')
    verify_digest(keccak(wire['body']),wire['signature'],signer)
    return c.functions.keyResolver(outcome,wire['signature'])


def process_setup_challenges(web3,broker,task,receipt,store,worker,events=None):
    """Consume confirmed SetupChallenged logs; authoritative state skips resolved/stale events."""
    from web3.logs import DISCARD
    c,cfg,_=read_setup(web3,broker,task)
    if receipt['status']!=1 or bytes(web3.eth.get_block(receipt['blockNumber']).hash)!=bytes(receipt['blockHash']):raise ValueError('confirmed canonical challenge receipt required')
    resolved=[]
    for log in c.events.SetupChallenged().process_receipt(receipt,errors=DISCARD):
        if log['address']!=c.address:continue
        args=log['args'];attempt=args['attempt'];group=args['group']
        entry={'event':'SetupChallenged','task':c.address,'attempt':attempt,'group':group,'caller':args['caller'],'challenger':args['challenger'],'transaction':receipt['transactionHash'].hex(),'block':receipt['blockNumber'],'log_index':log['logIndex']}
        if attempt!=c.functions.setupAttempt().call() or not c.functions.setupDisputePending().call():
            entry['status']='IGNORED_RESOLVED_OR_OBSOLETE'
        else:
            _,_,_,record=rejected_challenge(web3,broker,c.address,attempt,group)
            if record['caller']!=args['caller'] or record['challenger']!=args['challenger']:raise ValueError('event and pending dispute differ')
            call=resolve_from_registered_information(web3,broker,c.address,attempt,group,store,worker)
            tx=call.transact({'from':cfg['serviceProvider'],'gas':transaction_gas(web3)})
            result=web3.eth.wait_for_transaction_receipt(tx)
            if result.status!=1:raise ValueError('signed key resolution unsuccessful')
            resolved.append(result);entry['status']='PROCESSED';entry['resolution_transaction']=result.transactionHash.hex();entry['outcome']=c.functions.keyChallenge(attempt).call()[7];entry['guilty']=c.functions.keyChallenge(attempt).call()[8];entry['gc']=record['gc']
        if events is not None:events.append(entry)
    return resolved


def activation_after_public_checks(web3,broker,task,store):
    """SP validates registered public elements and committed public information before activation."""
    from crypto.task_gdh import decode_information
    from protocol.storage import retrieve
    setup=recorded_setup(web3,broker,task)
    c,_,_=read_setup(web3,broker,task);reference,hashes=c.functions.setupCommitment().call()
    decode_information(setup,retrieve(store,bytes(reference)),tuple(bytes(h) for h in hashes))
    return c.functions.activateSetup()


def task_snapshot(web3,broker,task,evidence_epoch=None):
    """Honest-SP public authority relay. Worker does not need blockchain connectivity."""
    c,cfg,signer=read_setup(web3,broker,task)
    selected=c.functions.selected().call()
    roster=(*cfg['subscribers'],*c.functions.publisherRoster().call(),signer) if selected else ()
    values=tuple(bytes(c.functions.attemptDHPublic(c.functions.setupAttempt().call(),who).call()) for who in roster)
    attempt=c.functions.setupAttempt().call()
    reference,hashes=c.functions.setupCommitment().call()
    d=tuple(c.functions.keyChallenge(attempt).call())
    challenge=(*d[:4],bytes(c.functions.attemptDHPublic(attempt,d[1]).call()),bytes(c.functions.attemptDHPublic(attempt,d[2]).call()),*d[4:])
    identity=tuple(c.functions.enclaveIdentity().call())
    b=web3.eth.contract(address=to_checksum_address(broker),abi=json.loads((Path(__file__).resolve().parents[2]/'build/contracts/BRSC.json').read_text())['abi'])
    encryption=bytes(b.functions.enclaveEncryptionKey(cfg['serviceProvider'],identity[2]).call())
    snapshot={'task':c.address,'broker':broker,'chain_id':web3.eth.chain_id,'config':cfg,
              'identity':identity,'encryption_key':encryption,'attempt':attempt,
              'roster':tuple(roster),'public_values':tuple(bytes(v) for v in values),
              'enclave_dh':bytes(c.functions.attemptDHPublic(attempt,signer).call()),
              'reference':bytes(reference),'hashes':tuple(bytes(h) for h in hashes),
              'rejected':c.functions.setupRejected().call(),'pending':c.functions.setupDisputePending().call(),
              'terminated':c.functions.terminationReason().call(),'active':c.functions.keyActive().call(),
              'challenge':challenge,
              'timestamp':web3.eth.get_block('latest').timestamp}
    if evidence_epoch is not None:
        snapshot['evidence_epoch']=evidence_epoch
        snapshot['evidence_state']=c.functions.evidenceState(evidence_epoch).call()
        snapshot['aggregate_cid']=bytes(c.functions.aggregateCID(evidence_epoch).call())
        snapshot['records']=tuple((who,*(bytes(v) for v in c.functions.evidenceRecord(evidence_epoch,who).call()))
                                  for who in roster[len(cfg['subscribers']):-1])
    return snapshot


def settle_task(web3,broker,task,caller,recipients):
    """Settle once, then obtain actual credited payouts; no gas included in principal."""
    c,_,_=read_setup(web3,broker,task);receipts=[]
    for function,sender in [(c.functions.payment(),caller)]:
        receipt=web3.eth.wait_for_transaction_receipt(function.transact({'from':sender,'gas':transaction_gas(web3)}))
        if receipt.status!=1:raise ValueError('task settlement failed')
        receipts.append(receipt)
    for who in recipients:
        if c.functions.funds(who).call()[4]:
            receipt=web3.eth.wait_for_transaction_receipt(c.functions.withdraw().transact({'from':who,'gas':transaction_gas(web3)}))
            if receipt.status!=1:raise ValueError('credited payout failed')
            receipts.append(receipt)
    return receipts
