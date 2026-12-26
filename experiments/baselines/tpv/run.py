"""Independent TPV controls: python -m experiments.baselines.tpv.run --path V|D."""
import argparse,json,sys,time
from concurrent.futures import ThreadPoolExecutor,Future
from contextlib import nullcontext
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'src'))
from eth_utils import keccak
from crypto.codec import Signer,abi,canonical_decode,verify_digest
from crypto.nonce import NonceStore
from protocol.deployment import actor_wallets
from protocol.integrated import synthetic_cohort
from protocol.storage import IPFSStorage,retrieve
from protocol.evidence_workflow import generate_report,consume_epoch
from protocol.key_setup import task_snapshot
from experiments.baselines.shared.runtime import Chain,compile_contracts,unpack,json_default
from experiments.baselines.shared.fixture import registered_worker,form_common,advance
from experiments.baselines.shared.reference import assert_outputs
from .messages import configuration,aad,seal,open_payload,MATRIX,ASSESSED,result_digest

def make_context(chain,c,path,pubs,subs,m,n,e,cohort,sigma=1,smt=5000,mtv=6666):
    return {'path':path,'publishers':tuple(pubs),'requesters':tuple(subs),'m':m,'n':n,'sigma':sigma,'smt':smt,'mtv':mtv,'chain':chain.w3.eth.chain_id,'contract':c.address,'version':c.functions.version().call(),'epoch':e,'configuration':bytes(c.functions.configuration().call()),'cohort':cohort,'frozen':bytes(c.functions.frozen(e).call())}

def authenticate(chain,c,worker,context,reply,checks):
    e=context['epoch'];output=reply['output'];flags=reply['flags'];sig=reply['signature']
    verify_digest(result_digest(context['chain'],c.address,context['version'],e,context['frozen'],output,flags),sig,worker.address)
    if checks:
        bad=bytearray(output)
        pos=next(i for i in range(0,len(output),2) if output[i]>>6==1)
        score=int.from_bytes(output[pos:pos+2],'big')&16383;bad[pos:pos+2]=(16384+(score-1 if score else 1)).to_bytes(2,'big')
        chain.send(c.functions.recordResult(e,bytes(bad),flags,sig),label='reject_modified_output',success=False)
        wrong=Signer().sign_digest(result_digest(context['chain'],c.address,context['version'],e,context['frozen'],output,flags))
        chain.send(c.functions.recordResult(e,output,flags,wrong),label='reject_unauthorized_signer',success=False)
        chain.send(c.functions.recordResult(e+1,output,flags,sig),label='reject_wrong_epoch',success=False)
    chain.send(c.functions.recordResult(e,output,flags,sig),label='TPV_primary_terminal_result')
    assert bytes(c.functions.results(e).call())==output and bytes(c.functions.invalidity(e).call())==flags
    if checks:chain.send(c.functions.recordResult(e,output,flags,sig),label='reject_result_replay',success=False)

