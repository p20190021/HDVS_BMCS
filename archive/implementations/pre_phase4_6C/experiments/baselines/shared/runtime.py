"""Comparison-only compilation, actual receipt capture and compact result codec."""
import hashlib,json,subprocess,time
from pathlib import Path
from web3 import Web3
from protocol.deployment import enforce_transaction_cap,transaction_gas
from protocol.integrated import transaction_hash_from_error

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'experiments/baselines'
CAP=16777216

def compile_contracts(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    sources={p.relative_to(BASE).as_posix():{'content':p.read_text()} for p in BASE.rglob('*.sol')}
    inp={'language':'Solidity','sources':sources,'settings':{'optimizer':{'enabled':True,'runs':200},'viaIR':True,'evmVersion':'shanghai','outputSelection':{'*':{'*':['abi','evm.bytecode.object','evm.deployedBytecode.object']}}}}
    raw=json.dumps(inp);(output/'compiler_input.json').write_text(raw)
    proc=subprocess.run([__import__('reproduction.runtime',fromlist=['solc']).solc(),'--standard-json'],input=raw,text=True,capture_output=True,check=True)
    reply=json.loads(proc.stdout[proc.stdout.index('{'):]);(output/'compiler_output.json').write_text(json.dumps(reply))
    errors=[x['formattedMessage'] for x in reply.get('errors',[]) if x['severity']=='error']
    if errors:raise RuntimeError('\n'.join(errors))
    hashes={name:hashlib.sha256(v['content'].encode()).hexdigest() for name,v in sources.items()}
    identity={'schema_version':'1.0','status':'ACTIVE_SOURCE_MATCH_REQUIRED','source_hashes':hashes,'settings':inp['settings'],'compiler_input_sha256':hashlib.sha256(raw.encode()).hexdigest()}
    (output/'ACTIVE_COMPILER.json').write_text(json.dumps(identity,indent=2))
    return {name:{'abi':a['abi'],'bytecode':a['evm']['bytecode']['object'],'runtime':a['evm']['deployedBytecode']['object'],'source':source,'source_hashes':hashes,'compiler_input_sha256':identity['compiler_input_sha256']} for source,items in reply['contracts'].items() for name,a in items.items() if a['evm']['bytecode']['object']}

class Chain:
    def __init__(self,rpc,output):
        self.w3=Web3(Web3.HTTPProvider(rpc));enforce_transaction_cap(self.w3)
        self.owner=self.w3.eth.accounts[0];self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.transactions=[];self.deployments=[]
    def send(self,fn,who=None,value=0,label=None,success=True):
        start=time.perf_counter()
        try:h=fn.transact({'from':who or self.owner,'value':value,'gas':transaction_gas(self.w3)})
        except ValueError as exc:
            h=transaction_hash_from_error(exc)
            if h is None:raise
        receipt=self.w3.eth.wait_for_transaction_receipt(h);tx=self.w3.eth.get_transaction(h)
        row={'operation':label or getattr(fn,'fn_name','deployment'),'transaction':receipt.transactionHash.hex(),'status':receipt.status,'gas_used':receipt.gasUsed,'calldata_bytes':len(tx['input']),'gas_allowance':tx['gas'],'submit_to_receipt_seconds':time.perf_counter()-start,'transaction_record':dict(tx),'receipt':dict(receipt)}
        self.transactions.append(row);self.flush()
        assert tx['gas']<=CAP and receipt.gasUsed<=CAP
        assert receipt.status==int(success),row['operation']
        return receipt
    def deploy(self,artifact,*args):
        if not artifact.get('source_hashes'):raise ValueError('Historical unidentified compiler artifact cannot be deployed')
        for name,digest in artifact['source_hashes'].items():
            if hashlib.sha256((BASE/name).read_text().encode()).hexdigest()!=digest:raise ValueError('Obsolete compiler artifact: '+name)
        f=self.w3.eth.contract(abi=artifact['abi'],bytecode=artifact['bytecode']);ctor=f.constructor(*args)
        data=ctor.build_transaction({'from':self.owner,'gas':transaction_gas(self.w3)})['data']
        runtime=len(artifact['runtime'])//2;init=len(data.removeprefix('0x'))//2
        assert runtime<=24576 and init<=49152
        rec=self.send(ctor,label='deploy_'+artifact['source'])
        c=self.w3.eth.contract(address=rec.contractAddress,abi=artifact['abi']);assert len(self.w3.eth.get_code(c.address))==runtime
        self.deployments.append({'source':artifact['source'],'address':c.address,'runtime_bytes':runtime,'creation_bytes':len(artifact['bytecode'])//2,'full_initcode_bytes':init,'runtime_headroom':24576-runtime,'transaction':rec.transactionHash.hex()});self.flush();return c
    def flush(self):
        (self.output/'transactions.json').write_text(json.dumps(self.transactions,indent=2,default=json_default))
        (self.output/'deployment_records.json').write_text(json.dumps(self.deployments,indent=2))

def json_default(v):
    if isinstance(v,bytes):return '0x'+v.hex()
    if hasattr(v,'items'):return dict(v)
    raise TypeError(type(v).__name__)

def pack(acceptance,scores):
    return b''.join(((int(a)<<14)|int(s)).to_bytes(2,'big') for aa,ss in zip(acceptance,scores) for a,s in zip(aa,ss))

def unpack(blob,np,m):
    assert len(blob)==2*np*m
    cells=[int.from_bytes(blob[i:i+2],'big') for i in range(0,len(blob),2)]
    return {'acceptance':[[cells[i*m+x]>>14 for x in range(m)] for i in range(np)],'scores':[[cells[i*m+x]&16383 for x in range(m)] for i in range(np)]}
