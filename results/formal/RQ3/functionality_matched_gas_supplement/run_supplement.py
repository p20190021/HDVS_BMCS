"""Isolated paired recording experiment. Never computes Algorithm 1."""
import sys,json,time,hashlib,subprocess,statistics,csv,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from web3 import Web3
from eth_abi import encode
from eth_utils import keccak
from crypto.codec import Signer,verify_digest
from experiments.instrumentation.export import write_workbook
OUT=Path(__file__).resolve().parent
RPC='http://127.0.0.1:18548'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):Path(p).write_text(json.dumps(x,indent=2,default=lambda v:v.hex() if isinstance(v,bytes) else dict(v))+'\n')
def load(p):return json.loads(Path(p).read_text())
def output(case):
 d=load(ROOT/case['execution']);v=d['outputs'][0];exp=v['reference']['expected']
 a,s,f=v['acceptance'],v['scores'],v['flags']
 assert (a,s,f)==(exp['acceptance'],exp['scores'],exp['flags'])
 return a,s,f

def signer_mode():
 # Simulated enclave process: private key stays in this process, approved outputs only.
 signer=Signer();print(json.dumps({'address':signer.address}),flush=True)
 cases=load(OUT/'Inputs.json')
 for line in sys.stdin:
  q=json.loads(line);case=cases[q['index']];a,s,f=output(case)
  context=bytes.fromhex(q['context']);claim=keccak(encode(['string','bytes','address','uint8[][]','uint16[][]','uint8[]'],['CLAIM',context,q['sender'],a,s,f]))
  digest=keccak(encode(['string','uint256','address','uint64','uint256','bytes32'],['MATCHED-TPV-CLAIM',q['chain'],q['contract'],1,0,claim]))
  print(json.dumps({'signature':signer.sign_digest(digest).hex(),'claim':claim.hex(),'digest':digest.hex()}),flush=True)

