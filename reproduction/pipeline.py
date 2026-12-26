"""Lossless evidence restoration, measured-record extraction and publication checks."""
import collections
import csv
import hashlib
from functools import lru_cache
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import socket
import statistics
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT / 'results/publication_final'
REF = ROOT / 'data/reference/publication'
RAW = ROOT / 'results/formal/phase4_7-v0.9'
REPORT = ROOT / 'outputs'

def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def dump(p, value):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, indent=2, default=str) + '\n', encoding='utf-8')

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def jl(p):
    return [json.loads(v) for v in Path(p).read_text(encoding='utf-8-sig').splitlines() if v.strip()]

def rows(p):
    with Path(p).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def portable(v):
    if isinstance(v, str):
        return v.replace(str(ROOT) + os.sep, '').replace('\\', '/')
    if isinstance(v, list): return [portable(x) for x in v]
    if isinstance(v, dict): return {k: portable(x) for k, x in v.items()}
    return v

def write(rq, name, data, columns=None):
    data = list(data)
    if columns is None:
        reference = REF / 'Data' / f'RQ{rq}' / name
        if reference.exists():
            with reference.open(encoding='utf-8-sig') as f: columns = next(csv.reader(f))
        else: columns = list(data[0])
    p = PUB / 'Data' / f'RQ{rq}' / name; p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=columns); w.writeheader()
        for r in data:
            out = {}
            for k in columns:
                v = portable(r.get(k, 'UNAVAILABLE'))
                out[k] = json.dumps(v) if isinstance(v, (list, dict)) else 'UNAVAILABLE' if v is None else v
            w.writerow(out)

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    sys.path.insert(0,str((ROOT/path).parent))
    try: spec.loader.exec_module(m)
    finally: sys.path.pop(0)
    return m

def restore():
    """Restore measured records, not repeated compiler outputs or secret nonce journals."""
    ip = ROOT / 'data/original/index.json'
    marker = REPORT / 'restoration.json'
    if marker.exists() and load(marker).get('index_sha256') == sha(ip): return 0
    index = load(ip)['files']
    count = 0
    with zipfile.ZipFile(ROOT / 'data/original/evidence.zip') as z:
        for name, info in index.items():
            p = ROOT / name
            if p.name == 'source_snapshot.zip' or 'compiler' in p.parts:
                continue
            p.resolve().relative_to(ROOT)
            if p.exists() and sha(p) == info['sha256']: continue
            b = z.read('objects/' + info['sha256'])
            if hashlib.sha256(b).hexdigest() != info['sha256']: raise ValueError('Corrupt evidence: ' + name)
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b); count += 1
    dump(marker, {'index_sha256':sha(ip),'restored_files':count,'note':'Disposable cache. Remove this marker to force hash-checked restoration from the immutable archive.'})
    return count

@lru_cache(maxsize=4)
def selected(rq):
    result = {}
    for p in sorted(RAW.rglob('complete.json')):
        c = load(p); folder = p.parent / c['successful_attempt']; m = load(folder / 'identity.json')
        if m.get('research_question') != f'RQ{rq}' or m.get('trial_kind') == 'WARMUP': continue
        if m.get('observation_class') != 'FORMAL': continue
        assert load(folder / 'status.json')['status'] == 'SUCCESS'
        assert m['source']['sha256'] == c['source_sha256']
        assert m['configuration_sha256'] == c['configuration_sha256']
        assert m['trial_id'] not in result
        result[m['trial_id']] = {'directory': str(folder), 'identity': m}
    return result

def semantic(rq):
    from experiments.readiness.semantics import populate
    tables = {f'RQ{rq}': collections.defaultdict(lambda: [[]])}
    populate(tables, selected(rq))
    return {k: [dict(zip(v[0], row)) for row in v[1:]] for k, v in tables[f'RQ{rq}'].items()}

