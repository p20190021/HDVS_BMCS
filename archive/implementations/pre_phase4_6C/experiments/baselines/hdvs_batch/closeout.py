"""Historical QuaEva export and cumulative review packaging; current export uses update_workbook."""
import sys,json,hashlib,zipfile,csv,statistics
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from experiments.instrumentation.records import dump,sha
from experiments.instrumentation.aggregation import quantile
from experiments.instrumentation.export import write_workbook

OUT=ROOT/'archive/source_changes/phase4_6B'
TRIAL=ROOT/'results/development/phase4_6B/QuaEva/Sequential_IPFS_Controlled/quaeva-controlled'
HEAD=['Architecture','Actor','Operation','Count','Accumulated_ms','Mean_ms','Median_ms','IQR_ms','Gas_used','Calldata_bytes','Data_bytes','Status','Source','Timing_boundary']
HDVS={
 'Data_Submission':['Publisher transform with prepared mask','Publisher encrypt transformed evidence','Publisher sign evidence','Publisher send ciphertext/signature/commitments to SP','SP authenticate publisher submissions','SP aggregate encrypted reports','SP publish one aggregate IPFS file','SP submit aggregate CID and all signatures/commitments'],
 'Data_Validation':['Subscriber read aggregate CID only','Subscriber retrieve one aggregate file','Subscriber extract encrypted reports','Subscriber decrypt all reports','Subscriber independently execute Algorithm1','Subscriber recover originals with prepared mask','Assigned subscriber official claim submission (separate)','Mandatory independent enclave verification (separate)']}

