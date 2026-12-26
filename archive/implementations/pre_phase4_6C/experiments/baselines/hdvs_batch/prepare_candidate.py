"""Isolated full-protocol aggregate-CID feasibility candidate; never production."""
import sys,json,hashlib,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]

def prepare():
    out=ROOT/'archive/source_changes/phase4_6B';out.mkdir(parents=True,exist_ok=True)
    before=out/'protected_before.json'
    if not before.exists():
        frozen=json.loads((ROOT/'archive/source_changes/phase4_6A/source_hash_comparison.json').read_text())
        # Preserve the exact accepted inventory, plus every historical comparison source.
        paths=set()
        def walk(v):
            if isinstance(v,dict):
                if 'path' in v and (ROOT/v['path']).is_file():paths.add(v['path'])
                for x in v.values():walk(x)
            elif isinstance(v,list):
                for x in v:walk(x)
        walk(frozen)
        for folder in ('experiments/baselines','experiments/instrumentation'):
            paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT/folder).rglob('*') if p.suffix in ('.py','.sol','.json') and 'hdvs_batch' not in p.parts)
        paths.update(['docs/HDVS_BMCS_Experimental_Specification_v0.8.md','docs/HDVS_BMCS_Main_Aligned_Phase4_4D_TPV.tex'])
        before.write_text(json.dumps({p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sorted(paths)},indent=2))
        shutil.copy2(ROOT/'review/HDVS_BMCS_Source_Review.zip',out/'previous_review_phase4_6A.zip')
    folder=ROOT/'experiments/baselines/hdvs_batch/candidate';folder.mkdir(exist_ok=True)
    for name in ('BRSC.sol','TSSC.sol','TaskTypes.sol','AttestationTypes.sol'):
        text=(ROOT/'contracts'/name).read_text()
        if name=='BRSC.sol':
            text=text.replace('"REPORT",context,publisher,abi.encodePacked(bytes4(0x01551220),cid),transformed,ciphertext','"BATCH_REPORT_V1",context,publisher,transformed,ciphertext')
            text=text.replace('address publisher,bytes32 cid,bytes32 transformed','address publisher,bytes32 transformed')
        if name=='TaskTypes.sol':
            text=text.replace('verifyReport(bytes calldata,address,bytes32,bytes32,bytes32,bytes calldata)','verifyReport(bytes calldata,address,bytes32,bytes32,bytes calldata)')
        if name=='TSSC.sol':
            text=text.replace('struct Report {bytes32 cid;', 'mapping(uint256=>bytes32) public aggregateCID;\n    struct Report {')
            text=text.replace('uint256 e,Submission[] calldata batch) external {','uint256 e,bytes32 aggregate,Submission[] calldata batch) external {')
            text=text.replace('TaskTypes.EpochConfig memory p=cfg.epochs[e];\n        require(block.timestamp>=p.collectionStart', 'require(aggregate!=0 && aggregateCID[e]==0 && batch.length==cfg.publisherCount,SetupContext());\n        aggregateCID[e]=aggregate;\n        TaskTypes.EpochConfig memory p=cfg.epochs[e];\n        require(block.timestamp>=p.collectionStart')
            text=text.replace('v.cid!=0 && v.transformed','v.transformed')
            text=text.replace('reports[e][s.publisher].cid==0','reports[e][s.publisher].ciphertext==0')
            text=text.replace('s.publisher,v.cid,v.transformed','s.publisher,v.transformed')
            text=text.replace('defects[next].cid==record.cid','defects[next].cid==aggregateCID[e]')
            text=text.replace('reports[e][_publishers[i]].cid==0','reports[e][_publishers[i]].ciphertext==0')
            # Exact complete-cohort length implies nonempty; time<freezeTime implies evidenceState==0.
            text=text.replace(' && batch.length>0','').replace(' && evidenceState(e)==0','')
            text=text.replace('TaskTypes.EpochConfig memory p=cfg.epochs[e];\n        require(block.timestamp>=p.collectionStart','TaskTypes.EpochConfig storage p=cfg.epochs[e];\n        require(block.timestamp>=p.collectionStart')
        (folder/name).write_text(text)
    sources={p.name:{'content':p.read_text()} for p in folder.glob('*.sol')}
    inp={'language':'Solidity','sources':sources,'settings':{'optimizer':{'enabled':True,'runs':200},'viaIR':True,'evmVersion':'shanghai','outputSelection':{'*':{'*':['abi','evm.bytecode.object','evm.deployedBytecode.object']}}}}
    comp=ROOT/'experiments/baselines/hdvs_batch/compiler';comp.mkdir(exist_ok=True)
    raw=json.dumps(inp);(comp/'compiler_input.json').write_text(raw)
    proc=subprocess.run([__import__('reproduction.runtime',fromlist=['solc']).solc(),'--standard-json'],input=raw,text=True,capture_output=True,check=True)
    result=json.loads(proc.stdout[proc.stdout.index('{'):]);(comp/'compiler_output.json').write_text(json.dumps(result))
    errors=[x['formattedMessage'] for x in result.get('errors',[]) if x['severity']=='error']
    if errors:raise RuntimeError('\n'.join(errors))
    sizes={n:{'runtime_bytes':len(result['contracts'][n+'.sol'][n]['evm']['deployedBytecode']['object'])//2,'creation_bytes':len(result['contracts'][n+'.sol'][n]['evm']['bytecode']['object'])//2} for n in ('BRSC','TSSC')}
    for v in sizes.values():v['EIP170_headroom']=24576-v['runtime_bytes']
    status='BLOCKED_EIP170' if any(v['EIP170_headroom']<0 for v in sizes.values()) else 'COMPILER_FEASIBLE_NOT_RUNTIME_VERIFIED'
    report={'status':status,'sizes':sizes,'profile':'solc0.8.30/viaIR/runs200/Shanghai','scope':'isolated full-protocol candidate, not deployed; all production functions retained','signing_change':'BATCH_REPORT_V1 binds task/attempt/epoch/dimensions/algorithm, publisher, salted transformed commitment and ciphertext commitment; aggregate reference assigned once after signing','limitations':['Candidate requires comparison broker digest adaptation; original frozen broker cannot verify this domain.','Runtime and workflow not verified; compilation alone is not protocol correctness.']}
    (out/'candidate_feasibility.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
if __name__=='__main__':prepare()