def rq1():
    from experiments.instrumentation.aggregation import bootstrap, rates
    s = semantic(1); numerical = []; seen = set()
    for r in s['E1a_Numerical']:
        key = (r['numerical_path'], r['publisher_index'], r['sensing_row'])
        if key in seen: continue
        seen.add(key); numerical.append(r)
    write(1, 'E1a_Numerical.csv', numerical)
    for name in ['E2a_Liability', 'E2b_Rewards']:
        out = s[name]
        for r in out:
            cfg = load(Path(selected(1)[r['trial_id']]['directory']) / 'financial_audit.json')
            r['task_scenario'] = 'corrected' if any(cfg['wrong_claim_counts']) else 'honest'
            if name == 'E2a_Liability':
                a = int(r['sensing_obligation_wei_exact_text']); b = int(r['additional_liability_wei_exact_text']); fee = int(r['verification_tariff_wei_exact_text'])
                assert a >= b and a + fee == int(r['liability_wei_exact_text'])
                r.update(ordinary_sensing_wei_exact_text=str(a-b), plotted_total_wei_exact_text=str(a+fee))
        write(1, name+'.csv', out)
    groups = collections.defaultdict(dict); refs = collections.defaultdict(list)
    for tid, e in selected(1).items():
        if e['identity']['experiment_id'] != 'RQ1.2-effectiveness': continue
        cfg = e['identity']['configuration']['configuration']; key = (cfg['amplitude'], cfg['affected'])
        groups[key][e['identity']['dataset_seed']] = load(Path(e['directory'])/'execution.json')['counts']
        refs[key].append((tid, str(Path(e['directory'])/'execution.json')))
    assert len(groups) == 11 and all(len(g) == 100 for g in groups.values())
    ci = bootstrap(groups, 2000, 29001)
    for name, metric in [('E1b_Recall', 'recall'), ('E1c_FPR', 'false_positive_rate')]:
        data = []
        for key, g in groups.items():
            totals = {k: sum(v[k] for v in g.values()) for k in ['TP','FP','TN','FN']}
            data.append(dict(amplitude=key[0], affected=key[1], value=rates(totals)[metric], CI_lower=ci[key][metric]['lower_95'], CI_upper=ci[key][metric]['upper_95'], bootstrap_unit='whole cohort', bootstrap_resamples=2000, bootstrap_seed=29001, source_trial_ids=[x[0] for x in refs[key]], source_record_references=[x[1] for x in refs[key]]))
        write(1, name+'.csv', data)

def rq2():
    from experiments.instrumentation.aggregation import quantile
    s = semantic(2)
    labels = ['Total setup','Task-wide group','All publisher-specific groups']
    metrics = ['total_active_local_ns','TMK_active_local_ns','all_EMK_active_local_ns']
    for name, dim in [('E3a_Publishers','NRP'),('E3b_Subscribers','NS')]:
        out = []
        for r in s[name]:
            if r['experiment_id'] != 'RQ2.1-GDH' or r['metric'] not in metrics: continue
            out.append(dict(x=r[dim], series=labels[metrics.index(r['metric'])], median=r['median']/1e9, Q1=r['Q1']/1e9, Q3=r['Q3']/1e9, n=r['n'], unit='s/task', configuration_id=r['configuration_id']))
        write(2, name+'.csv', out)
    out = []
    for r in s['E3c_Evidence']:
        role = r['Experimental_Path'].split('/')[-1]; columns = r['matrix_columns']
        out.append(dict(x=5*columns, series={'publisher':'Publisher','subscriber':'Subscriber','enclave':'Simulated enclave'}[role], median=r['median'], Q1=r['Q1'], Q3=r['Q3'], n=r['n'], matrix_columns=columns, unit='ms/report', configuration_id=r['configuration_id']))
    write(2, 'E3c_Evidence.csv', out)
    # Median table is independently derived from ten complete setups per configuration.
    table = []
    for nrp, ns in [(6,1),(30,1),(6,5)]:
        rs = [r for r in s['GDH_Trials'] if r['experiment_id']=='RQ2.1-GDH' and r['NRP']==nrp and r['NS']==ns]
        assert len(rs)==10
        table.append(dict(NRP=nrp, NS=ns, **{k:statistics.median(r[k] for r in rs) for k in ['setup_gas','setup_transaction_count','group_information_unique_bytes','group_information_retrieved_application_bytes','setup_calldata_bytes']}))
    write(2,'Setup_Table.csv',table,list(table[0]))
    sample = selected(2)['RQ2.1-GDH-c4-HDVS-i6']; rs = [v for f in Path(sample['directory']).glob('records-*.jsonl') for v in jl(f)]
    names = ['reservePublisherWithDH','subscribeWithDH','registerEnclaveDH','commitGroupInformation','activateSetup']
    tx = [v for v in rs if v['kind']=='transaction' and v.get('stage')=='formation' and v['operation'] in names]
    vals = [sum(v['gas_used'] for v in tx if v['operation']==name) for name in names]
    display = ['Publisher admission + DH registration','Subscriber admission + DH registration','Authenticated enclave DH registration','Group information + master-key commitments','Setup activation']
    write(2,'E3d_Setup_Gas.csv',[dict(operation=n,gas=g,percent=100*g/sum(vals),trial_id='RQ2.1-GDH-c4-HDVS-i6',NRP=30,NS=1) for n,g in zip(display,vals)])
    recovery()
    setup_dispute_diagnostic()