def main():
 start=time.perf_counter();assert not (OUT/'Pairs.json').exists(),'Completed pairs exist; do not repeat.'
 protected=['results/formal/RQ3/RQ3_Results.xlsx','results/formal/RQ3/RQ3_execution_summary.json','docs/RQ3_Execution_Report.md','contracts/BRSC.sol','contracts/TSSC.sol','contracts/TaskTypes.sol','experiments/baselines/tpv/contracts/TPVResult.sol']
 protected=[p for p in protected if (ROOT/p).exists()]
 before={p:sha(ROOT/p) for p in protected};save(OUT/'Preserved_Hashes.json',before)
 trials=[json.loads(l) for l in (ROOT/'results/formal/RQ3/RQ3_trials.jsonl').read_text().splitlines()]
 cases=[]
 for c,i in [(c,0) for c in range(7)]+[(6,1),(1,1)]:
  tid=f'RQ3-scalability-c{c}-HDVS-M-i{i}';t=next(v for v in trials if v['trial_id']==tid)
  p=Path(t['source'].replace('\\','/'))/'execution.json';a,s,f=output({'execution':str(p)})
  cases.append({'configuration':c,'iteration':i,'trial_id':tid,'execution':str(p),'execution_sha256':sha(ROOT/p),'NRP':t['NRP'],'NDP':5*t['matrix_columns'],'columns':t['matrix_columns'],'rows':5,'acceptance':a,'scores':s,'flags':f,'output_abi_sha256':hashlib.sha256(encode(['uint8[][]','uint16[][]','uint8[]'],[a,s,f])).hexdigest()})
 save(OUT/'Inputs.json',cases)
 sources={str(p.relative_to(ROOT)).replace('\\','/'):{'content':p.read_text()} for p in [OUT/'MatchedCrypto.sol',OUT/'MatchedProvisional.sol',ROOT/'contracts/TaskTypes.sol']}
 inp={'language':'Solidity','sources':sources,'settings':{'optimizer':{'enabled':True,'runs':200},'viaIR':True,'evmVersion':'shanghai','outputSelection':{'*':{'*':['abi','evm.bytecode.object','evm.deployedBytecode.object']}}}}
 solc=Path(__import__('reproduction.runtime',fromlist=['solc']).solc())
 compiled=json.loads(subprocess.run([str(solc),'--standard-json'],input=json.dumps(inp),capture_output=True,text=True,check=True).stdout)
 errors=[e for e in compiled.get('errors',[]) if e['severity']=='error'];assert not errors,errors
 save(OUT/'Compiler_Settings.json',inp['settings'])
 child=subprocess.Popen([sys.executable,'-B',__file__,'--signer'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
 signer=json.loads(child.stdout.readline())['address']
 w=Web3(Web3.HTTPProvider(RPC));sender=w.eth.accounts[0]
 def rpc(method,args=[]):
  v=w.provider.make_request(method,args)
  if 'error' in v:raise RuntimeError(v)
  return v['result']
 env={'rpc':RPC,'chain_id':w.eth.chain_id,'client':w.client_version,'block_gas_limit':w.eth.get_block('latest').gasLimit,'sender':sender,'simulated_enclave_signer':signer,'compiler':subprocess.check_output([str(solc),'--version'],text=True),'transaction_gas_allowance':10000000,'gas_price':int(w.eth.gas_price),'authentication':'Isolated simulated enclave signer; not hardware-attested','mining':'Manual identical timestamps, snapshot/revert paired branches; receipts saved before revert'}
 save(OUT/'Environment.json',env)
 receipts=[];pairs=[]
 def transact(fn,label,timestamp=None):
  h=fn.transact({'from':sender,'gas':10000000,'gasPrice':env['gas_price']})
  rpc('evm_mine',[] if timestamp is None else [timestamp])
  r=w.eth.wait_for_transaction_receipt(h);tx=w.eth.get_transaction(h);block=w.eth.get_block(r.blockNumber)
  item={'label':label,'receipt':dict(r),'transaction':dict(tx),'block_timestamp':block.timestamp,'block_hash':block.hash.hex()}
  receipts.append(item);save(OUT/'Transactions.json',receipts)
  assert r.status==1,(label,dict(r))
  data=bytes(tx['input']);zero=data.count(0)
  return {'gas':r.gasUsed,'calldata_bytes':len(data),'zero_bytes':zero,'nonzero_bytes':len(data)-zero,'intrinsic_gas':21000+zero*4+(len(data)-zero)*16,'transaction_hash':h.hex(),'timestamp':block.timestamp}
 def deploy(name,*args):
  key=next(k for k in compiled['contracts'] if k.endswith(name+'.sol'));art=compiled['contracts'][key][name]
  tx=transact(w.eth.contract(abi=art['abi'],bytecode=art['evm']['bytecode']['object']).constructor(*args),'deployment:'+name)
  address=receipts[-1]['receipt']['contractAddress']
  return w.eth.contract(address=address,abi=art['abi']),{'runtime_bytes':len(art['evm']['deployedBytecode']['object'])//2,'creation_bytes':len(art['evm']['bytecode']['object'])//2,'deployment_gas':tx['gas']}
 rpc('miner_stop')
 try:
  crypto,cs=deploy('MatchedCrypto');record,rs=deploy('MatchedProvisional',crypto.address,signer,6,10)
  save(OUT/'Contract_Sizes.json',{'MatchedCrypto':cs,'MatchedProvisional':rs})
  previous=(6,10)
  for index,case in enumerate(cases):
   shape=(case['NRP'],case['columns'])
   if shape!=previous:transact(record.functions.configure(*shape),f'fixture_configuration:{index}');previous=shape
   address,version,attempt,context=record.functions.signingContext().call();assert address==signer and version==1 and attempt==1
   request={'index':index,'context':bytes(context).hex(),'sender':sender,'chain':w.eth.chain_id,'contract':record.address}
   child.stdin.write(json.dumps(request)+'\n');child.stdin.flush();signed=json.loads(child.stdout.readline())
   sig=bytes.fromhex(signed['signature']);verify_digest(bytes.fromhex(signed['digest']),sig,signer)
   a,s,f=output(case);value=encode(['uint8[][]','uint16[][]','uint8[]'],[a,s,f])
   expected=case['NRP'].to_bytes(4,'big')+bytes(f)+b''.join(((x<<14)|y).to_bytes(2,'big') for ar,sr in zip(a,s) for x,y in zip(ar,sr))
   timestamp=w.eth.get_block('latest').timestamp+1;branches=[];stored=[]
   for authenticated in [False,True]:
    snapshot=rpc('evm_snapshot')
    assert record.functions.epochClaim(0).call()[3]==0
    fn=record.functions.uploadResultAuthenticated(1,0,value,sig) if authenticated else record.functions.uploadResult(1,0,value)
    branch=transact(fn,f'pair:{index}:'+('authenticated' if authenticated else 'reference'),timestamp)
    q=record.functions.epochClaim(0).call();assert bytes(q[0])==expected and bytes(q[1]).hex()==signed['claim'] and q[2]==timestamp+1000 and q[3]==1 and not q[4] and not q[5]
    stored.append([bytes(q[0]).hex(),bytes(q[1]).hex(),q[2],q[3],q[4],bytes(q[5]).hex()]);branches.append(branch)
    assert rpc('evm_revert',[snapshot])
   assert stored[0]==stored[1]
   r,c=branches;pair={'pair':index,'configuration':case['configuration'],'iteration':case['iteration'],'NRP':case['NRP'],'NDP':case['NDP'],'reference':r,'matched_TPV':c,'delta_gas':c['gas']-r['gas'],'delta_calldata_bytes':c['calldata_bytes']-r['calldata_bytes'],'delta_intrinsic_gas':c['intrinsic_gas']-r['intrinsic_gas'],'delta_execution_gas':c['gas']-r['gas']-c['intrinsic_gas']+r['intrinsic_gas'],'claim_digest':signed['claim'],'authentication_digest':signed['digest'],'signature':signed['signature'],'stored_claim':stored[0],'input_reference':case['execution']}
   pairs.append(pair);save(OUT/'Pair_Checkpoint.json',pairs)
   print(f"pair {index+1}/9: {r['gas']} -> {c['gas']} (delta {pair['delta_gas']})",flush=True)
 finally:
  rpc('miner_start');child.terminate();child.wait()
 save(OUT/'Pairs.json',pairs)
 assert all(sha(ROOT/p)==v for p,v in before.items())
 save(OUT/'Run_Summary.json',{'pairs':len(pairs),'result_transactions':2*len(pairs),'total_mined_transactions':len(receipts),'preparation_transactions':len(receipts)-2*len(pairs),'elapsed_seconds':time.perf_counter()-start,'protected_artifacts_unchanged':True})
if __name__=='__main__':
 if '--signer' in sys.argv:signer_mode()
 else:main()
