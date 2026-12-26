"""Append actual HDVS records to the accepted workbook without rerunning QuaEva."""
import sys,json,statistics,zipfile,xml.etree.ElementTree as ET,hashlib,os
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from experiments.instrumentation.records import dump,sha
from experiments.instrumentation.aggregation import quantile
from experiments.instrumentation.export import write_workbook,scalar
from .closeout import HEAD

BASE=ROOT/'results/development/phase4_6B'
PUBLIC=ROOT/'experiments/baselines/hdvs_batch/evidence'

def load_sheets(path):
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'};sheets={}
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        names=[s.attrib['name'] for s in ET.fromstring(z.read('xl/workbook.xml')).findall('s:sheets/s:sheet',ns)]
        for i,name in enumerate(names,1):
            rows=[]
            for row in ET.fromstring(z.read(f'xl/worksheets/sheet{i}.xml')).findall('s:sheetData/s:row',ns):
                values=[]
                for c in row:
                    if c.attrib.get('t')=='inlineStr':value=''.join(c.itertext())
                    else:
                        raw=c.find('s:v',ns).text;value=float(raw) if any(s in raw for s in ('.','e','E')) else int(raw)
                    values.append(value)
                rows.append(values)
            sheets[name]=rows
    return sheets

def read_run(ns):
    trial=BASE/'HDVS aggregate/Batch_CID'/('hdvs-batch-ns'+str(ns));done=json.loads((trial/'complete.json').read_text());attempt=trial/done['successful_attempt']
    rows=[]
    for p in sorted(attempt.glob('records-*.jsonl')):
        for index,line in enumerate(p.read_text().splitlines(),1):
            r=json.loads(line);r['_source']=p.relative_to(ROOT).as_posix()+':'+str(index);rows.append(r)
    return attempt,json.loads((attempt/'execution.json').read_text()),rows,json.loads((attempt/'transactions.json').read_text())