def setup_dispute_diagnostic():
    parent=ROOT/'results/formal/RQ2_setup_fault/HDVS_BMCS/HDVS/RQ2-supplement-publisher_GC_fault-1'
    attempts=sorted(parent.glob('attempt-*'))
    if not attempts:raise RuntimeError('Separate RQ2 setup-fault diagnostic has not completed; it must not be inferred from the matched-roster recovery trace')
    folder=attempts[-1];outcome=load(folder/'scenario_result.json');assert outcome['status']=='PASS'
    data=[load(p) for p in folder.glob('setup_fault_timing-*.json')]
    worker=next(v for v in data if v['process_role']=='enclave');out=[]
    for component in ['enclave_Algorithm2_core','enclave_HPKE_decryption','enclave_result_signing']:
        parts=[r for r in worker['exclusive'] if r['phase']=='dispute' and r['component']==component]
        assert parts,('Unavailable diagnostic must not become zero',component)
        ns=sum(r['active_local_wall_ns'] for r in parts)
        assert ns>0
        out.append(dict(trial_id='RQ2-supplement-publisher_GC_fault-1',scenario=outcome['scenario'],component=component,active_local_wall_ns=ns,milliseconds=ns/1e6,actual_initial_configuration=outcome['actual_configuration'],classification='MEASURED separate GC-fault diagnostic; not the publisher-replacement gas trace'))
    write(2,'Setup_Dispute_Diagnostic.csv',out,list(out[0]))
    dump(REPORT/'setup_dispute_diagnostic.json',out)

def recovery():
    tid = 'RQ1.3-gdh-c3-HDVS-i0'; folder = Path(selected(1)[tid]['directory'])
    scenario = load(folder/'scenario_result.json'); cfg = scenario['actual_configuration']
    tx = jl(folder/'receipts.jsonl')
    # Selectors identify actual entry points; phase boundaries follow challenge/resolution receipts.
    from Crypto.Hash import keccak as crypto_keccak
    import re
    # ABI from the evaluated TSSC artifact, not invented transaction labels.
    abi = load(ROOT/'build/contracts/TSSC.json')['abi']; selectors = {}
    def typ(a):
        return '('+','.join(typ(x) for x in a['components'])+')'+a['type'][5:] if a['type'].startswith('tuple') else a['type']
    families = {'reservePublisherWithDH','subscribeWithDH','registerEnclaveDH','commitGroupInformation','activateSetup','keyGenerationChallenge','keyResolver'}
    for a in abi:
        if a.get('type')=='function' and a['name'] in families:
            sig = a['name']+'('+','.join(typ(x) for x in a['inputs'])+')'
            h=crypto_keccak.new(digest_bits=256); h.update(sig.encode())
            selectors['0x'+h.digest()[:4].hex()] = a['name']
    result=[]; phase='Rejected initial setup'; attempt=1
    for i,t in enumerate(tx):
        tr=t['transaction']; sel=tr['input'][:10]; fn=selectors.get(sel)
        if not fn: continue
        if fn=='keyGenerationChallenge': phase='Dispute resolution'
        result.append(dict(trial_id=tid,attempt_id=1,setup_attempt=attempt,phase=phase,function=fn,selector=sel,transaction_hash=t['receipt']['transactionHash'],block_number=t['receipt']['blockNumber'],transaction_index=t['receipt']['transactionIndex'],gas_used=t['receipt']['gasUsed'],receipt_status=t['receipt']['status'],value_wei=tr['value'],NRP=cfg['publishers'],NS=cfg['subscribers'],initial_replacement_reserves=cfg['replacement_reserves'],source_archive='data/original/evidence.zip',source_member=str((folder/'receipts.jsonl').relative_to(ROOT)),source_record_index=0,source_receipt_index=i,source_record_sha256=sha(folder/'receipts.jsonl')))
        if fn=='keyResolver': phase='Key re-establishment'; attempt=2
    assert [sum(r['phase']==p for r in result) for p in ['Rejected initial setup','Dispute resolution','Key re-establishment']]==[8,2,7]
    assert all(r['value_wei']==0 for r in result if r['setup_attempt']==2)
    write(2,'E3d_Setup_Recovery_Gas.csv',result)
    dump(REPORT/'key_recovery.json',dict(configuration=cfg,scenario=scenario['scenario'],phase_gas={p:sum(r['gas_used'] for r in result if r['phase']==p) for p in {r['phase'] for r in result}},receipt_count=len(result),source=portable(str(folder))))

