"""Representative execution and raw-to-CSV/figure verification, separate from publication data."""
import collections
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from .pipeline import ROOT, dump, load, jl

CASES=['RQ1.3-gdh-c3-HDVS-i0','RQ1.3-financial-E2-c1-HDVS-i0',
       'RQ2.1-GDH-c0-HDVS-i0','RQ2.2-evidence-c0-HDVS-i0',
       'RQ3-adjudication-HDVS-c2-HDVS-i0','RQ4-scalability-c5-HDVS-i0']

def run(cases=None):
    from .runtime import configure_rpc_timeout
    configure_rpc_timeout()
    from experiments.readiness import campaign
    out=ROOT/'outputs/representative';out.mkdir(parents=True,exist_ok=True)
    catalog=campaign.load();events=[]
    for tid in (cases or CASES):
        prior=ROOT/'outputs/fresh-workspace/results/formal/phase4_7-v0.9/HDVS_BMCS/HDVS'/tid/'complete.json'
        own=out/'raw/HDVS_BMCS/HDVS'/tid/'complete.json'
        if own.exists():prior=own
        if prior.exists():
            complete=load(prior);attempt=prior.parent/complete['successful_attempt']
            assert load(attempt/'status.json')['status']=='SUCCESS'
            assert load(attempt/'identity.json')['source']['sha256']==complete['source_sha256']
            events.append({'trial_id':tid,'status':'PASS','reused_successful_fresh_run':prior.parent.relative_to(ROOT).as_posix()})
            dump(out/'execution.json',events);continue
        row=copy.deepcopy(next(r for r in catalog['trials'] if r['trial_id']==tid))
        row['observation_class']='REPRODUCTION_CHECK';row['trial_kind']='REPRESENTATIVE'
        try:
            campaign.dispatch(row,out/'raw');event={'trial_id':tid,'status':'PASS'}
        except Exception as e:
            event={'trial_id':tid,'status':'FAIL','error':str(e),'error_type':type(e).__name__}
        events.append(event);dump(out/'execution.json',events);print(json.dumps(event),flush=True)
        if event['status']=='FAIL':return {'status':'INCOMPLETE','events':events,'records':'outputs/representative/raw'}
    comparison=ROOT/'outputs/comparison-smoke.json'
    if not comparison.exists() or not (ROOT/load(comparison)['records']).exists() or any(v['status']!='PASS' for v in load(comparison).get('results',{}).values()):
        subprocess.run([sys.executable,'-B','scripts/smoke_comparisons.py'],cwd=ROOT,check=True)
    return process()

def signature_abis():
    from eth_utils.abi import function_abi_to_4byte_selector
    found={};constructors={}
    paths=list((ROOT/'build/contracts').glob('*.json'))
    paths+=list((ROOT/'archive/implementations/pre_phase4_6C/build/contracts').glob('*.json'))
    smoke=ROOT/'outputs/comparison-smoke.json'
    if smoke.exists():paths+=list((ROOT/load(smoke)['records']).rglob('compiler_output.json'))
    for path in paths:
        value=load(path)
        artifacts=[(path.stem,value)] if 'abi' in value else [(name,v) for units in value.get('contracts',{}).values() for name,v in units.items() if 'abi' in v]
        for name,artifact in artifacts:
            abi=artifact['abi']
            for f in abi:
                if f.get('type')=='function':found['0x'+function_abi_to_4byte_selector(f).hex()]=f
                elif f.get('type')=='constructor':
                    code=artifact.get('evm',{}).get('bytecode',{}).get('object') or artifact.get('bytecode','')
                    try:prefix=bytes.fromhex(code.removeprefix('0x'))
                    except (ValueError,AttributeError):continue
                    if prefix:constructors[prefix]=(name,f)
    found['__constructors__']=constructors
    return found

