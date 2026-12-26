"""Obtain release evidence through normal HTTPS or a local asset directory."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import urllib.request

ROOT=Path(__file__).resolve().parents[1]

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def fetch(repo=None,asset_dir=None):
    manifest=json.loads((ROOT/'data/assets.json').read_text())
    repo=repo or os.environ.get('HDVS_GITHUB_REPOSITORY')
    if repo and not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo):
        raise ValueError('Repository must be OWNER/REPOSITORY')
    available=[]
    for entry in manifest['assets']:
        target=ROOT/entry['destination'];target.resolve().relative_to(ROOT)
        if target.exists() and sha(target)==entry['sha256']:
            available.append(entry['name']);continue
        local=Path(asset_dir)/entry['name'] if asset_dir else ROOT/'release_assets'/entry['name']
        target.parent.mkdir(parents=True,exist_ok=True)
        temp=target.with_suffix('.download')
        try:
            if local.is_file():shutil.copyfile(local,temp)
            elif repo:
                url=f"https://github.com/{repo}/releases/download/{manifest['tag']}/{entry['name']}"
                with urllib.request.urlopen(url,timeout=120) as source,temp.open('wb') as out:
                    shutil.copyfileobj(source,out)
            else:
                raise FileNotFoundError('Evidence asset missing. Run python reproduce.py fetch --repo OWNER/REPOSITORY, or --asset-dir DIRECTORY containing the release assets.')
            if temp.stat().st_size!=entry['bytes'] or sha(temp)!=entry['sha256']:
                raise ValueError('Release asset checksum/size mismatch: '+entry['name'])
            temp.replace(target);available.append(entry['name'])
        finally:
            if temp.exists():temp.unlink()
    return {'status':'PASS','verified_assets':available}