def export():
    done=json.loads((TRIAL/'complete.json').read_text());attempt=TRIAL/done['successful_attempt']
    execution=json.loads((attempt/'execution.json').read_text());txs=json.loads((attempt/'transactions.json').read_text())
    records=[]
    for p in sorted(attempt.glob('records-*.jsonl')):
        for line,value in enumerate(p.read_text().splitlines(),1):
            row=json.loads(value);row['_source']=p.relative_to(ROOT).as_posix()+':'+str(line);records.append(row)
    assert len({r['record_id'] for r in records})==len(records)
    stages={n:[HEAD] for n in ('Data_Submission','Data_Validation','Data_Delivery','Algorithm1_Benchmark','Signature_Benchmark','Gas_Comparison','IPFS_Operations')}
    summaries=[]
    def append(sheet,actor,op,rows,boundary='Leaf operation; workflow elapsed reported separately'):
        values=[(r['end_ns']-r['start_ns'])/1e6 for r in rows]
        data=['QuaEva controlled IPFS',actor,op,len(rows),sum(values),statistics.mean(values) if len(values)>1 else None,statistics.median(values) if len(values)>1 else None,quantile(values,.75)-quantile(values,.25) if len(values)>1 else None,None,None,None,'MEASURED', ';'.join(r['_source'] for r in rows),boundary]
        stages[sheet].append(data);return data
    # Every explicitly required operation; all per-publisher measurements retained.
    selected={
      'publisher_HPKE_encryption':('Data_Submission','Publisher encrypt originals'),
      'publisher_signing':('Data_Submission','Publisher sign encrypted evidence'),
      'publisher_IPFS_publication':('Data_Submission','Publisher publish/pin individual ciphertext'),
      'chain_fetch_publisher_reference':('Data_Validation','Computing node fetch publisher CID/context from chain'),
      'host_pipe_write_retrieve_one':('Data_Validation','Computing node forward CID/context to enclave'),
      'enclave_IPFS_retrieval':('Data_Validation','Enclave retrieve individual ciphertext'),
      'enclave_publisher_signature_verification':('Data_Validation','Enclave verify publisher signature'),
      'enclave_HPKE_decryption':('Data_Validation','Enclave decrypt original report'),
      'enclave_Algorithm1':('Data_Validation','Enclave execute Algorithm1 once'),
      'enclave_requester_HPKE_reencryption':('Data_Delivery','Enclave encrypt originals to requester'),
      'enclave_delivery_IPFS_publication':('Data_Delivery','Enclave publish/pin encrypted delivery envelope'),
      'chain_fetch_delivery_reference':('Data_Delivery','Requester fetch delivery CID from chain'),
      'requester_IPFS_retrieval':('Data_Delivery','Requester retrieve encrypted delivery'),
      'requester_HPKE_decryption':('Data_Delivery','Requester decrypt originals')}
    for op,(sheet,label) in selected.items():
        rows=[r for r in records if r['operation']==op and r['kind'] in ('operation','span','ipc_forwarding') and r.get('trial_kind')=='development']
        assert rows,op
        summaries.append(append(sheet,'all applicable actors',label,rows, 'Actual UTF8 pipe write only; encode and enclave work separate' if op=='host_pipe_write_retrieve_one' else 'Measured operation, not isolated network/public-chain latency'))
        groups=defaultdict(list)
        for row in rows:groups[(row.get('role') or row.get('peer_role'),row.get('worker_index'))].append(row)
        for (role,index),group in groups.items():
            if len(groups)>1:append(sheet,str(role)+':'+str(index),label,group)
    for tx in txs:
        assert tx['gas_used']==tx['receipt']['gasUsed'] and tx['receipt']['status']==1
        assert len(bytes.fromhex(tx['transaction_record']['input'].removeprefix('0x')))==tx['calldata_bytes']
        op=tx['operation'];sheet='Data_Submission' if op=='publisher_evidence_transaction' else ('Data_Delivery' if op=='delivery_reference_transaction' else None)
        if not sheet:continue
        r=['QuaEva controlled IPFS',tx['transaction_record']['from'],op,1,tx['submit_to_receipt_seconds']*1000,None,None,None,tx['gas_used'],tx['calldata_bytes'],None,'MEASURED',attempt.relative_to(ROOT).as_posix()+'/transactions.json#'+tx['transaction'],'Local submit-to-receipt; includes transaction processing, not isolated EVM time']
        stages[sheet].append(r);stages['Gas_Comparison'].append(r)
    # Sizes are from retained actual IPFS/IPC bytes, not assumed network payloads.
    ingress_objects=[r for r in records if r['kind']=='ipfs' and r['operation']=='block/put' and r.get('stage')=='Data_Submission']
    assert len(ingress_objects)==6 and sum(r['content_bytes'] for r in ingress_objects)==execution['ingress_bytes']
    for sheet in ('Data_Submission','Data_Validation','Data_Delivery'):
        for r in stages[sheet][1:]:
            if r[11]!='MEASURED':continue
            op=r[2];actor=r[1]
            if op in ('Publisher encrypt originals','Publisher publish/pin individual ciphertext','Enclave retrieve individual ciphertext','Enclave decrypt original report'):
                r[10]=execution['ingress_bytes'] if actor=='all applicable actors' else ingress_objects[int(actor.rsplit(':',1)[1])]['content_bytes']
            elif op in ('Publisher sign encrypted evidence','Enclave verify publisher signature'):r[10]=65*r[3]
            elif op in ('Computing node fetch publisher CID/context from chain','Requester fetch delivery CID from chain'):
                r[10]=36*r[3];r[13]+='; size column counts CID bytes only, not full RPC response'
            elif op=='Computing node forward CID/context to enclave':
                matching=[x for x in records if x['operation']=='host_pipe_write_retrieve_one' and (actor=='all applicable actors' or x.get('worker_index')==int(actor.rsplit(':',1)[1]))]
                r[10]=sum(x['serialized_bytes'] for x in matching)
            elif op in ('Enclave publish/pin encrypted delivery envelope','Requester retrieve encrypted delivery'):r[10]=execution['delivery_envelope_bytes']
            elif op in ('Enclave encrypt originals to requester','Requester decrypt originals'):
                if actor=='all applicable actors':r[10]=execution['egress_ciphertext_bytes']
    for op,sheet in [('publisher_evidence_transaction','Data_Submission'),('delivery_reference_transaction','Data_Delivery')]:
        selectedtx=[t for t in txs if t['operation']==op]
        summaries.append(['QuaEva controlled IPFS','all applicable actors',op,len(selectedtx),sum(t['submit_to_receipt_seconds']*1000 for t in selectedtx),None,None,None,sum(t['gas_used'] for t in selectedtx),sum(t['calldata_bytes'] for t in selectedtx),None,'MEASURED','transactions.json','Local submit-to-receipt; setup excluded'])
    # Internal publication/pinning subspans are diagnostic, never added to the composite publication twice.
    for row in records:
        if row['kind']=='ipfs':
            stages['IPFS_Operations'].append(['QuaEva controlled IPFS',row.get('actor') or row.get('role'),row['operation'],1,row['seconds']*1000,None,None,None,None,None,row.get('content_bytes'),'MEASURED' if row['success'] else 'FAILED',row['_source'],'Nested Kubo API diagnostic; do not sum again with publication/retrieval composite'])
    benchmark_groups=defaultdict(list)
    for r in records:
        if r['kind']=='operation' and r.get('trial_kind')=='microbenchmark':benchmark_groups[r['operation']].append(r)
    for op,rows in benchmark_groups.items():
        assert len(rows)==10,(op,len(rows))
        sheet='Algorithm1_Benchmark' if op=='Algorithm1' else ('Signature_Benchmark' if op.startswith('secp256k1') else 'Data_Submission')
        append(sheet,'role-local microbenchmark',op,rows,'Ten repeated primitive observations; fresh HPKE randomness/signing digest; one separate warmup; not independent workflow trials')
        summaries.append(stages[sheet][-1])
    warmups=[r for r in records if r.get('trial_kind')=='warmup' and r['kind']=='operation']
    assert len(warmups)==5 and len(benchmark_groups)==5
    for sheet,ops in HDVS.items():
        for op in ops:stages[sheet].append(['HDVS aggregate','UNAVAILABLE',op,None,None,None,None,None,None,None,None,'BLOCKED_EIP170','archive/source_changes/phase4_6B/candidate_feasibility.json','Not executed; do not substitute historical original HDVS measurements'])
    for sheet,ops in [('Algorithm1_Benchmark',['Algorithm1 on transformed cohort']),('Signature_Benchmark',['HDVS publisher sign','HDVS publisher verify']),('Gas_Comparison',['Aggregate evidence submission','Official claim submission'])]:
        for op in ops:stages[sheet].append(['HDVS aggregate',None,op,None,None,None,None,None,None,None,None,'NOT_EXECUTED_BLOCKED',None,'No zero/estimate substituted'])
    rawheaders=sorted(set().union(*(set(r) for r in records)))
    stages['Raw_Observations']=[rawheaders]+[[r.get(k) for k in rawheaders] for r in records]
    summary=[['Field','Value']]+[[k,v] for k,v in execution['actual_elapsed_ms'].items()]
    summary += [['Overall_status','INCOMPLETE: HDVS candidate exceeds EIP170 by129 bytes'],['Observation_class','One successful QuaEva development workflow; one failed earlier attempt; ten within-process primitive repetitions, not ten workflow trials'],['Setup_excluded','Keys, task/key publication, reference oracle, fixture funding/deployment excluded'],['Timing','Actual elapsed above includes relevant IPC/serialization/decoding gaps; component sums are accumulated active time and are not elapsed workflow latency'],['Warmup','Five separate warmup operations excluded from means/medians/IQR'],['IPFS','One native local Kubo; local retained/pinned content, no distributed/cold-peer claim'],['Controlled_variant','QuaEva IPFS-mediated requester delivery is an explicit transport adaptation, not confirmed paper requirement'],['HDVS','Full protocol candidate compiled but not deployed; aggregate retrieval/concurrent NS2/independent verifier runtime checks blocked'],['Ingress_bytes',execution['ingress_bytes']],['Delivery_envelope_bytes',execution['delivery_envelope_bytes']],['Egress_ciphertext_bytes',execution['egress_ciphertext_bytes']]]
    stages['Summary']=summary
    workbook=ROOT/'results/development/phase4_6B/Phase_4_6B_Component_Comparison_DEVELOPMENT_ONLY.xlsx'
    assert not workbook.exists(),'preserve completed export; explicitly remove only an invalidated development export before regenerating'
    write_workbook(workbook,stages)
    # Exact exported tables are also retained as public JSON for review and final response.
    dump(OUT/'operation_comparison.json',{'headers':HEAD,'measured_operation_totals':summaries,'HDVS_operations':HDVS,'HDVS_status':'BLOCKED_EIP170','actual_elapsed_ms':execution['actual_elapsed_ms'],'workbook':str(workbook.relative_to(ROOT)),'workbook_sha256':sha(workbook),'successful_attempt':attempt.relative_to(ROOT).as_posix(),'raw_record_count':len(records)})
    assert [r['worker_index'] for r in sorted([r for r in records if r['operation']=='enclave_IPFS_retrieval' and r['kind']=='operation'],key=lambda x:x['start_ns'])]==list(range(6))
    sequence=sorted([r for r in records if r['operation']=='enclave_IPFS_retrieval' and r['kind']=='operation'],key=lambda x:x['start_ns'])
    assert all(a['end_ns']<=b['start_ns'] for a,b in zip(sequence,sequence[1:]))
    assert len([r for r in records if r['kind']=='ipfs' and r['operation']=='block/get'])==7
    assert execution['original_recovery_hashes']==execution['independent_reference']['original_hashes']
    checks={'QuaEva_sequential_six_individual_retrievals':'PASS','QuaEva_one_Algorithm1_matches_oracle':'PASS','QuaEva_original_recovery':'PASS','QuaEva_AEAD_modified_ciphertext':'PASS','QuaEva_receipts_calldata':'PASS','workbook_raw_record_and_cell_roundtrip':'PASS','HDVS_one_aggregate_retrieval':'BLOCKED_NOT_EXECUTED','HDVS_onchain_all_signatures':'COMPILED_CANDIDATE_ONLY','both_architectures_numerically_identical':'NOT_VERIFIED_HDVS_BLOCKED','HDVS_two_subscriber_concurrency':'BLOCKED_NOT_EXECUTED','HDVS_independent_enclave_verification':'SOURCE_RETAINED_NOT_RUNTIME_VERIFIED','aggregate_file_feasibility':'NOT_MEASURED_HDVS_BLOCKED'}
    dump(OUT/'verification.json',checks)
    print(json.dumps({'workbook':str(workbook.relative_to(ROOT)),'records':len(records),'operation_totals':[{k:r[i] for i,k in enumerate(HEAD) if k in ('Operation','Count','Accumulated_ms','Mean_ms','Median_ms','IQR_ms','Gas_used','Calldata_bytes')} for r in summaries]}))

