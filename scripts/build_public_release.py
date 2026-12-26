"""Build local source manifests and release assets. Never publishes anything."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
ARCHIVED=set(json.loads((ROOT/'data/original/index.json').read_text())['files'])
PINNED=set(json.loads((ROOT/'config/retained_runtime_files.json').read_text())['files'])
SKIP={'.git','.preparation','local_only','release_assets','verification_work','outputs','tools','node_modules','__pycache__','.pytest_cache','target'}
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def included(p):
    rel=p.relative_to(ROOT);parts=rel.parts
    if rel.as_posix() in ARCHIVED and rel.as_posix() not in PINNED:return False
    if any(v in SKIP or v.startswith('.venv') for v in parts):return False
    if p.name=='sitecustomize.py':return False
    if p.suffix in {'.pyc','.sqlite','.log','.xlsx'} or '.sqlite-' in p.name:return False
    if rel.as_posix() in ['data/original/evidence.zip','data/verification_fresh_checks.zip','data/public_checks.zip']:return False
    if parts[:2]==('results','publication_final') and len(parts)>2 and parts[2] in {'Data','Figures','Tables','Notes'}:return False
    if parts[:2]==('results','formal') and p.suffix not in {'.py','.sol'}:return False
    return True
def dump(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf8')
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',action='store_true',help='Also refresh the optional local complete ZIP; it is not a public release asset')
    args=parser.parse_args()
    out=ROOT/'release_assets';out.mkdir(exist_ok=True)
    assets=json.loads((ROOT/'data/assets.json').read_text())
    for v in assets['assets']:
        p=out/v['name'];assert p.stat().st_size==v['bytes'] and sha(p)==v['sha256']
    inventory=[p for p in ROOT.rglob('*') if p.is_file() and included(p)]
    # These manifests describe other files and exclude themselves to avoid circular hashes.
    self_names={'documentation/public_source_manifest.json','documentation/repository_size.json'}
    files=[p for p in inventory if p.relative_to(ROOT).as_posix() not in self_names]
    sizes=sorted(((p.stat().st_size,p.relative_to(ROOT).as_posix()) for p in inventory),reverse=True)
    assert all(n<50*1024**2 for n,_ in sizes),'Source tree contains a file above GitHub warning size'
    dump(ROOT/'documentation/repository_size.json',{'source_files':len(inventory),'source_bytes':sum(n for n,_ in sizes),'largest_files':[{'bytes':n,'path':s} for n,s in sizes[:15]],'git_file_limit_bytes':100*1024**2,'warning_bytes':50*1024**2,'all_source_files_below_warning':True,'release_assets_below_2_GiB':all(v['bytes']<2*1024**3 for v in assets['assets'])})
    dump(ROOT/'documentation/public_source_manifest.json',{p.relative_to(ROOT).as_posix():{'sha256':sha(p),'bytes':p.stat().st_size} for p in sorted(files)})
    files=sorted(p for p in ROOT.rglob('*') if p.is_file() and included(p))
    target=out/'HDVS_BMCS_GitHub_v1.0.0.zip'
    if args.bundle:
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for p in files:z.write(p,'HDVS_BMCS_GitHub/'+p.relative_to(ROOT).as_posix())
            for v in assets['assets']:z.write(out/v['name'],'HDVS_BMCS_GitHub/release_assets/'+v['name'])
        with zipfile.ZipFile(target) as z:assert z.testzip() is None
    listing=[{'name':v['name'],'bytes':v['bytes'],'sha256':v['sha256']} for v in assets['assets']]
    assert all(v['bytes']<2*1024**3 for v in listing)
    (out/'SHA256SUMS').write_text(''.join(v['sha256']+'  '+v['name']+'\n' for v in listing),encoding='ascii')
    optional=None
    if target.exists():
        optional={'name':target.name,'bytes':target.stat().st_size,'sha256':sha(target),'publish':False,'refreshed_this_run':args.bundle}
        (out/'LOCAL_SHA256SUMS').write_text(optional['sha256']+'  '+target.name+'\n',encoding='ascii')
    dump(out/'release_summary.json',{'status':'PREPARED_NOT_PUBLISHED','tag':'v1.0.0','source_files':len(files),'source_bytes':sum(p.stat().st_size for p in files),'assets':listing,'optional_local_bundle':optional})
    print(json.dumps({'status':'PASS','source_files':len(files),'source_bytes':sum(p.stat().st_size for p in files),'assets':listing},indent=2))
if __name__=='__main__':main()