def run_v(chain,art,storage,ne=2,checks=True,m=5,n=10,originals=None,sigma=1,smt=5000,mtv=6666,np=6,cohorts=None):
    records=getattr(chain,'records',None)
    def scope(**kw):return records.context(**kw) if records else nullcontext()
    def mark(event,e,actor=None):
        if records:records.emit('milestone',operation=event,epoch=e,actor=actor)
    b,worker=registered_worker(chain);signers=[Signer() for _ in range(np+1)];outputs=[];milestones=[];worker_events=[]
    try:
        with actor_wallets(chain.w3,signers):
            for s in signers:chain.send(Funding(chain.w3,s.address),value=10**17,label='fixture_wallet_funding')
            task,cfg,setup,actors=form_common(chain,b,worker,storage,signers,m,n,ne,sigma,smt,mtv)
            config=configuration('TPV-V',setup.publishers,setup.subscribers,m,n,sigma,smt,mtv)
            c=chain.deploy(art['TPVResult'],b.address,chain.owner,config,np,m)
            nonces=NonceStore.create(chain.output/'private_nonce_journal.sqlite');handles={}
            try:
                for e,epoch in enumerate(cfg[-1]):
                    raw=cohorts[e] if cohorts is not None else (originals if originals is not None else synthetic_cohort(np,m,n));ready=time.perf_counter();mark('cohort_ready',e);advance(chain.w3,epoch[1]);batch=[]
                    for i,p in enumerate(setup.publishers):
                        signer=next(s for s in signers if s.address==p)
                        with scope(epoch=e,role='publisher',actor=p,stage='publisher_evidence'):header,evidence=generate_report(actors[p],setup,epoch,raw[i],signer,storage,nonces,handles)
                        batch.append(evidence.submission(header))
                    mark('evidence_published',e)
                    chain.send(task.functions.submitBatchData(1,e,batch),label='common_fixture_evidence_commit')
                    advance(chain.w3,epoch[2]);worker.relay_task_context(task_snapshot(chain.w3,b.address,task.address,e))
                    mark('evidence_frozen',e)
                    cohort=keccak(abi(['bytes32[]'],[[row[1][0] for row in batch]]));chain.send(c.functions.freezeEpoch(e,cohort),label='TPV_common_evidence_freeze')
                    ctx=make_context(chain,c,'TPV-V',setup.publishers,setup.subscribers,m,n,e,cohort,sigma,smt,mtv)
                    assessment=Future();actor=setup.subscribers[0]
                    def recover_consume():
                        with scope(epoch=e,role='subscriber',actor=actor,stage='recovery'):
                            started=time.perf_counter();mark('recovery_started',e,actor)
                            ok,recovered=consume_epoch(actors[actor],chain.w3,b.address,task.address,e,storage)
                            if not ok['ok']:raise ValueError('authorized originals unavailable')
                            recovered_at=time.perf_counter();mark('original_recovered',e,actor)
                            quality=assessment.result(timeout=90)
                            checksum=sum(sum(row)*quality['scores'][i][x] for i,matrix in enumerate(recovered) for x,row in enumerate(matrix) if quality['acceptance'][i][x])
                            used=time.perf_counter();mark('application_consumed',e,actor)
                            assert tuple(recovered)==tuple(tuple(tuple(row) for row in matrix) for matrix in raw)
                            return started,recovered_at,used,checksum
                    validation_start=time.perf_counter()
                    with ThreadPoolExecutor(max_workers=1) as recipients:
                        recovery=recipients.submit(recover_consume)
                        mark('primary_evaluation_started',e)
                        reply=worker.call('primary',context=ctx,task=task.address,endpoint=storage.endpoint.removesuffix('/api/v0/'))
                        verify_digest(result_digest(ctx['chain'],c.address,ctx['version'],e,ctx['frozen'],reply['output'],reply['flags']),reply['signature'],worker.address)
                        mark('primary_assessment_ready',e);assessment.set_result(unpack(reply['output'],np,m))
                        authenticate(chain,c,worker,ctx,reply,checks and e==0);validation_end=time.perf_counter();mark('terminal_result',e)
                        started,recovered_at,use,checksum=recovery.result()
                    ref=assert_outputs(unpack(reply['output'],np,m),raw,sigma,smt,mtv)
                    milestones.append({'epoch':e,'ready':ready,'recovery_started':started,'original_recovered':recovered_at,'assessment_ready':reply['assessment_ready'],'original_recovered_and_used':use,'checksum':checksum,'L_all_seconds':use-ready,'active_validation_seconds':validation_end-validation_start,'logical_fixture_advances_excluded_from_formal_timing':True})
                    repeated=worker.call('primary',context=ctx,task=task.address,endpoint=storage.endpoint.removesuffix('/api/v0/'));assert repeated==reply
                    outputs.append({'epoch':e,'output':unpack(reply['output'],np,m),'independent_reference':ref});worker_events.append({'epoch':e,'events':reply['events'],'ipfs':reply['ipfs']})
                status=worker.call('status');assert status['validation_runs']==ne and not worker.call('status')['completed']
            finally:nonces.close() if hasattr(nonces,'close') else None
        return {'architecture':'TPV','path':'TPV-V','status':'PASS','contract':c.address,'epochs':ne,'outputs':outputs,'milestones':milestones,'worker':status,'worker_events':worker_events,'ipfs':storage.events,'fixture_scope':'HDVS common evidence setup only, no claim or verification; excluded from TPV validation scope','concurrency':'one recipient thread independent of the primary worker/control path; use requires both readiness events, no receipt gate','logical_wait':'fixture clock advancement; these readiness observations are not formal latency results'}
    finally:worker.close()

