"""Independent MOCV development entry: python -m experiments.baselines.mocv.run."""
import argparse,json,secrets,sys,time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from contextlib import nullcontext
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'src'))
from crypto.codec import abi
from eth_utils import keccak
from protocol.storage import IPFSStorage
from protocol.integrated import synthetic_cohort
from protocol.deployment import actor_wallets
from crypto.codec import Signer
from experiments.baselines.shared.runtime import Chain,compile_contracts,unpack,json_default
from experiments.baselines.shared.reference import assert_outputs
from .application import prepare,release,consume,validation_inputs

def execute(chain,artifacts,storage,np=6,ns=1,ne=2,m=5,n=10,originals=None,sigma=1,smt=5000,mtv=6666,checks=True,reservations=12,cohorts=None):
    if reservations<np:reservations=np
    signers=[Signer() for _ in range(reservations+ns)]
    with actor_wallets(chain.w3,signers):
        for s in signers:
            class Funding:
                def transact(self,args):return chain.w3.eth.send_transaction({**args,'to':s.address,'gas':21000})
            chain.send(Funding(),value=10**17,label='fixture_wallet_funding')
        return _execute(chain,artifacts,storage,[s.address for s in signers[:reservations]],[s.address for s in signers[reservations:]],np,ne,m,n,originals,sigma,smt,mtv,checks,cohorts)