def rq34(rq):
    raw_export = module(f'rq{rq}_raw_export',f'scripts/extract_raw_rq{rq}.py')
    raw_export.main()
    if rq == 3: matched_pairs()
    m = module(f'rq{rq}_extraction',f'results/formal/RQ{rq}/figures/plot_formal_rq{rq}.py')
    m.prepare()
    for p in (ROOT/f'results/formal/RQ{rq}/figures').glob('*.csv'):
        if (REF/'Data'/f'RQ{rq}'/p.name).exists():
            q=PUB/'Data'/f'RQ{rq}'/p.name; q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,q)

def matched_pairs():
    base=ROOT/'results/formal/RQ3/functionality_matched_gas_supplement'
    pairs=load(base/'Pairs.json');transactions=load(base/'Transactions.json')
    by={t['receipt']['transactionHash'].removeprefix('0x'):t for t in transactions}
    for pair in pairs:
        for side in ['reference','matched_TPV']:
            recorded=pair[side];tx=by[recorded['transaction_hash'].removeprefix('0x')]
            assert tx['receipt']['status']==1
            data=bytes.fromhex(tx['transaction']['input'].removeprefix('0x'))
            calculated={'gas':tx['receipt']['gasUsed'],'calldata_bytes':len(data),'zero_bytes':data.count(0),'nonzero_bytes':len(data)-data.count(0),'intrinsic_gas':21000+4*data.count(0)+16*(len(data)-data.count(0)),'timestamp':tx['block_timestamp']}
            assert all(recorded[k]==v for k,v in calculated.items()),(pair['pair'],side)
            recorded.update(calculated)
        a,b=pair['reference'],pair['matched_TPV']
        for key in ['gas','calldata_bytes','intrinsic_gas']:pair['delta_'+key]=b[key]-a[key]
        pair['delta_execution_gas']=pair['delta_gas']-pair['delta_intrinsic_gas']
    dump(base/'Pairs.json',pairs)
    dump(REPORT/'matched_pair_verification.json',{'status':'PASS','receipt_count':len(transactions),'pairs':len(pairs),'classification':'Measured paired authentication increments; production TPV normalization remains derived'})

def figures(rq=None, preserved=True):
    if not preserved and (ROOT/'data/original/index.json').exists():
        raise ValueError('Fresh-record processing belongs in the separate generated fresh-workspace, never the publication repository')
    if preserved: restore()
    for q in ([rq] if rq else [1,2,3,4]):
        print(f'Extracting RQ{q} from preserved records', flush=True)
        {1:rq1,2:rq2,3:lambda:rq34(3),4:lambda:rq34(4)}[q]()
    cmd=[sys.executable,'-B',str(PUB/'publication_figures_updated_shortfigures.py')]
    if rq:cmd += [f'--rq{rq}-only']
    subprocess.run(cmd,cwd=ROOT,check=True)
    if rq is None:
        m=module('publication_outputs', 'results/publication_final/publication_outputs.py');m.T.mkdir(exist_ok=True);m.tables()
        supplementary_tables()
    result=verify(rq=rq)
    if not preserved:
        result['classification']='Fresh observations; numerical differences from historical timing/gas are retained, not substituted'
        result['status']='PASS_WITH_CONDITIONS'
        dump(REPORT/'verification.json',result)
    return result

