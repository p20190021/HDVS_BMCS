"""Check retained measurements and released source snapshots without extracting secrets or caches."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def audit():
    index=json.loads((ROOT/'data/original/index.json').read_text())['files']
    archive=ROOT/'data/original/evidence.zip'
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    expected=(ROOT/'data/original/evidence.sha256').read_text().split()[0]
    assert digest==expected,'Evidence archive differs from preparation checksum'
    cached=ROOT/'outputs/evidence_integrity.json'
    if cached.exists():
        value=json.loads(cached.read_text())
        if value.get('archive_sha256')==digest and value.get('status')=='PASS':return value
    snapshots={};identities=[]
    with zipfile.ZipFile(archive) as z:
        expected_blobs={v['sha256'] for v in index.values()}
        assert set(z.namelist())=={'objects/'+v for v in expected_blobs}
        for n in z.namelist():
            data=z.read(n);assert hashlib.sha256(data).hexdigest()==n.split('/')[1],n
        for name,info in index.items():
            if not name.endswith('/identity.json') or '/phase4_7-v0.9/' not in name:continue
            m=json.loads(z.read('objects/'+info['sha256']));source=m['source']
            assert source['sha256']==hashlib.sha256(json.dumps(source['files'],sort_keys=True).encode()).hexdigest()
            snapshot=index[str(Path(name).with_name('source_snapshot.zip')).replace('\\','/')]['sha256']
            pair=(snapshot,source['sha256'])
            if pair not in snapshots:
                with zipfile.ZipFile(io.BytesIO(z.read('objects/'+snapshot))) as s:
                    for p,h in source['files'].items():assert hashlib.sha256(s.read(p)).hexdigest()==h,(name,p)
                snapshots[pair]=True
            identities.append(m)
    result={'status':'PASS','archive_sha256':digest,'retained_paths':len(index),'unique_blobs':len(expected_blobs),'identities_checked':len(identities),'distinct_snapshot_source_pairs_checked':len(snapshots),'formal_identities':sum(m.get('observation_class')=='FORMAL' for m in identities),'warmup_identities':sum(m.get('trial_kind')=='WARMUP' for m in identities)}
    cached.parent.mkdir(exist_ok=True);cached.write_text(json.dumps(result,indent=2)+'\n')
    return result
