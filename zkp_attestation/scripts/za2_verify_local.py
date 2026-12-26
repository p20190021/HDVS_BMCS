"""ZA2 ONLY: deploy ORIGINAL compiled verifiers and test original/key-mutated proof inputs.

Not run in ZA1. No custom verifier, mock, network prover or public-chain RPC.
"""
import argparse,hashlib,json
from pathlib import Path
from web3 import Web3
from web3.exceptions import ContractLogicError

def main():
    p=argparse.ArgumentParser();p.add_argument('--authorized-za2',action='store_true');a=p.parse_args()
    if not a.authorized_za2:p.error('Separate ZA2 authorization is required')
    r=Path(__file__).resolve().parents[1];out=r/'artifacts/za2/deployment-and-verification'
    out.mkdir(parents=True,exist_ok=False)
    w=Web3(Web3.HTTPProvider('http://127.0.0.1:18547',request_kwargs={'timeout':60}))
    assert w.is_connected() and w.eth.chain_id==31338
    assert 1723799509<=w.eth.get_block('latest').timestamp<=1723810309,'Isolated historical chain required'
    owner=w.eth.accounts[0];payloads=r/'artifacts/za2/payloads';m=json.loads((payloads/'manifest.json').read_text())
    derived=json.loads((r/'logs/za1/v5_program_ids.json').read_text())
    assert derived['verifier_id']==m['program_id']['verifier_id'],'Unconfirmed guest/VK correspondence'
    proof=bytes.fromhex((payloads/'proof.hex').read_text().strip()[2:]);assert hashlib.sha256(proof).hexdigest()==m['proof_sha256']
    def artifact(name):return json.loads((r/f'artifacts/za1/solidity-v5/{name}.json').read_text())
    results={'chain_id':w.eth.chain_id,'owner':owner,'historical_only':True,'transactions':[],'mutations':[],'proof_verified_before_mutations':False}
    def persist(): (out/'results.json').write_text(json.dumps(results,indent=2,default=str))
    def tx(label,f):
        h=f.transact({'from':owner,'gas':10_000_000});receipt=w.eth.wait_for_transaction_receipt(h)
        row={'label':label,'hash':h.hex(),'gasUsed':receipt.gasUsed,'status':receipt.status,'receipt':dict(receipt)}
        results['transactions'].append(row);persist();assert receipt.status==1,(label,row)
        return receipt
    def deploy(name,args):
        d=artifact(name);receipt=tx('deploy_'+name,w.eth.contract(abi=d['abi'],bytecode=d['bytecode']['object']).constructor(*args))
        c=w.eth.contract(address=receipt.contractAddress,abi=d['abi']);expected=bytes.fromhex(d['deployedBytecode']['object'].removeprefix('0x'))
        assert bytes(w.eth.get_code(c.address))==expected,'Deployed code differs from original compiled artifact'
        return c
    sp1=deploy('SP1Verifier',[]);nitro=deploy('NitroEnclaveVerifier',[owner,10800,[]])
    assert sp1.functions.VERSION().call()=='v5.0.0'
    assert bytes(sp1.functions.VERIFIER_HASH().call())[:4]==proof[:4]
    root=(r/'artifacts/za1/aws_root_official.der').read_bytes();root_hash=hashlib.sha256(root).digest()
    assert root_hash.hex()=='641a0321a3e244efe456463195d606317ed7cdcc3c1756e09893f3c68f79bb5b'
    tx('configure_trust_root',nitro.functions.setRootCert(root_hash))
    ids=m['program_id'];vk=bytes.fromhex(ids['verifier_id'][2:]);agg=bytes.fromhex(ids['aggregator_id'][2:]);proof_id=bytes.fromhex(ids['verifier_proof_id'][2:])
    tx('configure_original_sp1_and_guest',nitro.functions.setZkConfiguration(1,(vk,agg,sp1.address),proof_id))
    original=bytes.fromhex((payloads/'A_original.hex').read_text().strip()[2:])
    # Genuine Test A is the gate. No mutation interpretation is allowed before it succeeds.
    sp1.functions.verifyProof(vk,original,proof).call({'from':owner,'gas':10_000_000})
    journal=nitro.functions.verifyWithProgramId(original,1,vk,proof).call({'from':owner,'gas':10_000_000})
    assert journal[0]==0,'Proof accepted but attestation policy returned non-Success'
    results['proof_verified_before_mutations']=True
    results.update(sp1=sp1.address,nitro=nitro.address,original_returned_journal=journal)
    tx('A_original_sp1_only',sp1.functions.verifyProof(vk,original,proof))
    tx('A_original_nitro_cold_cache',nitro.functions.verifyWithProgramId(original,1,vk,proof))
    tx('A_original_nitro_warm_cache',nitro.functions.verifyWithProgramId(original,1,vk,proof))
    for name in ('B_replacement_key','C_one_bit_key'):
        b=bytes.fromhex((payloads/(name+'.hex')).read_text().strip()[2:])
        assert hashlib.sha256(b).hexdigest()==m['cases'][name]['journal_sha256']
        for target,f in [('SP1',sp1.functions.verifyProof(vk,b,proof)),('Nitro',nitro.functions.verifyWithProgramId(b,1,vk,proof))]:
            try:f.call({'from':owner,'gas':10_000_000})
            except ContractLogicError as e:
                results['mutations'].append({'case':name,'target':target,'rejected':True,'exception':str(e),'data':getattr(e,'data',None)})
            else:raise AssertionError((name,target,'Modified journal accepted'))
            persist()
    results['status']='PASS';persist();print(out)
if __name__=='__main__':main()