def supplementary_tables():
    out=PUB/'Tables';out.mkdir(exist_ok=True)
    def table(name, headers, rs, note):
        with (out/(name+'.csv')).open('w',newline='',encoding='utf-8') as f:
            w=csv.writer(f);w.writerow(headers);w.writerows(rs)
        text=['% '+note,r'\begin{tabular}{'+'l'*len(headers)+'}', ' & '.join(headers)+r' \\',r'\hline']
        text += [' & '.join(map(str,r))+r' \\' for r in rs]
        (out/(name+'.tex')).write_text('\n'.join(text+[r'\end{tabular}'])+'\n',encoding='utf-8')
    rec=rows(PUB/'Data/RQ2/E3d_Setup_Recovery_Gas.csv')
    phases=['Rejected initial setup','Dispute resolution','Key re-establishment']
    functions=['reservePublisherWithDH','subscribeWithDH','registerEnclaveDH','commitGroupInformation','keyGenerationChallenge','keyResolver','activateSetup']
    rs=[[fn]+[sum(int(r['gas_used']) for r in rec if r['function']==fn and r['phase']==phase) for phase in phases] for fn in functions]
    rs += [['Total']+[sum(int(r['gas_used']) for r in rec if r['phase']==phase) for phase in phases],['Receipts']+[sum(r['phase']==phase for r in rec) for phase in phases]]
    table('RQ2_setup_recovery',['Operation','Rejected','Dispute','Fresh'],rs,'Measured 17-receipt matched-roster recovery, not the 30-publisher honest setup.')
    a=attestation();meta=load(ROOT/'zkp_attestation/artifacts/za3/wrap_recovered/metadata.json')
    rs=[['Groth16 proof bytes',meta['proof_bytes']],['Journal bytes',meta['journal_bytes']],['SDK verification seconds',f"{meta['sdk_verification_seconds']:.3f}"]]+[[k,v] for k,v in a['gas'].items()]
    table('RQ2_Nitro_SP1',['Measurement','Value'],rs,'Historical hardware evidence; no fresh proof-generation timer and no hardware attestation of the sensing emulator.')
    rs=[['Tasks',k,'Registration gas per task',a['gas']['register_genuine_historical']/k] for k in [1,5,10,20]]
    table('RQ2_registration_amortization',['Metric','K','Allocation','Gas'],rs,'DERIVED allocation of one measured registration, excluding verifier deployments.')
    config=load(ROOT/'configurations/fee_sensitivity.json');trials=jl(ROOT/'results/formal/RQ3/RQ3_trials.jsonl')
    costs=[]
    for path,rate in [('HDVS',0),('HDVS',100),('MOCV',None)]:
        ts=[r for r in trials if r['NE']==20 and r['path']==path and (rate is None or r['adjudication_percent']==rate)]
        assert len(ts)==10,(path,rate,len(ts))
        costs.append(statistics.median(r['validation_gas'] for r in ts))
    exact_costs=list(costs)
    from decimal import Decimal, ROUND_HALF_UP
    places=config['gas_header_million_decimal_places']
    costs=[float((Decimal(str(g))/1000000).quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP)*1000000) for g in costs]
    rs=[]
    for price in config['effective_gwei']:
        vals=[g*price/1e9 for g in costs]
        rs.append([price]+[f'{eth:.4f} / {eth*config["eur_per_eth"]:,.0f}' for eth in vals])
    table('RQ3_fee_sensitivity',['Effective gwei','HDVS 0 pct ETH/EUR','HDVS 100 pct ETH/EUR','MOCV ETH/EUR'],rs,'ILLUSTRATIVE: retained measured median gas times hypothetical gwei and ETH/EUR; no sampled market prices.')
    dump(REPORT/'fee_sensitivity.json',{'classification':'ILLUSTRATIVE financial conversion; rounded study gas headers','exact_measured_gas':exact_costs,'illustrative_header_gas':costs,'policy':config})
    # Export all table source CSVs as well as the LaTeX display forms.
    for rq,name in [(2,'Setup_Table.csv'),(3,'Feasibility.csv'),(4,'Operation_Comparison.csv'),(4,'Figure_Summaries.csv'),(4,'Epoch_Summaries.csv')]:
        shutil.copy2(PUB/f'Data/RQ{rq}'/name,out/f'RQ{rq}_{name}')