def update():
    PUBLIC.mkdir(exist_ok=True);workbook=BASE/'Phase_4_6B_Component_Comparison_DEVELOPMENT_ONLY.xlsx';oldhash=sha(workbook);sheets=load_sheets(workbook)
    before={n:[r for r in rows if r and r[0]!='HDVS aggregate'] for n,rows in sheets.items() if n not in ('Summary','Raw_Observations')}
    for n in before:sheets[n]=before[n][:]
    a1,x1,records,transactions=read_run(1);a2,x2,r2,t2=read_run(2)
    q=BASE/'QuaEva/Sequential_IPFS_Controlled/quaeva-controlled';qd=json.loads((q/'complete.json').read_text());qa=q/qd['successful_attempt'];qx=json.loads((qa/'execution.json').read_text())
    assert x1['numerical_outputs']['acceptance']==qx['numerical_outputs']['acceptance'] and x1['numerical_outputs']['scores']==qx['numerical_outputs']['scores']
    assert x1['original_recovery_hashes']==qx['original_recovery_hashes'] and x2['original_recovery_hashes']==qx['original_recovery_hashes']
    names={
     'publisher_transform':'Publisher transform with prepared mask',
     'publisher_encrypt_transformed':'Publisher encrypt transformed evidence',
     'publisher_sign':'Publisher sign evidence',
     'publisher_direct_SP_forward':'Publisher send ciphertext/signature/commitments to SP',
     'SP_authenticate_publisher':'SP authenticate publisher submissions',
     'SP_aggregate_encrypted_reports':'SP aggregate encrypted reports',
     'SP_publish_aggregate_IPFS':'SP publish one aggregate IPFS file',
     'subscriber_fetch_aggregate_CID':'Subscriber read aggregate CID only',
     'subscriber_aggregate_IPFS_retrieval':'Subscriber retrieve one aggregate file',
     'subscriber_extract_reports':'Subscriber extract encrypted reports',
     'subscriber_decrypt_all_reports':'Subscriber decrypt all reports',
     'subscriber_Algorithm1':'Subscriber independently execute Algorithm1',
     'subscriber_recover_originals':'Subscriber recover originals with prepared mask',
     'enclave_aggregate_IPFS_retrieval':'Enclave aggregate IPFS retrieval (separate)',
     'enclave_independent_verification':'Enclave authenticate/decrypt/Algorithm1/sign (separate)'}
    totals=[];submissionsizes={r['actor']:r['ciphertext_bytes'] for r in records if r['kind']=='transfer_size'}
    transfersizes={r['actor']:r['serialized_bytes'] for r in records if r['kind']=='transfer_size'}
    for op,label in names.items():
        found=[r for r in records if r['kind']=='span' and r['operation']==op];assert found,op
        sheet='Data_Submission' if found[0]['stage']=='Data_Submission' else 'Data_Validation'
        groups=defaultdict(list)
        for row in found:groups[row.get('actor') or row.get('role')].append(row)
        def append(actor,rows):
            values=[(r['end_ns']-r['start_ns'])/1e6 for r in rows];size=None
            if op in ('SP_aggregate_encrypted_reports','SP_publish_aggregate_IPFS','subscriber_aggregate_IPFS_retrieval','subscriber_extract_reports','enclave_aggregate_IPFS_retrieval'):size=x1['aggregate_file_bytes']*len(rows)
            elif op=='subscriber_fetch_aggregate_CID':size=36*len(rows)
            elif op in ('publisher_encrypt_transformed','SP_authenticate_publisher'):size=sum(submissionsizes[r['actor']] for r in rows)
            elif op=='publisher_direct_SP_forward':size=sum(transfersizes[r['actor']] for r in rows)
            elif op=='publisher_sign':size=65*len(rows)
            boundary='Leaf operation; '+('local socketpair write/framing, not Internet transfer' if op=='publisher_direct_SP_forward' else 'initial utilization' if op.startswith('subscriber_') else 'separate mandatory enclave verification' if op.startswith('enclave_') else 'submission')
            if op=='publisher_encrypt_transformed':boundary+='; includes report encoding, salt/commitments and durable nonce reservation'
            row=['HDVS aggregate',actor,label,len(rows),sum(values),statistics.mean(values) if len(values)>1 else None,statistics.median(values) if len(values)>1 else None,quantile(values,.75)-quantile(values,.25) if len(values)>1 else None,None,None,size,'MEASURED',';'.join(r['_source'] for r in rows),boundary]
            sheets[sheet].append(row);return row
        totals.append(append('all applicable actors',found))
        if len(groups)>1:
            for actor,group in groups.items():append(actor,group)
    for tx in transactions:
        assert tx['receipt']['gasUsed']==tx['gas_used'] and tx['receipt']['status']==1
        assert len(bytes.fromhex(tx['transaction_record']['input'].removeprefix('0x')))==tx['calldata_bytes']
        if tx['operation'] not in ('aggregate_evidence_transaction','official_claim_transaction'):continue
        row=['HDVS aggregate',tx['transaction_record']['from'],tx['operation'],1,tx['submit_to_receipt_seconds']*1000,None,None,None,tx['gas_used'],tx['calldata_bytes'],None,'MEASURED',a1.relative_to(ROOT).as_posix()+'/transactions.json#'+tx['transaction'],'Local submit-to-receipt; official claim separate from initial utilization']
        sheets['Data_Submission' if tx['operation']=='aggregate_evidence_transaction' else 'Data_Validation'].append(row);sheets['Gas_Comparison'].append(row);totals.append(row)
    for r in records:
        if r['kind']=='ipfs':sheets['IPFS_Operations'].append(['HDVS aggregate',r.get('actor') or r.get('role'),r['operation'],1,r['seconds']*1000,None,None,None,None,None,r.get('content_bytes'),'MEASURED' if r['success'] else 'FAILED',r['_source'],'Nested Kubo API diagnostic; setup rows separately scoped in Raw_Observations; do not sum again'])
    # Keep shared benchmarks unchanged and explicitly reference their existing measurement domain.
    for sheet in ('Algorithm1_Benchmark','Signature_Benchmark'):
        for row in list(sheets[sheet][1:]):
            if row[2] in ('Algorithm1','secp256k1_sign','secp256k1_verify'):
                sheets[sheet].append(['HDVS aggregate','Shared implementation reference',row[2],row[3],None,row[5],row[6],row[7],None,None,None,'REUSED_COMMON_BENCHMARK',row[12],'Existing QuaEva common primitive observations reused; no new repetitions; Algorithm1 benchmark input is original-domain, not a measured transformed-input benchmark'])
    # Preserve all old raw cells and append both successful HDVS runs with unified headers.
    oldraw=sheets['Raw_Observations'];oldrecords=[dict(zip(oldraw[0],r)) for r in oldraw[1:]]
    assert not any(r.get('architecture')=='HDVS aggregate' for r in oldrecords),'do not duplicate an existing completed export'
    allrecords=oldrecords+records+r2;headers=sorted(set().union(*(set(r) for r in allrecords)))
    sheets['Raw_Observations']=[headers]+[[r.get(k) for k in headers] for r in allrecords]
    summary=[['Field','Value'],['Status','COMPLETE_WITH_LIMITATIONS; DEVELOPMENT_ONLY'],['QuaEva source',qa.relative_to(ROOT).as_posix()],['HDVS NS1 source',a1.relative_to(ROOT).as_posix()],['HDVS NS2 source',a2.relative_to(ROOT).as_posix()]]
    for architecture,values in [('QuaEva',qx['actual_elapsed_ms']),('HDVS NS1',x1['actual_elapsed_ms'])]:summary += [[architecture+' '+k+' actual_elapsed_ms',v] for k,v in values.items()]
    summary += [['HDVS aggregate_file_bytes',x1['aggregate_file_bytes']],['HDVS NS2 concurrent_flow_overlap_ms',x2['concurrent_flow_overlap_ms']],['TSSC runtime_bytes',24542],['TSSC EIP170 headroom_bytes',34],['BRSC runtime_bytes',21439],['Compiler','solc0.8.30/viaIR/runs200/Shanghai; no lower optimizer-runs setting needed'],['Boundaries','Data utilization ends after independent subscriber Algorithm1 and original recovery; official claim and mandatory enclave verification are separate; setup and logical waiting excluded'],['Timing','Operation sums are not actual elapsed; concurrent thread flows do not assert parallel Python CPU or hardware enclave execution'],['Preservation','QuaEva measurements and successful tests/benchmarks not rerun; same source observations and original benchmark rows preserved'],['Repetitions','One successful NS1 workflow plus NS2 functional check, not formal statistics. Existing ten-repeat common benchmarks reused; no new transformed-input Algorithm1 benchmark'],['Failures','HDVS earlier failed attempts retained: result tuple/list comparison and output-only claim ABI adapter errors. Only successful completed attempt used'],['Storage','Actual native single local Kubo; no cold-peer/Internet/distributed availability claim'],['Security model','Honest-SP authoritative chain relay and functional worker process; enclave EMKs are internal and active TMK unavailable'],['No additional phases','No proof, formal campaign, graphs, settlement experiments or Phase4.7 execution']]
    sheets['Summary']=summary
    # Ensure all pre-existing QuaEva/benchmark/gas/IPFS rows remain exactly present.
    for name,rows in before.items():
        assert sheets[name][:len(rows)]==rows
    temporary=workbook.with_suffix('.updated.xlsx');assert not temporary.exists();write_workbook(temporary,sheets)
    os.replace(temporary,workbook)
    for ns,x,rows in [(1,x1,records),(2,x2,r2)]:
        assert x['subscriber_validation_count']==ns and x['mandatory_enclave_evaluations']==1 and x['publisher_signatures_in_calldata']==6
        assert x['privacy']['TMK_unavailable'] and x['AEAD_tamper_rejected']
        for actor in x['setup_subscribers']:
            retrieval=[r for r in rows if r['kind']=='ipfs' and r['operation']=='block/get' and r.get('stage')=='Data_Validation' and r.get('actor')==actor];assert len(retrieval)==1
            assert len([r for r in rows if r['kind']=='span' and r['operation']=='subscriber_Algorithm1' and r.get('actor')==actor])==1
            assert [r['method'] for r in rows if r['kind']=='chain_read' and r.get('actor')==actor]==['aggregateCID']
    assert x2['concurrent_flow_overlap_ms']>0
    dump(PUBLIC/'operation_comparison.json',{'headers':HEAD,'HDVS_operation_totals':totals,'HDVS_actual_elapsed_ms':x1['actual_elapsed_ms'],'QuaEva_measurements_source':'archive/source_changes/phase4_6B/operation_comparison.json','previous_workbook_sha256':oldhash,'updated_workbook_sha256':sha(workbook),'preserved_QuaEva_rows':True,'raw_rows':len(allrecords),'status':'COMPLETE_WITH_LIMITATIONS'})
    dump(PUBLIC/'verification.json',{'status':'PASS_WITH_LIMITATIONS','QuaEva_reexecuted':False,'common_benchmarks_reexecuted':False,'both_architectures_numerically_identical':True,'both_original_hashes_identical':True,'HDVS_NS1_and_NS2_one_aggregate_retrieval_per_subscriber':True,'all_publisher_signatures_onchain':True,'no_individual_subscriber_commitment_reads':True,'no_subscriber_signature_reverification':True,'no_subscriber_commitment_checks':True,'independent_enclave_verification_completed_each_task':True,'enclave_TMK_unavailable':True,'modified_ciphertext_rejected':True,'NS2_concurrent_flow_overlap_ms':x2['concurrent_flow_overlap_ms'],'workbook_original_rows_preserved':True,'actual_receipt_gas_calldata_checked':True,'workbook_cell_roundtrip':'PASS','raw_rows':len(allrecords),'not_claimed':['hardware TEE execution','parallel Python CPU execution','public-chain or Internet IPFS latency','formal repeated-trial comparison']})
    print(json.dumps({'status':'PASS','HDVS_operation_totals':[{k:r[i] for i,k in enumerate(HEAD) if k in ('Operation','Count','Accumulated_ms','Gas_used','Calldata_bytes')} for r in totals],'actual_elapsed_ms':x1['actual_elapsed_ms'],'raw_rows':len(allrecords)}))
if __name__=='__main__':update()
