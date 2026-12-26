"""Execute one local finalized lifecycle through existing application functions."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'src'))
from web3 import Web3
from protocol.integrated import run_task
from protocol.storage import IPFSStorage
from protocol.deployment import EXECUTION_PROFILE

def main():
    p=argparse.ArgumentParser();p.add_argument('--local-development',action='store_true',required=True);p.add_argument('--simulation',action='store_true',required=True)
    p.add_argument('--rpc',default=EXECUTION_PROFILE['rpc_url']);p.add_argument('--ipfs-api',default='http://127.0.0.1:15001');p.add_argument('--output',required=True)
    p.add_argument('--nrp',type=int,default=6);p.add_argument('--subscribers',type=int,default=3);p.add_argument('--epochs',type=int,default=3);p.add_argument('--rows',type=int,default=5);p.add_argument('--columns',type=int,default=10);p.add_argument('--reservations',type=int)
    p.add_argument('--setup-fault',choices=['participant','enclave'],default='participant');p.add_argument('--scenario',choices=['matching','mismatch','setup-restart'],default='mismatch');a=p.parse_args()
    w=Web3(Web3.HTTPProvider(a.rpc));store=IPFSStorage(a.ipfs_api);node=store.node_info()
    result=run_task(w,store,a.output,a.nrp,a.subscribers,a.epochs,a.rows,a.columns,a.reservations,a.scenario,a.setup_fault)
    Path(a.output,'ipfs_node.json').write_text(json.dumps(node,indent=2))
    print(json.dumps({k:result.get(k) for k in ['status','workload','failed_operation','actual_consumptions','mandatory_verifications','adjudications','conservation_error_wei']}))
    return 0 if result['status']=='PASS' else 1
if __name__=='__main__':raise SystemExit(main())
