from pathlib import Path
import json
from web3 import Web3
R=Path(__file__).resolve().parents[2];O=R/'results/za2';w=Web3(Web3.HTTPProvider('http://127.0.0.1:18547'))
txs=json.loads((O/'transaction_results.json').read_text());rows=[]
def walk(x,depth=0):
 yield x,depth
 for c in x.get('calls',[]):yield from walk(c,depth+1)
for tx in txs:
 d=json.loads((O/tx['trace_path']).read_text()).get('result',{});pre=[];children=[]
 for c,depth in walk(d):
  to=int(c.get('to','0x0'),16)
  if 1<=to<=10:pre.append({'address':c['to'],'depth':depth,'gas_used':int(c.get('gasUsed','0x0'),16),'output':c.get('output'),'error':c.get('error'),'input_bytes':len(c.get('input','0x')[2:])//2})
  if c.get('input','').startswith('0x') and depth and c.get('to','').lower()==json.loads((O/'deployment_results.json').read_text())['contracts'][0]['address'].lower():children.append({'depth':depth,'selector':c['input'][:10],'gas_used':int(c.get('gasUsed','0x0'),16),'error':c.get('error')})
 rows.append({'label':tx['label'],'receipt_gas':tx['gas_used'],'trace_root_gas':tx['trace_root_gas_used'],'precompiles':pre,'sp1_child_calls':children})
storage=[]
for label in ('ZA2-E05_cold_3','ZA2-E05_warm_3'):
 tx=next(x for x in txs if x['label']==label)
 ans=w.provider.make_request('debug_traceTransaction',[tx['hash'],{'disableMemory':True,'disableStorage':True,'disableStack':True}])
 (O/f'traces/{label}.opcode.json').write_text(json.dumps(ans,indent=2))
 ops=ans.get('result',{}).get('structLogs',[])
 storage.append({'label':label,'sstore':[{'pc':x['pc'],'depth':x['depth'],'gasCost':x['gasCost']} for x in ops if x['op']=='SSTORE'],'raw_trace_gas':ans.get('result',{}).get('gas')})
out={'call_traces':rows,'storage_traces':storage,'interpretation':'Anvil callTracer root gasUsed equals transaction receipt gas here; it is not an isolated internal-execution figure. Child call/precompile gas and opcode SSTORE costs are separate observed scopes.'}
(O/'trace_analysis.json').write_text(json.dumps(out,indent=2));print(json.dumps(storage,indent=2))
