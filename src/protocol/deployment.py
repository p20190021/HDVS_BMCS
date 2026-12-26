"""Explicit local research deployment; no proving or protocol execution."""
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]


EXECUTION_PROFILE=json.loads((ROOT/'config/execution_profile.json').read_text())

def transaction_gas(web3):
    return min(EXECUTION_PROFILE['transaction_gas_cap'],web3.eth.get_block('latest').gasLimit)

def enforce_transaction_cap(web3):
    """Explicit experimental cap; the Shanghai client does not implement EIP-7825."""
    import rlp
    name='hdvs-reference-transaction-cap'
    if name in web3.middleware_onion:return
    def middleware(make_request,w3):
        def dispatch(method,params):
            gas=None
            if method=='eth_sendTransaction':
                gas=params[0].get('gas')
                if gas is None:raise ValueError('explicit transaction gas allowance required')
                if isinstance(gas,str):gas=int(gas,16)
            elif method=='eth_sendRawTransaction':
                raw=bytes.fromhex(params[0].removeprefix('0x'))
                if raw[0] in (1,2):fields=rlp.decode(raw[1:]);index=3 if raw[0]==1 else 4
                else:fields=rlp.decode(raw);index=2
                gas=int.from_bytes(fields[index],'big')
            if gas is not None and gas>EXECUTION_PROFILE['transaction_gas_cap']:
                raise ValueError('experimental EIP-7825 transaction gas cap exceeded')
            return make_request(method,params)
        return dispatch
    web3.middleware_onion.add(middleware,name=name)


def artifact(name, original=False):
    base = ROOT/'zkp_attestation/artifacts/za1/solidity-v6' if original else ROOT/'build/contracts'
    return json.loads((base/(name+'.json')).read_text())


def creation_bytes(name='TSSC'):
    return bytes.fromhex(artifact(name)['bytecode'].removeprefix('0x'))


def deploy_contract(web3, owner, name, args=(), original=False):
    if urlparse(web3.provider.endpoint_uri).hostname not in {'localhost', '127.0.0.1', '::1'}:
        raise ValueError('only explicitly local development deployment authorized')
    a = artifact(name, original)
    bc = a['bytecode']['object'] if original else a['bytecode']
    runtime = a['deployedBytecode']['object'] if original else a['deployedBytecode']
    if len(runtime.removeprefix('0x'))//2 > 24576:
        raise ValueError('runtime exceeds EIP-170')
    factory = web3.eth.contract(abi=a['abi'], bytecode=bc)
    init = factory.constructor(*args).build_transaction({'from': owner, 'gas': transaction_gas(web3), 'gasPrice': web3.eth.gas_price})
    data = bytes.fromhex(init['data'].removeprefix('0x'))
    if len(data) > 49152:
        raise ValueError('initcode exceeds EIP-3860')
    receipt = web3.eth.wait_for_transaction_receipt(web3.eth.send_transaction(init))
    if receipt.status != 1:
        raise ValueError('local deployment failed: '+name)
    code = bytes(web3.eth.get_code(receipt.contractAddress))
    if len(code) != len(runtime.removeprefix('0x'))//2:
        raise ValueError('unexpected deployed code size')
    return web3.eth.contract(address=receipt.contractAddress, abi=a['abi']), {
        'contract': name, 'address': receipt.contractAddress, 'transaction': receipt.transactionHash.hex(),
        'gas_used': receipt.gasUsed, 'creation_bytes': len(bc.removeprefix('0x'))//2,
        'constructor_abi_bytes': len(data)-len(bc.removeprefix('0x'))//2,
        'initcode_bytes': len(data), 'deployment_calldata_bytes': len(data), 'runtime_bytes': len(code),
        'remaining_runtime_bytes': 24576-len(code), 'original_verifier': original}


def deploy_four_contracts(web3, owner):
    """Four actual production types, explicitly simulated application registration.

    Original verifiers are deployed/configured unchanged. No fresh genuine
    attestation of the simulated application is asserted or attempted.
    """
    enforce_transaction_cap(web3)
    sp1, r1 = deploy_contract(web3, owner, 'SP1Verifier', original=True)
    nitro, r2 = deploy_contract(web3, owner, 'NitroEnclaveVerifier', (owner, 120, []), original=True)
    ids = json.loads((ROOT/'zkp_attestation/logs/za1/v6_program_ids.json').read_text())
    def call(function):
        tx = function.transact({'from': owner, 'gas': transaction_gas(web3)})
        if web3.eth.wait_for_transaction_receipt(tx).status != 1:
            raise ValueError('verifier/deployment configuration failed')
    call(nitro.functions.setRootCert(hashlib.sha256((ROOT/'zkp_attestation/artifacts/za1/aws_root_official.der').read_bytes()).digest()))
    call(nitro.functions.setZkConfiguration(2, (ids['verifier_id'], ids['aggregator_id'], sp1.address), ids['verifier_proof_id']))
    broker, r3 = deploy_contract(web3, owner, 'BRSC', (web3.keccak(creation_bytes()),))
    call(broker.functions.configureServicePolicy('0x'+'00'*20, bytes(32), 0, [], True))
    return broker, [r1, r2, r3]


def create_task(web3,broker,participant,config):
    """Create/register an unfunded task. The creator subscribes through admit_member next."""
    import rlp
    from eth_utils import keccak,to_checksum_address
    from protocol.foundations import encode_task_config
    from protocol.key_setup import read_setup
    nonce=web3.eth.get_transaction_count(broker.address)
    expected=to_checksum_address(keccak(rlp.encode([bytes.fromhex(broker.address[2:]),nonce]))[-20:])
    call=broker.functions.createTask(creation_bytes(),encode_task_config(config),expected)
    receipt=web3.eth.wait_for_transaction_receipt(call.transact({'from':participant.address,'gas':transaction_gas(web3)}))
    if receipt.status!=1:raise ValueError('task creation/configuration failed')
    return read_setup(web3,broker.address,expected)[0],receipt



from contextlib import contextmanager
@contextmanager
def actor_wallets(web3,signers):
    """Owner-local signing for generated development actors; keys never enter records."""
    wallets={s.address:s._account for s in signers}
    def middleware(make_request,w3):
        def dispatch(method,params):
            if method=='eth_sendTransaction' and params[0].get('from') in wallets:
                tx=dict(params[0]);who=tx.pop('from');tx.setdefault('nonce',w3.eth.get_transaction_count(who));tx.setdefault('chainId',w3.eth.chain_id);tx.setdefault('gasPrice',w3.eth.gas_price)
                for key in ('nonce','chainId','gasPrice','gas','value'):
                    if isinstance(tx.get(key),str):tx[key]=int(tx[key],16)
                raw=wallets[who].sign_transaction(tx).raw_transaction
                return make_request('eth_sendRawTransaction',['0x'+bytes(raw).hex()])
            return make_request(method,params)
        return dispatch
    name='hdvs-development-actor-wallets';web3.middleware_onion.add(middleware,name=name)
    try:yield
    finally:web3.middleware_onion.remove(name)
