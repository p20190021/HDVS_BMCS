"""Restore retained fresh checks for inspection without mixing historical statistics."""
import argparse,hashlib,json
from pathlib import Path
import zipfile
ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--collection',choices=['preceding','public'],default='preceding');args=parser.parse_args()
    public=args.collection=='public'
    out=ROOT/('outputs/retained-public-packaging' if public else 'outputs/retained-fresh');out.mkdir(parents=True,exist_ok=True)
    index=json.loads((ROOT/('data/public_checks_index.json' if public else 'data/verification_fresh_index.json')).read_text())['files']
    with zipfile.ZipFile(ROOT/('data/public_checks.zip' if public else 'data/verification_fresh_checks.zip')) as z:
        for n,v in index.items():
            p=out/n;p.resolve().relative_to(out)
            b=z.read('objects/'+v['sha256']);assert hashlib.sha256(b).hexdigest()==v['sha256']
            p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
    print(json.dumps({'status':'PASS','files':len(index),'destination':str(out.relative_to(ROOT))}))
if __name__=='__main__':main()
