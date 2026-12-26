"""Common evidence fixture only; HDVS setup is not attributed to TPV lifecycle."""
import uuid
from eth_utils import keccak
from protocol.deployment import deploy_four_contracts,create_task,actor_wallets
from protocol.foundations import sensing_requirements
from protocol.key_setup import admit_member,recorded_setup,publish_controller_information,verify_member_from_chain,activation_after_public_checks
from crypto.codec import Signer
from crypto.task_gdh import TaskParticipant
from enclave.service import ServiceDomain
from experiments.baselines.tpv.process import PrimaryProcess

def advance(w3,t):
    delta=max(0,int(t)-w3.eth.get_block('latest').timestamp)
    if delta:w3.provider.make_request('evm_increaseTime',[delta]);w3.provider.make_request('evm_mine',[])

def registered_worker(chain):
    b,records=deploy_four_contracts(chain.w3,chain.owner)
    chain.deployments.extend(records);chain.flush();chain.send(b.functions.registerSP())
    w=PrimaryProcess(chain.owner,ServiceDomain(chain.w3.eth.chain_id,b.address),chain.w3.provider.endpoint_uri,b.address)
    chain.send(b.functions.requestRegistrationNonce());reply=w.service_identity_registration(chain.owner,bytes(b.functions.registrationNonce(chain.owner).call()))
    chain.send(b.functions.registerSimulatedIdentity(reply['public_key'],reply['signature']))
    return b,w

def form_common(chain,broker,worker,storage,signers,m=5,n=10,ne=2,sigma=1,smt=5000,mtv=6666,ns=1,selected=None):
    subs=signers[:ns];pubs=signers[ns:];np=selected or len(pubs);actors={s.address:TaskParticipant(s.address) for s in signers}
    encryption=worker.encryption_key_registration(chain.owner,1);chain.send(broker.functions.registerEnclaveEncryptionKey(encryption['public_key'],encryption['signature']))
    for s in signers:chain.send(broker.functions.register(2 if s in subs else 1),s.address)
    now=chain.w3.eth.get_block('latest').timestamp;end=now+100000;start=end+100
    epochs=tuple((e+1,start+e*5000,start+e*5000+1000,start+e*5000+2000,1000,m,n,0,sigma,smt,mtv) for e in range(ne))
    money=(10000,50000,2520,2520,2520,2520,max(10,np+ns-1),2,1,200,1000,2000,30000)
    cfg=(keccak(text=uuid.uuid4().hex),chain.owner,np,0,now+10000,end,3600,money,sensing_requirements(['synthetic'],[(1,max(2,n//2+1))],2,ne),epochs)
    c,receipt=create_task(chain.w3,broker,actors[subs[0].address],cfg)
    # create_task uses the unchanged deployment helper; retain its actual receipt too.
    tx=chain.w3.eth.get_transaction(receipt.transactionHash)
    chain.transactions.append({'operation':'common_fixture_create_task','transaction':receipt.transactionHash.hex(),'status':receipt.status,'gas_used':receipt.gasUsed,'calldata_bytes':len(tx['input']),'gas_allowance':tx['gas']});chain.flush()
    for s in signers:
        role='subscriber' if s in subs else 'publisher';fn=c.functions.subscribeWithDH(1,actors[s.address].public(c.address,1)) if role=='subscriber' else c.functions.reservePublisherWithDH(1,actors[s.address].public(c.address,1))
        chain.send(fn,s.address,c.functions.requiredAdvance(role=='subscriber').call())
    advance(chain.w3,cfg[4]);chain.send(c.functions.selectPublishers())
    reply=worker.task_dh_public(c.address);chain.send(c.functions.registerEnclaveDH(reply['public'],reply['signature']))
    setup=recorded_setup(chain.w3,broker.address,c.address);ref,hashes=publish_controller_information(actors[setup.controller],chain.w3,broker.address,c.address,storage)
    chain.send(c.functions.commitGroupInformation(ref,hashes),setup.controller)
    assert worker.task_gdh_accept(c.address,1,storage.get(ref))['ok']
    for who in (*setup.subscribers,*setup.publishers):assert verify_member_from_chain(actors[who],chain.w3,broker.address,c.address,storage)['ok']
    advance(chain.w3,c.functions.setupChallengeEnd().call());chain.send(activation_after_public_checks(chain.w3,broker.address,c.address,storage))
    return c,cfg,setup,actors