def receipt_metrics(records,abis):
    from eth_abi import decode
    def typ(p):return '('+','.join(typ(x) for x in p['components'])+')'+p['type'][5:] if p['type'].startswith('tuple') else p['type']
    def count(value):
        if isinstance(value,bytes):return int(len(value)==65 and value[-1]==28)
        if isinstance(value,(list,tuple)):return sum(count(v) for v in value)
        return 0
    groups=collections.defaultdict(lambda:dict(transactions=0,gas=0,calldata_bytes=0,intrinsic_gas=0,signature_v28=0))
    seen=set()
    for item in records:
        receipt=item['receipt'];tx=item.get('transaction',item.get('transaction_record'))
        h=receipt['transactionHash'].removeprefix('0x')
        if h in seen:continue
        seen.add(h);data=bytes.fromhex(tx['input'].removeprefix('0x'))
        creation=not tx.get('to');label='DEPLOY' if creation else 'TRANSFER' if not data else '0x'+data[:4].hex()
        g=groups[label];g['transactions']+=1;g['gas']+=receipt['gasUsed'];g['calldata_bytes']+=len(data)
        g['intrinsic_gas']+=(53000+2*((len(data)+31)//32) if creation else 21000)+4*data.count(0)+16*(len(data)-data.count(0))
        if label in abis:g['signature_v28']+=count(decode([typ(p) for p in abis[label]['inputs']],data[4:]))
        if creation:
            matches=[(prefix,entry) for prefix,entry in abis.get('__constructors__',{}).items() if data.startswith(prefix)]
            assert len(matches)<=1,'Ambiguous creation bytecode prefix'
            if matches:
                prefix,(name,ctor)=matches[0]
                values=decode([typ(p) for p in ctor['inputs']],data[len(prefix):])
                g['signature_v28']+=count(values)
                if name=='TPVDelivery':
                    # The base constructor verifies recipient zero's two proofs;
                    # the derived constructor verifies them again in its loop.
                    params=dict(zip((p['name'] for p in ctor['inputs']),values))
                    g['signature_v28']+=count(params['rp'][0])+count(params['ep'][0])
    return dict(groups)

def process():
    out=ROOT/'outputs/representative';out.mkdir(parents=True,exist_ok=True)
    index=load(ROOT/'data/original/index.json')['files'];catalog=load(ROOT/'results/manifests/phase4_7/campaign_catalog.json')
    rows=[];checks=[];folders=[];abis=signature_abis()
    # Reuse completed verification operations; do not rerun successful configurations.
    for base in [ROOT/'outputs/fresh-workspace/results/formal/phase4_7-v0.9',out/'raw']:
        for marker in base.rglob('complete.json'):
            c=load(marker);p=marker.parent/c['successful_attempt']
            if c['trial_id'] in CASES or c['trial_id'] in ['RQ1.1-seeded-c0-HDVS-M-i0','RQ1.1-boundaries-c0-HDVS-M-i0']:
                folders.append((c['trial_id'],p))
    smoke=ROOT/'outputs/comparison-smoke.json'
    if smoke.exists():
        base=ROOT/load(smoke)['records']
        for marker in base.rglob('complete.json'):
            c=load(marker);p=marker.parent/c['successful_attempt'];m=load(p/'identity.json')
            candidates=[r for r in catalog['trials'] if r['experiment_id']==m['experiment_id'] and r['architecture']==m['experimental_path'] and r['dataset_seed']==m['dataset_seed']]
            assert len(candidates)==1
            folders.append((candidates[0]['trial_id'],p))
    with zipfile.ZipFile(ROOT/'data/original/evidence.zip') as archive:
        def archived(name):
            record=index.get(name)
            return archive.read('objects/'+record['sha256']) if record else None
        for tid,p in dict(folders).items():
            m=load(p/'identity.json');path=m['experimental_path'];arch='HDVS_BMCS' if path.startswith('HDVS') else path
            old=f'results/formal/phase4_7-v0.9/{arch}/{path}/{tid}'
            c=json.loads(archived(old+'/complete.json'));old+='/'+c['successful_attempt']
            fresh=jl(p/'receipts.jsonl');prior=[json.loads(v) for v in archived(old+'/receipts.jsonl').decode().splitlines()]
            a,b=receipt_metrics(prior,abis),receipt_metrics(fresh,abis)
            count_agreement=set(a)==set(b) and all(a[k]['transactions']==b[k]['transactions'] for k in a)
            size_agreement=set(a)==set(b) and all(a[k]['calldata_bytes']==b[k]['calldata_bytes'] for k in a)
            for operation in sorted(set(a)|set(b)):
                x,y=a.get(operation,{}),b.get(operation,{})
                delta=y.get('gas',0)-x.get('gas',0);intrinsic=y.get('intrinsic_gas',0)-x.get('intrinsic_gas',0)
                rows.append(dict(trial_id=tid,path=path,operation=operation,archived_transactions=x.get('transactions',0),fresh_transactions=y.get('transactions',0),archived_calldata_bytes=x.get('calldata_bytes',0),fresh_calldata_bytes=y.get('calldata_bytes',0),archived_gas=x.get('gas',0),fresh_gas=y.get('gas',0),gas_delta=delta,intrinsic_delta=intrinsic,non_intrinsic_residual=delta-intrinsic,signature_v28_delta=y.get('signature_v28',0)-x.get('signature_v28',0),raw_source=p.relative_to(ROOT).as_posix()))
            check=dict(trial_id=tid,transaction_counts_agree=count_agreement,calldata_sizes_agree=size_agreement)
            audit=p/'financial_audit.json'
            if audit.exists():
                d=load(audit);assert d['actual_credits']==d['expected_credits'] and d['actual_reputation']==d['expected_reputation'] and int(d['conservation_error_wei'])==0
                before=json.loads(archived(old+'/financial_audit.json'))
                check['financial_reference_agreement']=True
                check['published_obligations_agree']=all(d[k]==before[k] for k in ['subscriber_sensing_obligations','verification_tariffs','additional_liabilities','publisher_rewards','wrong_claim_counts'])
            data=p/'execution.json';original=archived(old+'/execution.json')
            if data.exists() and original:
                d,e=load(data),json.loads(original)
                def values(v):
                    if 'numerical_outputs' in v:return [('numerical_outputs',v['numerical_outputs'])]
                    result=[]
                    for x in v.get('outputs',[]):
                        target=x.get('output',x)
                        for k in ['acceptance','scores','flags','independent_result']:
                            if k in target:result.append((k,target[k]))
                    return result
                dv,ev=values(d),values(e)
                check['validation_outputs_agree']=dv==ev if dv or ev else None
                if d.get('setup_only'):check['group_setup_completed']=d['status']=='PASS'
                check['mandatory_verifications']=d.get('mandatory_verifications')
            scenario=p/'scenario_result.json'
            if scenario.exists():
                d=load(scenario);e=json.loads(archived(old+'/scenario_result.json'))
                check['accountability_outcomes_agree']=all(d.get(k)==e.get(k) for k in ['actual_outcome','actual_configuration','required_restarts','successful_restarts','unsupported_penalties'])
            checks.append(check)
    assert rows,'No fresh raw receipts available'
    dump(out/'decoded_gas_comparison.json',rows)
    branch_gas={}
    for operation in {r['operation'] for r in rows}:
        ratios={r['non_intrinsic_residual']/r['signature_v28_delta'] for r in rows if r['operation']==operation and r['signature_v28_delta']}
        assert len(ratios)<=1,('Gas residuals require investigation',operation,ratios)
        branch_gas[operation]=next(iter(ratios)) if ratios else 0
    for r in rows:r['unexplained_gas_delta']=r['non_intrinsic_residual']-branch_gas[r['operation']]*r['signature_v28_delta']
    dump(out/'gas_explanation.json',{'derived_execution_gas_per_additional_v28_by_selector':branch_gas,'all_residuals_explained':all(r['unexplained_gas_delta']==0 for r in rows),'source':'BRSC.signatureSigner, TPVResult.recordResult and TPVDelivery.recoverCanonical (v==27 || v==28) checks; compiler/EVM profile pinned. The inherited submit path has no observed parity-dependent execution delta.','method':'Actual receipt gas less zero/nonzero-calldata intrinsic delta; ABI-decode signature parity and compare the remaining execution branch delta by compiled entry point. Coefficients derive from paired receipts, not substituted gas values. No timings or receipt values adjusted.'})
    with (out/'transaction_comparison.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    dump(out/'checks.json',checks)
    figur=Path(os.environ['HDVS_FIGURE_PYTHON']) if os.environ.get('HDVS_FIGURE_PYTHON') else ROOT/('.venv-figures/Scripts/python.exe' if sys.platform=='win32' else '.venv-figures/bin/python')
    code="import sys;from pathlib import Path;p=Path.cwd();sys.path[:0]=[str(p),str(p/'src')];from reproduction.representative import plot;plot()"
    subprocess.run([str(figur),'-B','-c',code],cwd=ROOT,check=True)
    good=all(all(v is not False for v in c.values()) for c in checks) and all(r['unexplained_gas_delta']==0 for r in rows)
    result={'status':'PASS_WITH_CONDITIONS' if good else 'INCOMPLETE','classification':'Fresh representative verification; never pooled with publication records','trials_processed':len(checks),'operation_rows':len(rows),'gas_rows_with_non_intrinsic_residual':sum(r['non_intrinsic_residual']!=0 for r in rows),'checks':checks,'outputs':'outputs/representative','timing_policy':'No off-chain timing equality required'}
    dump(out/'verification.json',result);return result

def plot():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=ROOT/'outputs/representative'
    with (out/'transaction_comparison.csv').open() as f:data=list(csv.DictReader(f))
    groups=collections.defaultdict(lambda:[0,0])
    for r in data:
        groups[r['trial_id']][0]+=int(r['archived_gas']);groups[r['trial_id']][1]+=int(r['fresh_gas'])
    fig,ax=plt.subplots(figsize=(10,5));labels=list(groups);x=list(range(len(labels)))
    ax.bar([i-.2 for i in x],[groups[k][0]/1e6 for k in labels],width=.4,label='Archived')
    ax.bar([i+.2 for i in x],[groups[k][1]/1e6 for k in labels],width=.4,label='Fresh representative')
    ax.set_xticks(x,labels,rotation=70,ha='right',fontsize=6);ax.set_ylabel('All retained receipt gas (millions)');ax.legend();fig.tight_layout()
    for ext in ['png','pdf']:fig.savefig(out/('fresh_verification.'+ext),dpi=160)
    plt.close(fig)
    text=[r'\begin{tabular}{lrr}',r'Trial & Archived gas & Fresh gas \\',r'\hline']
    text += [k.replace('_',r'\_')+' & '+str(groups[k][0])+' & '+str(groups[k][1])+r' \\' for k in labels]
    (out/'fresh_verification.tex').write_text('\n'.join(text+[r'\end{tabular}'])+'\n',encoding='utf-8')
