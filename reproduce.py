"""Portable entry point. Preserved evidence and fresh executions never share a directory."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['fetch', 'figures', 'verify', 'smoke', 'representative', 'full', 'rq1', 'rq2', 'rq3', 'rq4', 'attestation'])
    p.add_argument('--execute', action='store_true', help='For rq1..rq4, execute new trials rather than process preserved records')
    p.add_argument('--resume', action='store_true', help='Resume fresh executions, preserving all prior attempts')
    p.add_argument('--fresh-records', action='store_true', help='Process completed fresh records in the current repository copy; never restore historical evidence')
    p.add_argument('--case', action='append', help='Representative case ID (repeatable); defaults to the full representative set')
    p.add_argument('--repo', help='GitHub OWNER/REPOSITORY for v1.0.0 assets')
    p.add_argument('--asset-dir', help='Local directory containing release assets')
    args = p.parse_args()
    if args.command == 'fetch':
        from reproduction.assets import fetch
        print(json.dumps(fetch(args.repo,args.asset_dir),indent=2)); return 0
    if args.command in ['figures','verify','rq1','rq2','rq3','rq4','representative','attestation'] and not args.fresh_records:
        from reproduction.assets import fetch
        fetch(args.repo,args.asset_dir)
    os.chdir(ROOT)
    from reproduction import pipeline
    if args.command == 'verify':
        result = pipeline.verify()
    elif args.command == 'smoke':
        from reproduction.services import local_services
        with local_services(): result = pipeline.smoke()
    elif args.command == 'attestation':
        result = pipeline.attestation()
    elif args.command == 'representative':
        from reproduction.representative import run
        from reproduction.services import local_services
        with local_services(): result=run(args.case)
    elif args.command == 'full' or args.execute:
        from reproduction.services import local_services
        with local_services(): result = pipeline.execute(None if args.command == 'full' else int(args.command[-1]), args.resume)
    else:
        result = pipeline.figures(None if args.command == 'figures' else int(args.command[-1]), preserved=not args.fresh_records)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get('status') in ['PASS', 'PASS_WITH_CONDITIONS'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
