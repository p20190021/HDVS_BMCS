"""Verify the locally generated v6 proof and only the authorized key mutations."""
from pathlib import Path
import sys,json,hashlib,csv,argparse
from web3 import Web3
from eth_abi import decode,encode
from eth_keys import keys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'za2'))
from run_experiments import norm,save,SCHEMA,FIELDS
R=Path(__file__).resolve().parents[2]; O=R/'results/za3'; A=R/'artifacts/za3'
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--authorized-za3',action='store_true');ap.add_argument('--proof-dir',default='prove_memory_bounded');args=ap.parse_args();assert args.authorized_za3
 assert not (O/'deployment_results.json').exists() and not (O/'transaction_results.json').exists(),'Refuse to overwrite an actual or partial chain experiment'
 proof_dir=(A/args.proof_dir).resolve();assert proof_dir.is_relative_to(A.resolve())
 p=(proof_dir/'proof.evm.bin').read_bytes();j=(proof_dir/'journal.abi').read_bytes();m=json.loads((proof_dir/'metadata.json').read_text())
 assert m['sdk_verified'] and p[:4].hex()=='4388a21c' and sha(p)==m['proof_sha256']
 v=decode([SCHEMA],j)[0];assert encode([SCHEMA],[v])==j and v[0]==0
 assert j==(R/'artifacts/za1/native/attestation_1.native.prefix1.journal.abi').read_bytes()
 ids=json.loads((R/'logs/za1/v6_program_ids.json').read_text());vk=bytes.fromhex(ids['verifier_id'][2:]);assert m['program_vk']==ids['verifier_id']
 w=Web3(Web3.HTTPProvider('http://127.0.0.1:18547'));assert w.is_connected() and w.eth.chain_id==31338
 assert w.eth.get_block(0).timestamp==1723799509
 assert w.eth.block_number==0,'Require the newly started isolated chain; do not deploy into an existing research chain'
 owner=w.eth.accounts[0]; rows=[]; negatives=[]
 save(O/'chain_configuration.json',{'client':w.client_version,'chain':w.eth.chain_id,'genesis':w.eth.get_block(0),'accounts':w.eth.accounts,'hardfork':'prague'})
 def artifact(n):return json.loads((R/f'artifacts/za1/solidity-v6/{n}.json').read_text())
 def tx(label,f,status=1):
  h=f.transact({'from':owner,'gas':10000000});r=w.eth.wait_for_transaction_receipt(h);t=w.eth.get_transaction(h)
  tr=w.provider.make_request('debug_traceTransaction',[h.hex() if h.hex().startswith('0x') else '0x'+h.hex(),{'tracer':'callTracer'}]);save(O/f'traces/{label}.json',tr)
  save(O/f'receipts/{label}.json',dict(r));save(O/f'transactions/{label}.json',dict(t));save(O/f'blocks/{label}.json',dict(w.eth.get_block(r.blockNumber)))
  row={'label':label,'hash':Web3.to_hex(h),'status':r.status,'gas_used':r.gasUsed,'calldata_bytes':len(t.input)};rows.append(row);save(O/'transaction_results.json',rows);assert r.status==status,(label,row)
  return r
 def deploy(n,params):
  a=artifact(n);receipt=tx('deploy_'+n,w.eth.contract(abi=a['abi'],bytecode=a['bytecode']['object']).constructor(*params));return w.eth.contract(address=receipt.contractAddress,abi=a['abi'])
 sp=deploy('SP1Verifier',[]);ni=deploy('NitroEnclaveVerifier',[owner,10800,[]])
 deployments=[]
 for n,c in [('SP1Verifier',sp),('NitroEnclaveVerifier',ni)]:
  code=bytes(w.eth.get_code(c.address));assert code==bytes.fromhex(artifact(n)['deployedBytecode']['object'].removeprefix('0x'))
  deployments.append({'name':n,'address':c.address,'constructor':[] if n=='SP1Verifier' else [owner,10800,[]],'runtime_bytes':len(code),'runtime_sha256':sha(code),'runtime_keccak256':Web3.to_hex(Web3.keccak(code)),'matches_original_artifact':True})
 assert bytes(sp.functions.VERIFIER_HASH().call())[:4]==p[:4] and sp.functions.VERSION().call()=='v6.1.0'
 save(O/'deployment_results.json',{'contracts':deployments,'version':sp.functions.VERSION().call(),'source_revision':'65c4a4233029ea3bbe16110a80731fcfd47cf300'})
 def call(label,f,ok=True):
  q={'from':owner,'to':f.address,'data':f._encode_transaction_data(),'gas':hex(10000000)}
  ans=w.provider.make_request('eth_call',[q,'latest']);tr=w.provider.make_request('debug_traceCall',[q,'latest',{'tracer':'callTracer'}]);save(O/f'calls/{label}.json',{'request':q,'response':ans,'trace':tr})
  assert ('error' not in ans)==ok,(label,ans)
  return ans,tr
 call('original_sp1',sp.functions.verifyProof(vk,j,p));tx('original_sp1',sp.functions.verifyProof(vk,j,p))
 save(O/'verification_results.json',{'sdk_verified':True,'sp1_verified':True,'nitro_result':None,'key_matches_native':None,'final_positive_control':False,'historical_only':True})
 root=hashlib.sha256((R/'artifacts/za1/aws_root_official.der').read_bytes()).digest()
 tx('configure_root',ni.functions.setRootCert(root));tx('configure_Succinct2',ni.functions.setZkConfiguration(2,(vk,bytes.fromhex(ids['aggregator_id'][2:]),sp.address),bytes.fromhex(ids['verifier_proof_id'][2:])))
 assert bytes(ni.functions.rootCert().call())==root and ni.functions.getZkConfig(2).call()[2]==sp.address
 save(O/'verifier_configuration.json',{'coprocessor_enum':2,'root_cert_digest':root,'program_ids':ids,'configuration':ni.functions.getZkConfig(2).call(),'max_time_diff':ni.functions.maxTimeDiff().call(),'proof_directory':str(proof_dir.relative_to(R))})
 call('original_nitro',ni.functions.verifyWithProgramId(j,2,vk,p));returned=ni.functions.verifyWithProgramId(j,2,vk,p).call();assert norm(returned)==norm(v)
 save(O/'verification_results.json',{'sdk_verified':True,'sp1_verified':True,'nitro_result':0,'returned_journal':returned,'key_matches_native':True,'final_positive_control':False,'historical_only':True})
 before=[ni.functions.trustedIntermediateCerts(c).call() for c in v[3][1:]];assert not any(before)
 snap=w.provider.make_request('evm_snapshot',[])['result']
 tx('nitro_cold',ni.functions.verifyWithProgramId(j,2,vk,p));after=[ni.functions.trustedIntermediateCerts(c).call() for c in v[3][1:]];assert all(after)
 tx('nitro_warm',ni.functions.verifyWithProgramId(j,2,vk,p))
 one=list(v);one[6]=bytes([v[6][0]^1])+v[6][1:]
 import secrets
 point=keys.PrivateKey(secrets.token_bytes(32)).public_key.to_bytes();replacement=b'PublicKey('+point[:32][::-1].hex().encode()+point[32:][::-1].hex().encode()+b')';assert len(replacement)==len(v[6])
 rep=list(v);rep[6]=replacement
 errors={Web3.to_hex(Web3.keccak(text=a['name']+'('+','.join(x['type'] for x in a['inputs'])+')')[:4]):a['name'] for a in artifact('SP1Verifier')['abi'] if a['type']=='error'}
 for name,values in [('one_bit_key',one),('replacement_key',rep)]:
  b=encode([SCHEMA],[tuple(values)]);decoded=decode([SCHEMA],b)[0];assert all(decoded[i]==v[i] for i in range(9) if i!=6)
  diffs=[{'offset':i,'xor':a^c} for i,(a,c) in enumerate(zip(j,b)) if a!=c];bits=sum(x['xor'].bit_count() for x in diffs)
  if name=='one_bit_key':assert bits==1
  dest=A/'mutations'/name;dest.mkdir(parents=True,exist_ok=False);(dest/'journal.abi').write_bytes(b)
  save(dest/'manifest.json',{'proof_sha256':sha(p),'vk':vk,'original_journal_sha256':sha(j),'modified_journal_sha256':sha(b),'canonical_abi':encode([SCHEMA],[decoded])==b,'field_equalities':{FIELDS[i]:decoded[i]==v[i] for i in range(9)},'bit_differences':bits,'byte_differences':diffs,'original_key':v[6],'modified_key':decoded[6]})
  for target,f in [('SP1',sp.functions.verifyProof(vk,b,p)),('Nitro',ni.functions.verifyWithProgramId(b,2,vk,p))]:
   label=name+'_'+target;ans,tr=call(label,f,False);selector=tr['result'].get('output','')[:10];assert errors.get(selector)=='ProofInvalid',(selector,ans)
   r=tx(label,f,0);negatives.append({'name':name,'target':target,'error':'ProofInvalid','selector':selector,'gas_used':r.gasUsed,'proof_unchanged':True,'vk_unchanged':True});save(O/'security_test_results.json',negatives)
 call('final_sp1',sp.functions.verifyProof(vk,j,p));tx('final_sp1',sp.functions.verifyProof(vk,j,p));call('final_nitro',ni.functions.verifyWithProgramId(j,2,vk,p));tx('final_nitro',ni.functions.verifyWithProgramId(j,2,vk,p));assert norm(ni.functions.verifyWithProgramId(j,2,vk,p).call())==norm(v)
 save(O/'verification_results.json',{'sdk_verified':True,'sp1_verified':True,'nitro_result':0,'returned_journal':returned,'key_matches_native':True,'final_positive_control':True,'cache_before':before,'cache_after':after,'snapshot_before_cold':snap,'historical_only':True})
 save(O/'security_test_results.json',negatives)
 with (O/'gas_measurements.csv').open('w',newline='') as f:
  writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
 print('ZA3 local-chain verification and four key-mutation transactions PASS')
if __name__=='__main__':main()