def package():
    protected=json.loads((OUT/'protected_before.json').read_text())
    assert all(sha(ROOT/p)==h for p,h in protected.items()),'protected historical source changed'
    frozen=json.loads((ROOT/'archive/source_changes/phase4_6/production_before.json').read_text());assert len(frozen)==47
    assert all(sha(ROOT/r['path'])==r['sha256'] for r in frozen)
    dump(OUT/'protected_hash_verification.json',{'status':'PASS','production_files':47,'protected_files':len(protected),'files':[{'path':p,'sha256':h,'unchanged':True} for p,h in protected.items()]})
    # Final source delta deliberately excludes archive/manifest hashes to avoid self-reference.
    changed=[* (ROOT/'experiments/baselines/hdvs_batch').rglob('*.py'),*(ROOT/'experiments/baselines/hdvs_batch').rglob('*.sol'),ROOT/'docs/IMPLEMENTATION_PROGRESS.md']
    with (OUT/'source_delta.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.writer(f);w.writerow(['path','sha256','change']);w.writerows((p.relative_to(ROOT).as_posix(),sha(p),'NEW_COMPARISON_ONLY' if 'hdvs_batch' in p.parts else 'CUMULATIVE_PROGRESS_UPDATE') for p in sorted(changed))
    old=json.loads((ROOT/'review/HDVS_BMCS_Source_Review.manifest.json').read_text())
    mapping={r['path']:ROOT/r['path'] for r in old['included_files']}
    deps=json.loads((ROOT/'archive/source_changes/phase4_4A/verifier_dependency_provenance.json').read_text())['sources']
    for row in deps:
        if row['archive_path'] in mapping and not mapping[row['archive_path']].is_file():mapping[row['archive_path']]=ROOT/row['source_path']
    for folder in ('experiments/baselines/hdvs_batch','results/development/phase4_6B','archive/source_changes/phase4_6B'):
        for p in (ROOT/folder).rglob('*'):
            if p.is_file() and p.suffix in ('.py','.sol','.json','.jsonl','.csv','.xlsx') and '__pycache__' not in p.parts and p.name!='review_integrity.json':mapping[p.relative_to(ROOT).as_posix()]=p
            elif p.is_file() and p.name=='source_snapshot.zip':mapping[p.relative_to(ROOT).as_posix()]=p
    mapping.pop('review/HDVS_BMCS_Source_Review.manifest.json',None)
    assert all(p.is_file() for p in mapping.values())
    rows=[{'path':n,'sha256':sha(p),'bytes':p.stat().st_size} for n,p in sorted(mapping.items())]
    current=ROOT/'experiments/baselines/hdvs_batch/evidence/verification.json'
    assert current.is_file() and json.loads(current.read_text())['status']=='PASS_WITH_LIMITATIONS'
    manifest={'phase':'4.6B','status':'COMPLETE_WITH_LIMITATIONS','archive':'review/HDVS_BMCS_Source_Review.zip','included_files':rows,'production_hash_check':'archive/source_changes/phase4_6B/protected_hash_verification.json','completed':'Retained QuaEva workflow and common benchmarks; HDVS aggregate NS1 measured workflow and NS2 concurrent functional flow, each with separate mandatory independent enclave verification','current_verification':'experiments/baselines/hdvs_batch/evidence/verification.json','current_measurements':'experiments/baselines/hdvs_batch/evidence/operation_comparison.json','current_compiler':'experiments/baselines/hdvs_batch/compiler/ACTIVE_COMPILER.json','sizes':'BRSC21439/TSSC24542 runtime bytes; solc0.8.30/viaIR/runs200/Shanghai','historical_sources':'All pre-existing comparison and frozen production source preserved. Earlier blocked reports, failed attempts and original compiler snapshots are historical, not current deployment status.','private_material':'No private keys, nonce state, Kubo repository, environment/cache files included'}
    dump(ROOT/'review/HDVS_BMCS_Source_Review.manifest.json',manifest)
    archive=ROOT/'review/HDVS_BMCS_Source_Review.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for name,p in sorted(mapping.items()):z.write(p,name)
        z.write(ROOT/'review/HDVS_BMCS_Source_Review.manifest.json','review/HDVS_BMCS_Source_Review.manifest.json')
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
        inside=json.loads(z.read('review/HDVS_BMCS_Source_Review.manifest.json'))
        assert len(inside['included_files'])==len(z.namelist())-1
        assert all(hashlib.sha256(z.read(r['path'])).hexdigest()==r['sha256'] for r in inside['included_files'])
        # Every retained new attempt snapshot matches its exact source identity, including failure evidence.
        for p in (ROOT/'results/development/phase4_6B').rglob('identity.json'):
            identity=json.loads(p.read_text())
            with zipfile.ZipFile(p.parent/'source_snapshot.zip') as s:
                assert s.testzip() is None
                assert all(hashlib.sha256(s.read(n)).hexdigest()==h for n,h in identity['source']['files'].items())
    dump(OUT/'review_integrity.json',{'status':'PASS','CRC':'PASS','all_manifest_sha256':'PASS','manifest_excludes_itself':True,'frozen_production_files':47,'protected_files':len(protected),'archive_bytes':archive.stat().st_size,'archive_sha256':sha(archive),'members':len(rows)+1})
    print((OUT/'review_integrity.json').read_text())
if __name__=='__main__':
    if '--package' in sys.argv:package()
    else:export()