class Funding:
    def __init__(self,w3,to):self.w3=w3;self.to=to
    def transact(self,args):return self.w3.eth.send_transaction({**args,'to':self.to,'gas':21000})

def run_d(chain,art,storage,ns=1,checks=True,originals=None):
    records=getattr(chain,'records',None)
    def scope(**kw):return records.context(**kw) if records else nullcontext()
    def mark(event,actor=None):
        if records:records.emit('milestone',operation=event,epoch=0,actor=actor)
    b,worker=registered_worker(chain);pubsigners=[Signer() for _ in range(6)];pubs=tuple(s.address for s in pubsigners);subs=tuple(Signer().address for _ in range(ns));m=5;n=10;events=[]
    try:
        provision=worker.call('provision_delivery',publishers=pubs,requesters=subs)
        assert len(set(provision['publisher_keys'].values())|set(provision['requester_keys'].values()))==6+ns
        config=configuration('TPV-D',pubs,subs,m,n,1,5000,6666);c=chain.deploy(art['TPVResult'],b.address,chain.owner,config,6,m)
        raw=originals if originals is not None else synthetic_cohort(6,m,n);ready=time.perf_counter();mark('cohort_ready');ingress=[]
        for p,matrix,signer in zip(pubs,raw,pubsigners):
            with scope(epoch=0,role='publisher',actor=p,stage='ingress'):
                ctx=aad(c.address,0,config,p,worker.address,'ingress');blob=seal(provision['publisher_keys'][p],abi(MATRIX,[matrix]),ctx,events,'publisher')
                ingress.append({'reference':storage.put(blob),'signature':signer.sign_digest(keccak(ctx+blob)),'bytes':len(blob)})
        mark('evidence_published')
        cohort=keccak(abi(['bytes[]'],[[r['reference'] for r in ingress]]));chain.send(c.functions.freezeEpoch(0,cohort),label='TPV_D_ingress_freeze')
        mark('evidence_frozen');context=make_context(chain,c,'TPV-D',pubs,subs,m,n,0,cohort);reply=worker.call('primary',context=context,ingress=ingress,endpoint=storage.endpoint.removesuffix('/api/v0/'),defer_delivery=True);events.extend(reply['events']);mark('primary_assessment_ready')
        uses=[];delivered=[];cross=False;egress=[]
        def requester(s,packet):
            local_events=[];local_delivered=[];checksum=0
            with scope(epoch=0,role='subscriber',actor=s,stage='egress'):
                mark('recovery_started',s)
                for record in packet['egress']:
                    p=record['publisher'];blob=retrieve(storage,record['reference']);ctx=aad(c.address,0,config,p,s,'egress')
                    body=open_payload(provision['requester_keys'][s],blob,ctx,local_events,'requester');matrix,A,S=canonical_decode(ASSESSED,body)
                    checksum+=sum(sum(row)*S[x] for x,row in enumerate(matrix) if A[x])
                    local_delivered.append({'publisher':p,'requester':s,'reference':record['reference'],'bytes':len(blob)})
                    i=pubs.index(p);assert matrix==tuple(tuple(row) for row in raw[i])
                    quality=unpack(reply['output'],6,m);assert list(A)==quality['acceptance'][i] and list(S)==quality['scores'][i]
                mark('original_recovered',s);used=time.perf_counter();mark('application_consumed',s)
                return {'requester':s,'used_at':used,'checksum':checksum},local_events,local_delivered
        with ThreadPoolExecutor(max_workers=ns) as recipients:
            futures=[]
            for s in subs:
                packet=worker.call('deliver_recipient',contract=c.address,e=0,recipient=s,endpoint=storage.endpoint.removesuffix('/api/v0/'))
                events.extend(packet['events']);reply['ipfs'].extend(packet['ipfs']);egress.extend(packet['egress'])
                futures.append(recipients.submit(requester,s,packet))
            authenticate(chain,c,worker,context,reply,checks)
            for f in futures:
                use,local_events,local_delivered=f.result();uses.append(use);events.extend(local_events);delivered.extend(local_delivered)
        reply['egress']=egress;mark('terminal_result');parity=assert_outputs(unpack(reply['output'],6,m),raw)
        if checks and ns==2:
            record=egress[0];blob=retrieve(storage,record['reference']);p=record['publisher']
            try:open_payload(provision['requester_keys'][subs[1]],blob,aad(c.address,0,config,p,subs[1],'egress'),[],'negative_cross_recipient')
            except ValueError:cross=True
            else:raise AssertionError('cross-recipient decryption')
        assert worker.call('status')['validation_runs']==1 and len({r['reference'] for r in reply['egress']})==6*ns
        return {'architecture':'TPV','path':'TPV-D','status':'PASS','NS':ns,'contract':c.address,'independent_reference':parity,'ready':ready,'assessment_ready':reply['assessment_ready'],'uses':uses,'L_all_seconds':max(x['used_at'] for x in uses)-ready,'operations':events,'ingress':ingress,'egress':delivered,'unique_ingress_count':len({r['reference'] for r in ingress}),'unique_egress_count':len({r['reference'] for r in delivered}),'ingress_bytes':sum(r['bytes'] for r in ingress),'egress_bytes':sum(r['bytes'] for r in delivered),'worker_ipfs':reply['ipfs'],'ipfs':storage.events,'cross_recipient_rejected':cross if ns==2 else 'N/A','key_provisioning':'independent pre-established AES256 keys; excluded from post-collection timing','concurrency':f'{ns} recipient threads; each starts after own payload publication, independent of later recipient encryption and result receipt','scope':'post-collection delivery plus separate result receipt, no full lifecycle/settlement'}
    finally:worker.close()

