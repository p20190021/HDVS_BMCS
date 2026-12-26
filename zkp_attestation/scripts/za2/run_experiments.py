"""Authorized ZA2: original local verifiers, genuine existing proof, controlled mutations.

Use --resume-initial to retain the first prepared-harness deployment/configuration failure.
Without it, reproduces a fresh correct deployment on the approved disposable Anvil chain.
"""
import argparse,csv,hashlib,json,time
from pathlib import Path
from collections.abc import Mapping
from web3 import Web3
from eth_abi import decode,encode

R=Path(__file__).resolve().parents[2];O=R/'results/za2';L=R/'logs/za2';A=R/'artifacts/za2'
SCHEMA='(uint8,uint8,uint64,bytes32[],bytes,bytes,bytes,(uint64,(bytes32,bytes16))[],string)'
FIELDS=['result','trusted_prefix','timestamp','certs','user_data','nonce','public_key','pcrs','module_id']
def norm(x):
 if isinstance(x,(bytes,bytearray)):return '0x'+bytes(x).hex()
 if isinstance(x,Mapping):return {str(k):norm(v) for k,v in x.items()}
 if isinstance(x,(list,tuple)):return [norm(v) for v in x]
 return x
def save(path,x):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(norm(x),indent=2),encoding='utf8')
def digest(b):return hashlib.sha256(b).hexdigest()
def number(x):return int(x,16) if isinstance(x,str) else int(x)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--authorized-za2',action='store_true');ap.add_argument('--resume-initial',action='store_true');args=ap.parse_args()
 assert args.authorized_za2
 assert not (O/'verification_results.json').exists(),'Refuse to overwrite completed results'
 w=Web3(Web3.HTTPProvider('http://127.0.0.1:18547',request_kwargs={'timeout':60}));assert w.is_connected() and w.eth.chain_id==31338
 owner=w.eth.accounts[0];g=w.eth.get_block(0);assert g.timestamp==1723799509 and g.gasLimit==30000000
 assert w.eth.get_block('latest').timestamp<=1723810309
 chain={'chain_id':w.eth.chain_id,'rpc':'http://127.0.0.1:18547','hardfork_startup_argument':'prague','client':w.client_version,'genesis':dict(g),'accounts':w.eth.accounts,'owner':owner,'fee_gas_price':w.eth.gas_price,'initial_latest':dict(w.eth.get_block('latest'))}
 save(O/'chain_configuration.json',chain)
 source=R/'upstream/zkp-tee-tutorial/modules/01-aws-nitro/sample_proof.json';src=source.read_bytes();assert digest(src)=='100e60d1400f6cac71e2aab70b589149653182a7d0abe9a3d0efcdf06d8fc8f2'
 data=json.loads(src);proof=bytes.fromhex(data['onchain_proof'][2:]);j=bytes.fromhex(data['raw_proof']['journal'][2:]);v=decode([SCHEMA],j)[0];assert encode([SCHEMA],[v])==j
 ids=json.loads((R/'logs/za1/v5_program_ids.json').read_text());assert ids==data['program_id'];vk=bytes.fromhex(ids['verifier_id'][2:]);agg=bytes.fromhex(ids['aggregator_id'][2:]);proofid=bytes.fromhex(ids['verifier_proof_id'][2:])
 assert len(proof)==260 and len(j)==1152 and len(v[6])==139
 assert j==(R/'artifacts/za1/native/attestation_1.native.prefix1.journal.abi').read_bytes()
 def artifact(name):return json.loads((R/f'artifacts/za1/solidity-v5/{name}.json').read_text())
 txs=[];security=[];calls=[]
 def trace_tx(label,h):
  ans=w.provider.make_request('debug_traceTransaction',[h,{'tracer':'callTracer'}]);save(O/f'traces/{label}.json',ans);return ans.get('result',{})
 def record_tx(label,h,expected=1):
  receipt=w.eth.wait_for_transaction_receipt(h);tx=w.eth.get_transaction(h);trace=trace_tx(label,Web3.to_hex(h));raw=w.provider.make_request('eth_getTransactionReceipt',[Web3.to_hex(h)])
  save(O/f'receipts/{label}.json',raw);save(O/f'transactions/{label}.json',dict(tx));save(O/f'blocks/{label}.json',dict(w.eth.get_block(receipt.blockNumber)))
  row={'label':label,'hash':Web3.to_hex(h),'status':receipt.status,'gas_used':receipt.gasUsed,'calldata_bytes':len(tx.input),'trace_root_gas_used':number(trace['gasUsed']) if 'gasUsed' in trace else None,'block':receipt.blockNumber,'timestamp':w.eth.get_block(receipt.blockNumber).timestamp,'to':tx.to,'contract_address':receipt.contractAddress,'trace_path':f'traces/{label}.json'}
  txs.append(row);save(O/'transaction_results.json',txs);assert receipt.status==expected,(label,row)
  return row,receipt,trace
 def tx(label,f,expected=1):return record_tx(label,f.transact({'from':owner,'gas':10_000_000}),expected)
 def deploy(name,params):
  d=artifact(name);row,receipt,_=tx('deploy_'+name,w.eth.contract(abi=d['abi'],bytecode=d['bytecode']['object']).constructor(*params));return receipt.contractAddress
 if args.resume_initial:
  old=json.loads((A/'deployment-and-verification/results.json').read_text());sp1addr=old['transactions'][0]['receipt']['contractAddress'];nitroaddr=old['transactions'][1]['receipt']['contractAddress']
  for x in old['transactions']:record_tx('initial_'+x['label'],bytes.fromhex(x['hash'].removeprefix('0x')))
 else:sp1addr=deploy('SP1Verifier',[]);nitroaddr=deploy('NitroEnclaveVerifier',[owner,10800,[]])
 sp1=w.eth.contract(address=sp1addr,abi=artifact('SP1Verifier')['abi']);nitro=w.eth.contract(address=nitroaddr,abi=artifact('NitroEnclaveVerifier')['abi'])
 deployments=[]
 for name,c,params in [('SP1Verifier',sp1,[]),('NitroEnclaveVerifier',nitro,[owner,10800,[]])]:
  code=bytes(w.eth.get_code(c.address));expected=bytes.fromhex(artifact(name)['deployedBytecode']['object'].removeprefix('0x'));assert code==expected
  deployments.append({'contract':name,'address':c.address,'constructor':params,'runtime_sha256':digest(code),'runtime_keccak256':Web3.to_hex(Web3.keccak(code)),'runtime_bytes':len(code),'matches_original_artifact':True,'source_revision':'26c90565cb009e6539643a0956f9502a12ade672','source_path':('contracts/lib/sp1-contracts/contracts/src/v5.0.0/SP1VerifierGroth16.sol' if name=='SP1Verifier' else 'contracts/src/NitroEnclaveVerifier.sol')})
 assert sp1.functions.VERSION().call()=='v5.0.0' and bytes(sp1.functions.VERIFIER_HASH().call())[:4]==proof[:4]
 save(O/'deployment_results.json',{'contracts':deployments,'version':sp1.functions.VERSION().call(),'verifier_hash':sp1.functions.VERIFIER_HASH().call(),'initial_attempt':'logs/za2/initial_run.txt' if args.resume_initial else None})
 def raw_call(label,f,expect_ok):
  payload={'from':owner,'to':f.address,'data':f._encode_transaction_data(),'gas':hex(10_000_000)}
  ans=w.provider.make_request('eth_call',[payload,'latest']);tr=w.provider.make_request('debug_traceCall',[payload,'latest',{'tracer':'callTracer'}]);save(O/f'calls/{label}.json',{'request':payload,'response':ans,'trace':tr})
  success='error' not in ans;assert success==expect_ok,(label,ans)
  row={'label':label,'success':success,'response':ans,'trace':tr.get('result',{}),'calldata_bytes':len(bytes.fromhex(payload['data'][2:]))};calls.append({k:x for k,x in row.items() if k!='trace'});return row
 # E03: genuine original SP1 positive control BEFORE interpreting any negative case.
 first=raw_call('ZA2-E03_original_sp1',sp1.functions.verifyProof(vk,j,proof),True)
 assert first['response']['result']=='0x','SP1 has successful no-return semantics'
 tx('ZA2-E03_original_sp1',sp1.functions.verifyProof(vk,j,proof))
 print('Original SP1 proof verification transaction succeeded',flush=True)
 root=hashlib.sha256((R/'artifacts/za1/aws_root_official.der').read_bytes()).digest();assert root.hex()=='641a0321a3e244efe456463195d606317ed7cdcc3c1756e09893f3c68f79bb5b'
 if not args.resume_initial:tx('configure_trust_root',nitro.functions.setRootCert(root))
 # Actual upstream enum: Unknown=0,RiscZero=1,Succinct=2,Pico=3.
 tx('configure_Succinct_enum2',nitro.functions.setZkConfiguration(2,(vk,agg,sp1.address),proofid))
 assert bytes(nitro.functions.rootCert().call())==root and nitro.functions.getZkConfig(2).call()[2]==sp1.address
 save(O/'verifier_configuration.json',{'coprocessor':'Succinct','enum':2,'config':nitro.functions.getZkConfig(2).call(),'root':root,'max_time_diff':nitro.functions.maxTimeDiff().call(),'program_ids':ids,'no_mock':True,'evidence':'exact runtime match and real pairing-verifier positive/negative calls'})
 def cache():return [nitro.functions.trustedIntermediateCerts(c).call() for c in v[3][1:]]
 before=cache();assert not any(before);raw_call('ZA2-E04_original_nitro',nitro.functions.verifyWithProgramId(j,2,vk,proof),True)
 returned=nitro.functions.verifyWithProgramId(j,2,vk,proof).call({'from':owner,'gas':10000000});assert returned[0]==0 and returned[6]==v[6]
 assert norm(returned)==norm(v)
 verification={'original_sp1_verified':True,'sp1_no_return_success':True,'nitro_returned_result':returned[0],'nitro_result_meaning':'Success','returned_journal':returned,'returned_key_matches_native':True,'application_approved':False,'historical_only':True,'cache_before':before,'trials':[]}
 # Snapshot repeats establish cold persistent cache and then repeated warm state.
 def rpc(method,params):
  ans=w.provider.make_request(method,params);assert 'result' in ans,(method,ans);return ans['result']
 for trial in range(1,4):
  snap=rpc('evm_snapshot',[]);assert not any(cache())
  cold=tx(('ZA2-E04' if trial==1 else 'ZA2-E05')+f'_cold_{trial}',nitro.functions.verifyWithProgramId(j,2,vk,proof))[0];assert all(cache())
  warm=tx(f'ZA2-E05_warm_{trial}',nitro.functions.verifyWithProgramId(j,2,vk,proof))[0]
  verification['trials'].append({'trial':trial,'snapshot':snap,'cold':cold,'warm':warm,'cache_after':cache(),'reverted_after_measurement':trial<3})
  if trial<3:assert rpc('evm_revert',[snap])
 verification['cache_after']=cache();save(O/'verification_results.json',verification)
 # Preserve originals; prepare supplementary semantic mutations separately.
 mutations=[]
 for name,eid in [('B_replacement_key','ZA2-E06'),('C_one_bit_key','ZA2-E07')]:
  b=bytes.fromhex((A/f'payloads/{name}.hex').read_text().strip()[2:]);x=decode([SCHEMA],b)[0];assert encode([SCHEMA],[x])==b
  assert [i for i in range(9) if x[i]!=v[i]]==[6];mutations.append((eid,name,b,proof,vk,6))
 mp=bytearray(proof);mp[-1]^=1;assert mp[:4]==proof[:4] and sum((a^b).bit_count() for a,b in zip(mp,proof))==1
 mutations += [('ZA2-E08','proof_one_bit',j,bytes(mp),vk,None),('ZA2-E09','wrong_program_vk',j,proof,agg,None)]
 for field,name in [(7,'pcr'),(2,'timestamp'),(5,'nonce'),(4,'user_data'),(0,'result')]:
  x=list(v)
  if field==7:
   pcrs=list(v[7]);index,(a,b)=pcrs[0];a=bytes([a[0]^1])+a[1:];pcrs[0]=(index,(a,b));x[field]=tuple(pcrs)
  elif field==2:x[field]=v[field]+1
  elif field in (4,5):assert v[field];x[field]=bytes([v[field][0]^1])+v[field][1:]
  else:x[field]=1
  x=tuple(x);b=encode([SCHEMA],[x]);assert decode([SCHEMA],b)[0]==x;assert [i for i in range(9) if x[i]!=v[i]]==[field]
  mutations.append(('ZA2-SUPP',name,b,proof,vk,field))
 errors={Web3.to_hex(Web3.keccak(text=x['name']+'('+','.join(i['type'] for i in x['inputs'])+')')[:4]):x['name'] for x in artifact('SP1Verifier')['abi'] if x['type']=='error'}
 save(O/'error_selectors.json',errors)
 for eid,name,b,p,key,field in mutations:
  dest=A/'mutations'/name;dest.mkdir(parents=True,exist_ok=False);(dest/'journal.abi').write_bytes(b);(dest/'proof.bin').write_bytes(p)
  x=decode([SCHEMA],b)[0];diff=[{'offset':i,'original':a,'modified':c,'xor':a^c} for i,(a,c) in enumerate(zip(j,b)) if a!=c]
  manifest={'experiment_id':eid,'name':name,'original_journal_sha256':digest(j),'modified_journal_sha256':digest(b),'original_proof_sha256':digest(proof),'used_proof_sha256':digest(p),'program_vk':key,'original_vk':vk,'journal_bytes':len(b),'canonical_abi':encode([SCHEMA],[x])==b,'field_equalities':{FIELDS[i]:x[i]==v[i] for i in range(9)},'journal_byte_differences':diff,'journal_bit_differences':sum(z['xor'].bit_count() for z in diff),'original_key':v[6],'used_key':x[6],'proof_byte_differences':[{'offset':i,'original':a,'modified':c} for i,(a,c) in enumerate(zip(proof,p)) if a!=c]}
  if name=='C_one_bit_key':assert len(b)==len(j) and len(x[6])==139 and manifest['journal_bit_differences']==1
  save(dest/'manifest.json',manifest)
  targets=[('SP1',sp1.functions.verifyProof(key,b,p))]
  if name!='wrong_program_vk':targets.append(('Nitro',nitro.functions.verifyWithProgramId(b,2,key,p)))
  for target,f in targets:
   label=eid+'_'+name+'_'+target;c=raw_call(label,f,False)
   trace=c['trace'];output=trace.get('output','0x');selector=output[:10];error=errors.get(selector,'unclassified')
   row,receipt,tr=tx(label,f,expected=0)
   # Reject transport/selector/ABI/out-of-gas failures as binding evidence.
   assert error!='unclassified',(label,output,c['response'])
   assert error not in ('WrongVerifierSelector',),(label,error)
   security.append({'experiment_id':eid,'name':name,'target':target,'expected':'reject','actual':'reject','rejection_error':error,'revert_selector':selector,'revert_data':output,'gas_used':row['gas_used'],'transaction_hash':row['hash'],'proof_unchanged':p==proof,'vk_unchanged':key==vk,'canonical_abi':True,'manifest':str(dest.relative_to(R)/'manifest.json'),'call_trace':f'calls/{label}.json','transaction_trace':row['trace_path']})
   save(O/'security_test_results.json',security)
 # E10 final positive transaction and return equality after all mutations.
 raw_call('ZA2-E10_final_sp1',sp1.functions.verifyProof(vk,j,proof),True);tx('ZA2-E10_final_sp1',sp1.functions.verifyProof(vk,j,proof))
 raw_call('ZA2-E10_final_nitro',nitro.functions.verifyWithProgramId(j,2,vk,proof),True);assert nitro.functions.verifyWithProgramId(j,2,vk,proof).call()[6]==v[6];tx('ZA2-E10_final_nitro',nitro.functions.verifyWithProgramId(j,2,vk,proof))
 assert digest(source.read_bytes())==digest(src) and bytes.fromhex(json.loads(source.read_text())['onchain_proof'][2:])==proof
 verification.update(final_positive_control=True,original_artifacts_unchanged=True,final_block=dict(w.eth.get_block('latest')),status='PASS');save(O/'verification_results.json',verification);save(O/'call_results.json',calls)
 with (O/'gas_measurements.csv').open('w',newline='') as f:
  writer=csv.DictWriter(f,fieldnames=list(txs[0]));writer.writeheader();writer.writerows(txs)
 print(json.dumps({'status':'PASS','contracts':deployments,'original_proof_verified':True,'returned_key_matches':True,'negative_calls_and_transactions':len(security),'cold_warm':[(x['cold']['gas_used'],x['warm']['gas_used']) for x in verification['trials']]},indent=2))
if __name__=='__main__':main()
