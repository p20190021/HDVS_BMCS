"""Phase4.7 immutable mechanism/authority inventory; runners remain separately versioned."""
import json,hashlib,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/public_source_freeze'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def create():
    OUT.mkdir(parents=True,exist_ok=True);target=OUT/'architecture_freeze.json';assert not target.exists()
    files=[]
    for folder in ('src','contracts','experiments/baselines'):
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ('.py','.sol') and '__pycache__' not in p.parts)
    files += [ROOT/'brownie-config.yaml',ROOT/'config/execution_profile.json',ROOT/'config/public_profile.json']
    target.write_text(json.dumps({'status':'FROZEN','TSSC_runtime_bytes':24554,'compiler':'solc0.8.30/viaIR/runs200/Shanghai','files':{p.relative_to(ROOT).as_posix():sha(p) for p in files}},indent=2))

    print('Frozen',len(files),'mechanism/authority files')
def verify():
    data=json.loads((OUT/'architecture_freeze.json').read_text());changed=[p for p,h in data['files'].items() if sha(ROOT/p)!=h];assert not changed,changed
    result={'status':'PASS','unchanged_files':len(data['files']),'changed_files':changed};(OUT/'architecture_freeze_verification.json').write_text(json.dumps(result,indent=2));return result
if __name__=='__main__':create()