def main():
    config=json.loads((ROOT/'experiments/baselines/config.json').read_text());p=argparse.ArgumentParser();p.add_argument('--path',choices=['V','D'],required=True);p.add_argument('--output');p.add_argument('--rpc',default=config['rpc']);p.add_argument('--ipfs',default=config['ipfs']);p.add_argument('--epochs',type=int,default=2);p.add_argument('--requesters',type=int,default=1);p.add_argument('--publishers',type=int,default=6);p.add_argument('--rows',type=int,default=5);p.add_argument('--columns',type=int,default=10);args=p.parse_args();out=Path(args.output or config['tpv-'+args.path.lower()]['output']);chain=Chain(args.rpc,out);storage=IPFSStorage(args.ipfs)
    try:
        artifacts=compile_contracts(out/'compiler');result=run_v(chain,artifacts,storage,args.epochs,m=args.rows,n=args.columns,np=args.publishers) if args.path=='V' else run_d(chain,artifacts,storage,args.requesters);result['node']=storage.node_info()
    except Exception as exc:(out/'completion.json').write_text(json.dumps({'status':'FAIL','error':type(exc).__name__+': '+str(exc)}));raise
    (out/'execution.json').write_text(json.dumps(result,indent=2,default=json_default));print('TPV-'+args.path,'PASS',len(chain.transactions),'recorded transactions')
if __name__=='__main__':main()