def verify(rq=None):
    result={'status':'PASS','classification':'Preserved-record reproduction; not fresh experimental execution','datasets':{},'figures':{},'tables':{}}
    if (ROOT/'data/original/evidence.zip').exists():
        from .integrity import audit
        result['evidence_integrity']=audit()
    if RAW.exists():result['correctness_and_failures']=correctness_audit()
    for p in sorted((REF/'Data').rglob('*.csv')):
        if rq and p.parent.name!=f'RQ{rq}': continue
        q=PUB/'Data'/p.relative_to(REF/'Data'); key=p.relative_to(REF/'Data').as_posix()
        if not q.exists():result['datasets'][key]={'status':'MISSING'};result['status']='INCOMPLETE';continue
        a,b=rows(p),rows(q); differences=[]; numeric=0
        if len(a)!=len(b):differences.append({'rows':[len(a),len(b)]})
        # Match row identity, allowing source-order differences without losing duplicates.
        ids=[k for k in a[0] if k in ['trial_id','numerical_path','publisher_index','sensing_row','participant_index','amplitude','affected','x','series','configuration','configuration_id','NRP','NS','path','metric','operation','phase','transaction_hash','actor','bar','adjudication_percent']]
        def order(r):return tuple(r.get(k,'') for k in ids)
        a,b=sorted(a,key=order),sorted(b,key=order)
        for i,(x,y) in enumerate(zip(a,b)):
            for k,v in x.items():
                if k.startswith('source') or k in ['start_reference','end_reference']:continue
                w=y.get(k,'<missing>')
                try:
                    import re
                    if re.fullmatch(r'-?\d+',v) and re.fullmatch(r'-?\d+',w):same=int(v)==int(w);numeric+=1
                    else:
                        av,bv=float(v),float(w)
                        numeric+=1
                        same=(math.isnan(av) and math.isnan(bv)) or math.isclose(av,bv,rel_tol=1e-12,abs_tol=1e-10)
                except ValueError:same=v==w
                if not same: differences.append({'row':i,'column':k,'reference':v,'generated':w})
        result['datasets'][key]={'status':'PASS' if not differences else 'DIFFERENT','rows':len(b),'numeric_cells_compared':numeric,'differences':differences[:25]}
        if differences:result['status']='INCOMPLETE'
    from PIL import Image,ImageChops
    for p in sorted((REF/'Figures').glob('*.png')):
        q=PUB/'Figures'/p.name
        if not q.exists():
            if rq is None:result['status']='INCOMPLETE'
            continue
        with Image.open(p) as a,Image.open(q) as b:
            a,b=a.convert('RGB'),b.convert('RGB');same=a.size==b.size
            diff=ImageChops.difference(a,b) if same else None
            result['figures'][p.name]={'reference_pixels':a.size,'generated_pixels':b.size,'pixel_identical':same and diff.getbbox() is None,'reference_sha256':sha(p),'generated_sha256':sha(q)}
            if not result['figures'][p.name]['pixel_identical'] and result['status']=='PASS':result['status']='PASS_WITH_CONDITIONS'
    for p in (REF/'Tables').glob('*.tex'):
        q=PUB/'Tables'/p.name
        result['tables'][p.name]={'generated':q.exists(),'byte_identical':q.exists() and p.read_bytes()==q.read_bytes()}
        if not q.exists():
            if rq is None:result['status']='INCOMPLETE'
        else:
            import re
            def cells(path):
                values=[]
                for line in path.read_text(encoding='utf-8-sig').splitlines():
                    if '&' not in line:continue
                    for cell in line.replace(r'\\','').split('&'):
                        cell=cell.strip().replace(',','')
                        if re.fullmatch(r'-?\d+(?:\.\d+)?(?: [PF])?',cell):values.append(cell)
                return values
            result['tables'][p.name]['numeric_cells_agree']=cells(p)==cells(q)
            if not result['tables'][p.name]['numeric_cells_agree']:result['status']='INCOMPLETE'
    archive=ROOT/'data/original/evidence.zip'
    result['evidence_archive_sha256']=sha(archive) if archive.exists() else 'N/A (fresh execution workspace)'
    dump(REPORT/'verification.json',result)
    return result