def _execute(chain,artifacts,storage,pool,subs,np,ne,m,n,originals,sigma,smt,mtv,checks,cohorts=None):
    records=getattr(chain,'records',None)
    def scope(**kw):return records.context(**kw) if records else nullcontext()
    def mark(event,e,actor=None):
        if records:records.emit('milestone',operation=event,epoch=e,actor=actor,task=c.address)
    w3=chain.w3;pubs=pool[:np];ns=len(subs)
    c=chain.deploy(artifacts['MOCV'],pool,ne,m,n,sigma,smt,mtv,10000,np)
    for p in pool:chain.send(c.functions.registerPublisher(),p)
    for s in subs:chain.send(c.functions.subscribe(),s,ne*m*n*np*10000)
    chain.send(c.functions.activate())
    keys={(p,s):secrets.token_bytes(32) for p in pubs for s in subs};events=[];checks_log=[];outputs=[];milestones=[]
    for e in range(ne):
        raw=cohorts[e] if cohorts is not None else (originals if originals is not None else synthetic_cohort(np,m,n));ready=time.perf_counter();mark('cohort_ready',e)
        with scope(epoch=e,stage='publisher_evidence',role='publisher'):numeric,bodies=prepare(raw)
        for i,p in enumerate(pubs):
            with scope(epoch=e,stage='transformed_evidence',role='publisher',actor=p):
                ref=storage.put(abi(['int256[][]'],[numeric[i]]))
                chain.send(c.functions.submitEvidence(e,ref,keccak(abi(['int256[]'],[[v for row in numeric[i] for v in row]])),keccak(bodies[i])),p)
        frozen=time.perf_counter();mark('evidence_published',e);mark('evidence_frozen',e)
        if checks and e==0:
            chain.send(c.functions.releaseReconstruction(e,[bytes(36)]*ns),pubs[0],label='reject_prevalidation_release',success=False)
            try:release(chain,c,e,pubs[0],bodies[0],subs,keys,storage,events)
            except ValueError:checks_log.append('prevalidation_encrypt_and_release_rejected')
            else:raise AssertionError('premature release')
            try:c.functions.reconstruction(e,pubs[0],0).call({'from':subs[0]})
            except Exception:checks_log.append('prevalidation_access_rejected')
            else:raise AssertionError('premature access')
        validation_start=time.perf_counter()
        with scope(epoch=e,stage='validation',role='validator'):
            retrieved=validation_inputs(c,e,pubs,storage)
            chain.send(c.functions.validateEpoch(e,retrieved),label='MOCV_Algorithm1_terminal')
        validated=time.perf_counter();out=unpack(bytes(c.functions.results(e).call()),np,m);mark('primary_assessment_ready',e);mark('terminal_result',e)
        released={p:Event() for p in pubs}
        def recipient(j,s):
            with scope(epoch=e,stage='reconstruction',role='subscriber',actor=s):
                started=time.perf_counter();recovered=[]
                for p in pubs:
                    if not released[p].wait(120):raise RuntimeError('publisher reconstruction release incomplete')
                    recovered.append(consume(chain,c,e,p,s,j,keys[(p,s)],storage,events))
                mark('original_recovered',e,s);checksum=sum(v for matrix in recovered for row in matrix for v in row)
                used=time.perf_counter();mark('application_consumed',e,s)
                assert tuple(tuple(tuple(row) for row in matrix) for matrix in recovered)==tuple(tuple(tuple(row) for row in matrix) for matrix in raw)
                return {'recipient':s,'started_at':started,'used_at':used,'checksum':checksum}
        with ThreadPoolExecutor(max_workers=ns) as executor:
            futures=[executor.submit(recipient,j,s) for j,s in enumerate(subs)]
            for i,p in enumerate(pubs):
                with scope(epoch=e,stage='reconstruction',role='publisher',actor=p):release(chain,c,e,p,bodies[i],subs,keys,storage,events)
                released[p].set()
            uses=[f.result() for f in futures]
        reference=assert_outputs(out,raw,sigma,smt,mtv)
        if checks and e==0:
            try:c.functions.reconstruction(e,pubs[0],0).call({'from':pubs[1]})
            except Exception:checks_log.append('unauthorized_reconstruction_access_rejected')
            else:raise AssertionError('unauthorized access')
            chain.send(c.functions.validateEpoch(e,[[v for row in matrix for v in row] for matrix in numeric]),label='reject_duplicate_validation',success=False)
        outputs.append({'epoch':e,'output':out,'independent_reference':reference})
        milestones.append({'epoch':e,'ready':ready,'frozen':frozen,'validation_start':validation_start,'validated':validated,'active_validation_seconds':validated-validation_start,'uses':uses,'L_all_seconds':max(v['used_at'] for v in uses)-ready})
    expected_rewards=[]
    for i,p in enumerate(pubs):
        expected_rewards.append(ns*sum(n*10000*score//10000 for out in outputs for score in out['output']['scores'][i]))
    chain.send(c.functions.settle(),label='MOCV_settlement')
    mark('task_settlement',ne-1)
    assert [c.functions.credit(p).call() for p in pubs]==expected_rewards
    spent=sum(expected_rewards)//ns;assert all(c.functions.credit(s).call()==ne*m*n*np*10000-spent for s in subs)
    if checks:chain.send(c.functions.settle(),label='reject_duplicate_settlement',success=False)
    for who in [*pubs,*subs]:
        if c.functions.credit(who).call():chain.send(c.functions.withdraw(),who,label='MOCV_withdrawal')
    assert w3.eth.get_balance(c.address)==0
    return {'architecture':'MOCV','status':'PASS','task':c.address,'workload':{'NRP':np,'NR':len(pool),'NS':ns,'NE':ne,'m':m,'n':n},'outputs':outputs,'milestones':milestones,'cryptographic_operations':events,'checks':checks_log,'settlement_reference_rewards_wei':expected_rewards,'conservation_error_wei':0,'concurrency':f'{ns} recipient threads; per-publisher release events; independent recipient keys','unsupported_flags':'N/A','ipfs':storage.events}

def main():
    config=json.loads((ROOT/'experiments/baselines/config.json').read_text());p=argparse.ArgumentParser();p.add_argument('--output',default=config['mocv']['output']);p.add_argument('--rpc',default=config['rpc']);p.add_argument('--ipfs',default=config['ipfs']);p.add_argument('--epochs',type=int,default=2);p.add_argument('--requesters',type=int,default=1);p.add_argument('--publishers',type=int,default=6);p.add_argument('--reservations',type=int,default=12);p.add_argument('--rows',type=int,default=5);p.add_argument('--columns',type=int,default=10);args=p.parse_args()
    out=Path(args.output);chain=Chain(args.rpc,out);storage=IPFSStorage(args.ipfs);art=compile_contracts(out/'compiler')
    try:result=execute(chain,art,storage,np=args.publishers,ns=args.requesters,ne=args.epochs,m=args.rows,n=args.columns,reservations=args.reservations);result['node']=storage.node_info()
    except Exception as exc:
        (out/'completion.json').write_text(json.dumps({'status':'FAIL','error':type(exc).__name__+': '+str(exc)}));raise
    (out/'execution.json').write_text(json.dumps(result,indent=2,default=json_default));print('MOCV PASS',len(chain.transactions),'recorded transactions')
if __name__=='__main__':main()
