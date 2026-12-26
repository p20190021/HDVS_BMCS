"""Genuine ZA3-proof registration plus limited standalone ZA5 registry tests."""
from pathlib import Path
from collections.abc import Mapping
import json,hashlib,csv,gzip
from web3 import Web3
from web3.logs import DISCARD
from eth_abi import decode,encode
from eth_keys import keys

R=Path(__file__).resolve().parents[2];O=R/'results/za5';A=R/'artifacts/za5'
SCHEMA='(uint8,uint8,uint64,bytes32[],bytes,bytes,bytes,(uint64,(bytes32,bytes16))[],string)'
def norm(x):
 if isinstance(x,bytes):return '0x'+x.hex()
 if isinstance(x,Mapping):return {str(k):norm(v) for k,v in x.items()}
 if isinstance(x,(tuple,list)):return [norm(v) for v in x]
 return x
def save(p,x):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(norm(x),indent=2),encoding='utf8')
def sha(b):return hashlib.sha256(b).hexdigest()
def artifact(name,original=False):
 return json.loads((R/f'artifacts/za1/solidity-v6/{name}.json' if original else A/f'contracts/{name}.json').read_text())
def main():
 assert not (O/'transaction_results.json').exists(),'Review partial run instead of overwriting or redeploying'
 proof=(R/'artifacts/za3/wrap_recovered/proof.evm.bin').read_bytes()
 journal=(R/'artifacts/za3/wrap_recovered/journal.abi').read_bytes()
 assert len(proof)==356 and proof[:4].hex()=='4388a21c' and sha(proof)=='3e7d412dc922933f29c8b69dda0ad533db808f78a69b2db3a84b0e30124abe1e'
 assert sha(journal)=='d6f21bf05343cff1d3ea5f7043bd113d653a59ddda0ba810d258821a5b2ac5f1'
 v=decode([SCHEMA],journal)[0];assert encode([SCHEMA],[v])==journal and v[0]==0
 raw=bytes.fromhex(v[6].decode('ascii')[10:-1]);x=int.from_bytes(raw[:32],'little');y=int.from_bytes(raw[32:],'little')
 p=2**256-2**32-977;assert x<p and y<p and (y*y-x*x*x-7)%p==0
 point=keys.PublicKey.from_compressed_bytes(bytes([2+(y&1)])+x.to_bytes(32,'big'))
 assert point.to_bytes()==x.to_bytes(32,'big')+y.to_bytes(32,'big')
 signer=point.to_checksum_address();assert signer=='0x152F094DAc2206b371F267ab92105Afd92af39f9'
 ids=json.loads((R/'logs/za1/v6_program_ids.json').read_text());vk=bytes.fromhex(ids['verifier_id'][2:])
 save(A/'input_references.json',{'proof_path':'artifacts/za3/wrap_recovered/proof.evm.bin','proof_sha256':sha(proof),'journal_path':'artifacts/za3/wrap_recovered/journal.abi','journal_sha256':sha(journal),'proof_bytes':len(proof),'journal_bytes':len(journal),'authenticated_key':v[6],'authenticated_key_ascii':v[6].decode(),'canonical_sec1':b'\x04'+point.to_bytes(),'derived_address':signer,'key_keccak256':Web3.keccak(v[6]),'program_id':vk,'selector':proof[:4],'independent_eth_keys_roundtrip':True,'private_key_or_possession_available':False})
 w=Web3(Web3.HTTPProvider('http://127.0.0.1:18547',request_kwargs={'timeout':120}))
 assert w.is_connected() and w.eth.chain_id==31338 and w.eth.block_number==0 and w.eth.get_block(0).timestamp==1723799509
 owner=w.eth.accounts[0];rows=[];security=[];deployments=[];branch='setup'
 save(O/'chain_configuration.json',{'client':w.client_version,'chain_id':w.eth.chain_id,'genesis':dict(w.eth.get_block(0)),'hardfork':'prague','steps_tracing':True,'compiler':'solc0.8.27','optimizer_runs':200})
 def rpc(method,params):
  q=w.provider.make_request(method,params);assert 'error' not in q,(method,q)
  return q['result']
 def transaction(label,f,expected=1):
  h=f.transact({'from':owner,'gas':10000000});receipt=w.eth.wait_for_transaction_receipt(h);t=w.eth.get_transaction(h)
  trace=w.provider.make_request('debug_traceTransaction',[Web3.to_hex(h),{'tracer':'callTracer'}])
  save(O/f'traces/{label}.json',trace);save(O/f'receipts/{label}.json',dict(receipt));save(O/f'transactions/{label}.json',dict(t));save(O/f'blocks/{label}.json',dict(w.eth.get_block(receipt.blockNumber)))
  row={'label':label,'branch':branch,'hash':Web3.to_hex(h),'status':receipt.status,'gas_used':receipt.gasUsed,'calldata_bytes':len(t.input)}
  rows.append(row);save(O/'transaction_results.json',rows);assert receipt.status==expected,(label,row)
  return receipt
 def call(label,f,expected=True):
  request={'from':owner,'to':f.address,'data':f._encode_transaction_data(),'gas':hex(10000000)}
  result=w.provider.make_request('eth_call',[request,'latest'])
  tr=w.provider.make_request('debug_traceCall',[request,'latest',{'tracer':'callTracer'}])
  save(O/f'calls/{label}.json',{'request':request,'response':result,'trace':tr})
  assert ('error' not in result)==expected,(label,result)
  return result,tr
 def deploy(name,args,original=False):
  a=artifact(name,original);c=w.eth.contract(abi=a['abi'],bytecode=a['bytecode']['object']);r=transaction('deploy_'+name,c.constructor(*args))
  c=w.eth.contract(address=r.contractAddress,abi=a['abi']);actual=bytes(w.eth.get_code(c.address));template=bytearray.fromhex(a['deployedBytecode']['object'].removeprefix('0x'));masked=bytearray(actual)
  refs=a['deployedBytecode'].get('immutableReferences',{})
  for positions in refs.values():
   for item in positions:
    start=item['start'];length=item['length'];masked[start:start+length]=bytes(length);template[start:start+length]=bytes(length)
  assert masked==template,(name,'runtime does not match compiled template')
  deployments.append({'name':name,'address':c.address,'constructor':args,'runtime_bytes':len(actual),'runtime_sha256':sha(actual),'runtime_keccak256':Web3.keccak(actual),'matches_compiled_runtime_template':True,'immutable_references':refs,'original_verifier':original,'artifact_sha256':sha((R/f'artifacts/za1/solidity-v6/{name}.json' if original else A/f'contracts/{name}.json').read_bytes())})
  save(O/'deployment_results.json',deployments);return c
 sp=deploy('SP1Verifier',[],True);ni=deploy('NitroEnclaveVerifier',[owner,10800,[]],True)
 reg=deploy('EnclaveRegistry',[ni.address,vk,Web3.keccak(journal)])
 # Public deterministic TEST fixtures only. Never attributed to the attested key.
 authority=keys.PrivateKey(hashlib.sha256(b'ZA5 SIMULATION FIXTURE AUTHORITY NOT HARDWARE').digest())
 simulated=keys.PrivateKey(hashlib.sha256(b'ZA5 SIMULATION FIXTURE SIGNER NOT HARDWARE').digest())
 sim=deploy('SimulatedEnclaveRegistry',[authority.public_key.to_checksum_address()])
 assert signer!=simulated.public_key.to_checksum_address() and reg.functions.MODE().call()==1 and sim.functions.MODE().call()==2
 assert reg.functions.nitroVerifier().call()==ni.address and bytes(reg.functions.programId().call())==vk and bytes(reg.functions.expectedJournalHash().call())==Web3.keccak(journal)
 assert bytes(reg.functions.verifierCodeHash().call())==Web3.keccak(bytes(w.eth.get_code(ni.address)))
 assert sp.functions.VERSION().call()=='v6.1.0' and bytes(sp.functions.VERIFIER_HASH().call())[:4]==proof[:4]
 root=hashlib.sha256((R/'artifacts/za1/aws_root_official.der').read_bytes()).digest()
 transaction('configure_root',ni.functions.setRootCert(root))
 transaction('configure_Succinct2',ni.functions.setZkConfiguration(2,(vk,bytes.fromhex(ids['aggregator_id'][2:]),sp.address),bytes.fromhex(ids['verifier_proof_id'][2:])))
 assert bytes(ni.functions.rootCert().call())==root and ni.functions.getZkConfig(2).call()[2]==sp.address
 save(O/'verifier_configuration.json',{'root':root,'program_ids':ids,'coprocessor_enum':2,'configuration':ni.functions.getZkConfig(2).call(),'max_time_diff':ni.functions.maxTimeDiff().call(),'original_sp1_version':sp.functions.VERSION().call()})
 call('initial_sp1',sp.functions.verifyProof(vk,journal,proof))
 call('initial_nitro',ni.functions.verifyWithProgramId(journal,2,vk,proof))
 def state():
  return {'recorded':reg.functions.recorded().call(),'record':reg.functions.registration().call(),'cert_cache':[ni.functions.trustedIntermediateCerts(x).call() for x in v[3][1:]]}
 initial=state();assert initial['recorded'] is False and initial['cert_cache']==[False]*4
 base=rpc('evm_snapshot',[])
 def reset():
  nonlocal base
  assert rpc('evm_revert',[base]);base=rpc('evm_snapshot',[]);assert state()==initial
 def negative(label,f,kind,selector=None):
  before=state();ans,tr=call(label,f,False);out=tr.get('result',{}).get('output','')
  if selector:assert out.startswith(selector),(label,out)
  transaction(label,f,0);after=state();assert after==before,(label,'state changed')
  item={'name':label,'kind':kind,'error_output':out,'unchanged_registration_and_certificate_cache':True}
  security.append(item);save(O/'security_test_results.json',security)
 branch='negative-key'
 mutation=(R/'artifacts/za3/mutations/one_bit_key/journal.abi').read_bytes()
 assert sum((a^b).bit_count() for a,b in zip(journal,mutation))==1
 negative('modified_authenticated_key',reg.functions.registerHistorical(mutation,proof),'genuine original proof with altered journal',Web3.to_hex(Web3.keccak(text='ProofInvalid()')[:4]))
 reset();branch='negative-proof'
 invalid=proof[:-1]+bytes([proof[-1]^1]);(A/'invalid_proof.bin').write_bytes(invalid)
 save(A/'invalid_proof_manifest.json',{'source_proof_sha256':sha(proof),'invalid_proof_sha256':sha(invalid),'byte_offset':len(proof)-1,'xor':1,'selector_unchanged':invalid[:4]==proof[:4]})
 negative('invalid_proof',reg.functions.registerHistorical(journal,invalid),'genuine original journal with one-bit proof corruption')
 reset();branch='negative-Nitro-time-policy'
 rpc('evm_setNextBlockTimestamp',[v[2]//1000+10801]);rpc('evm_mine',[])
 assert ni.functions.verifyWithProgramId(journal,2,vk,proof).call()[0]==3
 call('expired_sample_sp1_still_valid',sp.functions.verifyProof(vk,journal,proof))
 negative('unsuccessful_Nitro_result',reg.functions.registerHistorical(journal,proof),'genuine proof succeeds but original Nitro returns InvalidTimestamp',Web3.to_hex(Web3.keccak(text='AttestationNotSuccessful(uint8)')[:4]))
 reset();branch='cold-registration'
 cold_start=state();cold=transaction('register_cold',reg.functions.registerHistorical(journal,proof))
 def read_record(label,receipt):
  s=state();record=s['record'];assert s['recorded'] and record[0]==signer and record[1]==v[2] and bytes(record[3])==Web3.keccak(v[6]) and bytes(record[4])==Web3.keccak(journal)
  assert s['cert_cache']==[True]*4
  events=reg.events.HistoricalIdentityRegistered().process_receipt(receipt,errors=DISCARD)
  assert len(events)==1 and events[0]['args']['signer']==signer and bytes(events[0]['args']['authenticatedKey'])==v[6]
  save(O/f'{label}_registration.json',{'state':s,'event':dict(events[0]),'historical_authorized_signer':reg.functions.isAuthorizedSigner(signer).call(),'historical_hardware_authorized':reg.functions.isHardwareAuthorizedSigner(signer).call()})
  return s
 cold_state=read_record('cold',cold)
 def storage_trace(label):
  row=next(x for x in rows if x['label']==label)
  tr=w.provider.make_request('debug_traceTransaction',[row['hash'],{'disableStorage':True,'disableMemory':True,'disableStack':False}])
  assert 'error' not in tr,tr
  with gzip.open(O/f'traces/{label}.opcodes.json.gz','wt',encoding='utf8') as f:json.dump(norm(tr),f)
  ops=tr.get('result',{}).get('structLogs',[]);entries=[]
  for x in ops:
   if x.get('op')=='SSTORE' and x.get('depth')==1:
    stack=x.get('stack',[]);entries.append({'pc':x['pc'],'gas_cost':x['gasCost'],'slot':stack[-1] if stack else None,'value':stack[-2] if len(stack)>1 else None})
  save(O/f'{label}_storage_trace.json',{'opcode_steps':len(ops),'root_registry_sstore_operations':entries,'scope':'Exact registry-depth SSTORE opcode charges, not complete storage overhead or net receipt gas; excludes SLOAD/codec/events/intrinsic and refunds.'})
 storage_trace('register_cold')
 before_replay=state();branch='replay-after-cold'
 negative('registration_replay',reg.functions.registerHistorical(journal,proof),'duplicate historical journal; cannot reset timestamp',Web3.to_hex(Web3.keccak(text='AlreadyRegistered()')[:4]));assert state()==before_replay
 reset();branch='warm-certificate-preparation'
 transaction('warm_Nitro_cache',ni.functions.verifyWithProgramId(journal,2,vk,proof));warm_start=state()
 assert warm_start['recorded'] is False and warm_start['cert_cache']==[True]*4
 save(O/'cold_warm_initial_states.json',{'cold':cold_start,'warm':warm_start,'initial_snapshot':base,'note':'Registry empty in both branches. Warm branch populates only Nitro certificate cache. Prior cold registration and replay reverted through the controlled base snapshot; receipts/traces retain their branch identity.'})
 branch='warm-registration';warm=transaction('register_warm',reg.functions.registerHistorical(journal,proof));warm_state=read_record('warm',warm);storage_trace('register_warm')
 transaction('lookup_historical_identity',reg.functions.isHistoricalIdentity(signer));transaction('lookup_record',reg.functions.registration());transaction('lookup_hardware_denial',reg.functions.isHardwareAuthorizedSigner(signer))
 branch='simulation-only'
 simsigner=simulated.public_key.to_checksum_address();nonce=Web3.keccak(text='ZA5-one-time-simulated-service-nonce');expiry=1723803109
 digest=bytes(sim.functions.enrollmentDigest(simsigner,nonce,expiry).call())
 def signature(key):
  s=key.sign_msg_hash(digest);return s.r.to_bytes(32,'big')+s.s.to_bytes(32,'big')+bytes([s.v+27])
 before_history=state();transaction('register_simulated_fixture',sim.functions.registerSimulated(simsigner,nonce,expiry,signature(simulated),signature(authority)))
 assert state()==before_history
 separation={'historical_signer':signer,'simulated_fixture_signer':simsigner,'simulated_authority':authority.public_key.to_checksum_address(),'historical_mode':reg.functions.MODE().call(),'simulation_mode':sim.functions.MODE().call(),'history_recognizes_simulated':reg.functions.isHistoricalIdentity(simsigner).call(),'history_authorizes_simulated':reg.functions.isAuthorizedSigner(simsigner).call(),'history_hardware_authorizes_history':reg.functions.isHardwareAuthorizedSigner(signer).call(),'simulation_authorizes_history':sim.functions.isAuthorizedSigner(signer).call(),'simulation_authorizes_fixture':sim.functions.isAuthorizedSigner(simsigner).call(),'simulation_hardware_authorizes_fixture':sim.functions.isHardwareAuthorizedSigner(simsigner).call(),'history_unchanged_after_simulation':state()==before_history,'fixture_not_existing_adjudicator_integration':True,'production_registration_implemented':False}
 assert not separation['history_recognizes_simulated'] and not separation['history_authorizes_simulated'] and not separation['history_hardware_authorizes_history'] and not separation['simulation_authorizes_history'] and separation['simulation_authorizes_fixture'] and not separation['simulation_hardware_authorizes_fixture']
 save(O/'mode_separation.json',separation)
 branch='final-control'
 call('final_sp1',sp.functions.verifyProof(vk,journal,proof));transaction('final_sp1',sp.functions.verifyProof(vk,journal,proof))
 ans,tr=call('final_nitro',ni.functions.verifyWithProgramId(journal,2,vk,proof));assert decode([SCHEMA],bytes.fromhex(ans['result'][2:]))[0]==v
 transaction('final_nitro',ni.functions.verifyWithProgramId(journal,2,vk,proof))
 assert sha((R/'artifacts/za3/wrap_recovered/proof.evm.bin').read_bytes())==sha(proof) and sha((R/'artifacts/za3/wrap_recovered/journal.abi').read_bytes())==sha(journal)
 security += [{'name':'no_independent_signer_argument','kind':'ABI inspection plus unit unknown-selector rejection; signer derived from verifier return','pass':True},{'name':'historical_simulated_production_separation','kind':'actual separate deployments; no production authorization path','pass':True},{'name':'final_original_positive_controls','kind':'genuine original SP1/Nitro calls and transactions','pass':True}]
 save(O/'security_test_results.json',security)
 with (O/'gas_measurements.csv').open('w',newline='') as f:
  writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
 save(O/'experiment_summary.json',{'status':'EXPERIMENTS_PASSED_FINAL_AUDIT_PENDING','transactions':len(rows),'negative_transactions':sum(x['status']==0 for x in rows),'proof_reused':True,'registered_signer':signer,'cold_receipt_gas':cold.gasUsed,'warm_receipt_gas':warm.gasUsed,'original_final_controls':True,'new_ZKPs':0,'hardware_application_authorization':False})
 print('ZA5 genuine historical registration, controlled cold/warm measurements and limited security tests passed.')
if __name__=='__main__':main()