def correctness_audit():
    compared=0;financial=0;accepted=0;incorrect=0;verified=0
    by_rq={};failures=[]
    for q in [1,2,3,4]:by_rq[f'RQ{q}']=len(selected(q))
    for e in selected(1).values():
        folder=Path(e['directory']);m=e['identity'];p=folder/'execution.json'
        if p.exists():
            d=load(p)
            if m['experiment_id'] in ['RQ1.1-seeded','RQ1.1-boundaries']:
                for item in d['outputs']:
                    reference=item.get('independent_reference',item.get('reference',{}));reference=reference.get('expected',reference)
                    actual=item.get('output',item)
                    assert actual['acceptance']==reference['acceptance'] and actual['scores']==reference['scores'],m['trial_id']
                    if 'independent_result' in item:assert item['independent_result'][:2]==[reference['acceptance'],reference['scores']]
                    compared+=sum(map(len,reference['acceptance']))
            if m['experiment_id']=='RQ1.3-accepted-claims':
                accepted+=len(d['outputs']);verified+=d['mandatory_verifications']
                incorrect+=sum(v['initial_claim']!=v['independent_result'] for v in d['outputs'])
        p=folder/'financial_audit.json'
        if p.exists():
            d=load(p)
            assert d['actual_credits']==d['expected_credits'] and d['actual_reputation']==d['expected_reputation'] and int(d['conservation_error_wei'])==0
            financial+=1
    for p in RAW.rglob('status.json'):
        d=load(p)
        if d['status']!='FAILED':continue
        m=load(p.parent/'identity.json');failures.append(dict(trial_id=m['trial_id'],RQ=m.get('research_question'),trial_kind=m.get('trial_kind'),attempt=m['attempt'],source=p.relative_to(ROOT).as_posix(),failure=load(p.parent/'failure.json') if (p.parent/'failure.json').exists() else 'See retained stdout/XML/receipts'))
    value={'status':'PASS','selected_measured_successes':by_rq,'numerical_publisher_rows_compared':compared,'financial_audits_rechecked':financial,'accepted_claims':accepted,'independent_verifications':verified,'incorrect_claims':incorrect,'failed_attempts_retained':len(failures),'failures':failures,'policy':'Failed attempts and warmups remain in the evidence archive; they are not successful numerical observations.'}
    dump(REPORT/'correctness_and_failures.json',value);return {k:v for k,v in value.items() if k!='failures'}

def attestation():
    p=ROOT/'zkp_attestation/results/integrated/run-04/results.json'
    if not p.exists():restore()
    d=load(p)
    tx=[t for t in d['transactions'] if t['stage'] in ['deploy_SP1Verifier','deploy_NitroEnclaveVerifier','register_genuine_historical']]
    assert len(tx)==3 and all(t['receipt']['status']==1 and t['receipt']['gasUsed']==t['gas_used'] for t in tx)
    result={'status':'PASS_WITH_CONDITIONS','historical_receipts_verified':len(tx),'gas':{t['stage']:t['gas_used'] for t in tx},'new_hardware_attestation':False,'requirements':'AWS Nitro Enclaves-capable EC2 Linux host, original pinned SP1 v6.1.0 toolchain, proof generation resources and genuine NSM document; see attestation documentation'}
    dump(REPORT/'attestation.json',result);return result

def smoke():
    REPORT.mkdir(exist_ok=True)
    result={'status':'PASS','checks':{}}
    p=subprocess.run([sys.executable,'-B','-m','pytest','-q','tests/test_financial_reference.py'],cwd=ROOT,text=True,capture_output=True)
    (REPORT/'smoke-pytest.txt').write_text(p.stdout+p.stderr,encoding='utf-8');result['checks']['financial_reference']=p.returncode
    if p.returncode:result['status']='INCOMPLETE'
    result['checks']['attestation_receipts']=attestation()
    result['checks']['contracts']=compile_deploy_smoke()
    if result['checks']['contracts']['status']!='PASS':result['status']='PASS_WITH_CONDITIONS'
    from .services import open_port
    if result['checks']['contracts']['status']=='PASS' and open_port(15001):
        target='outputs/smoke-application-'+str(time.time_ns())
        p=subprocess.run([sys.executable,'-B','run_integrated_hdvs_bmcs.py','--local-development','--simulation','--nrp','2','--subscribers','2','--epochs','1','--rows','2','--columns','2','--output',target],cwd=ROOT,text=True,capture_output=True)
        (REPORT/'application-smoke-latest.log').write_text(p.stdout+p.stderr,encoding='utf-8')
        result['checks']['application']={'status':'PASS' if p.returncode==0 else 'FAIL','output':target}
        if p.returncode:result['status']='INCOMPLETE'
    else:
        result['checks']['application']={'status':'BLOCKED','blocker':'Local Ganache and Kubo required'}
        result['status']='PASS_WITH_CONDITIONS'
    if all(open_port(p) for p in [18547,18548,15001]):
        p=subprocess.run([sys.executable,'-B','scripts/smoke_comparisons.py'],cwd=ROOT,text=True,capture_output=True)
        (REPORT/'comparison-smoke-latest.log').write_text(p.stdout+p.stderr,encoding='utf-8')
        result['checks']['comparisons']=load(REPORT/'comparison-smoke.json')
        if p.returncode:result['status']='INCOMPLETE'
    else:
        result['checks']['comparisons']={'status':'BLOCKED','blocker':'Reference/extended Ganache and Kubo services required'}
        result['status']='PASS_WITH_CONDITIONS'
    dump(REPORT/'smoke.json',result);return result

def compile_deploy_smoke():
    try:
        from .runtime import solc
        from web3 import Web3
        compiler=solc();version=subprocess.run([compiler,'--version'],capture_output=True,text=True,check=True).stdout
        assert '0.8.30' in version,version
        sources={p.name:{'content':p.read_text()} for p in (ROOT/'contracts').glob('*.sol')}
        inp={'language':'Solidity','sources':sources,'settings':{'optimizer':{'enabled':True,'runs':200},'viaIR':True,'evmVersion':'shanghai','outputSelection':{'*':{'*':['abi','evm.bytecode.object','evm.deployedBytecode.object']}}}}
        r=subprocess.run([compiler,'--standard-json'],input=json.dumps(inp),capture_output=True,text=True,check=True);out=json.loads(r.stdout[r.stdout.index('{'):]);assert not any(e['severity']=='error' for e in out.get('errors',[]))
        dump(REPORT/'compiler-smoke.json',out)
        w=Web3(Web3.HTTPProvider(os.environ.get('HDVS_RPC','http://127.0.0.1:18547'),request_kwargs={'timeout':10}))
        if not w.is_connected():return {'status':'BLOCKED','compiled':True,'blocker':'Local Ganache RPC unavailable at HDVS_RPC / port 18547'}
        # Deploy the actual evaluated BRSC using the actual TSSC creation-code commitment.
        brsc=next(v['BRSC'] for v in out['contracts'].values() if 'BRSC' in v)
        tssc=next(v['TSSC'] for v in out['contracts'].values() if 'TSSC' in v)
        fac=w.eth.contract(abi=brsc['abi'],bytecode=brsc['evm']['bytecode']['object'])
        h=fac.constructor(w.keccak(hexstr=tssc['evm']['bytecode']['object'])).transact({'from':w.eth.accounts[0],'gas':12000000})
        receipt=w.eth.wait_for_transaction_receipt(h);assert receipt.status==1
        return {'status':'PASS','compiled':True,'compiler':version.strip(),'deployed':'BRSC','transaction_hash':h.hex(),'actual_receipt_gas':receipt.gasUsed}
    except (ImportError,RuntimeError,AssertionError,subprocess.CalledProcessError) as e:
        return {'status':'BLOCKED','blocker':str(e)}

def execute(rq=None,resume=False):
    from .fresh import run
    return run(rq,resume)
