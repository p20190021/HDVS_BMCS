"""v0.9 header-only formal templates and provenance-linked selected-trial export."""
import argparse,json,statistics,collections
from pathlib import Path
from .campaign import ROOT,load,selected_attempts,validation_transaction
from experiments.instrumentation.export import write_workbook,COMMON,SHEETS,FIELDS
from experiments.instrumentation.aggregation import quantile

PROVENANCE=['trial_id','experiment_id','configuration_id','Architecture','Experimental_Path','dataset_seed','iteration','attempt','observation_class','status','source_sha256','configuration_sha256','source_record_reference']
SUMMARY=['experiment_id','configuration_id','Architecture','Experimental_Path','source_sha256','metric','unit','n','mean','median','Q1','Q3','IQR','minimum','maximum','source_trial_ids','source_record_references']
EXTRA={
 'Numerical_Equivalence':['attempted_cohorts','comparable_entries','acceptance_disagreements','maximum_score_error','original_reference','subscriber_output','enclave_output','Solidity_output'],
 'Protocol_Accountability':['scenario','accepted_claims','mandatory_verifications','correction_transactions','false_alarms','operation_denominator','independent_reference'],
 'Financial_Accountability':['actor','role','liability_U_exact_text','reward_U_exact_text','refund_U_exact_text','reputation','independent_reference','conservation_error_wei_exact_text'],
 'Validation_Effectiveness':['amplitude','affected','TP','FP','TN','FN','recall','false_positive_rate','precision','specificity','F1','bootstrap_unit','bootstrap_resamples','bootstrap_seed','CI_lower','CI_upper'],
 'GDH_Actor_Times':['actor','role','common_cpu_ns','TMK_cpu_ns','all_EMK_cpu_ns','total_disjoint_cpu_ns','rpc_wall_ns','IPFS_wall_ns'],
 'Evidence_Trials':['role','computation_cpu_ns','report_count','per_report_cpu_ns','excluded_Algorithm1_ns','excluded_signing_ns'],
 'Validation_Trials':['primary_computation_seconds','primary_submission_gas','verification_completed_at','ordinary_finalization_gas','signed_correction_gas','complete_validation_gas','active_validation_seconds'],
 'Feasibility':['profile','cap','selected_seed','sampled_max_transaction_gas','actual_constrained_status','failure_operation','receipt_hash'],
 'Mixed_Tasks':['epochs','adjudication_percent','actual_disputed_epochs','actual_cumulative_validation_gas','actual_cumulative_active_seconds'],
 'Batch_Transactions':['CID','epoch','batch_index','requested_maximum','publisher_membership','publisher_count','gas_budget','estimated_gas','safety_allowance','gas_used','calldata_bytes','transaction_hash','receipt_status','submit_to_receipt_seconds','estimate_rejection_reason','first_CID_registration'],
 'IPFS_Trials':['CID','logical_file_count','operation','publication_count','retrieval_count','application_bytes','upload_seconds','pin_seconds','retrieve_seconds','integrity_status','availability_scope'],
 'TPV_Delivery':['publisher_count','requester_count','primary_evaluations','sequential_ingress_order','recipient_actor','delivery_CID','recipient_start_ns','recipient_complete_ns','L_all_seconds'],
 'Submission_Components':['operation','count','application_bytes','gas_used','duration_ns','duration_semantics'],
 'Validation_Components':['operation','count','duration_ns','duration_semantics','excluded_from_initial_use'],
 'Delivery_Components':['operation','actor','count','application_bytes','duration_ns','duration_semantics'],
 'Publisher_Scalability':['NRP','NS','submission_seconds','initial_use_all_seconds','L_all_seconds','submission_gas','submission_transactions','logical_files'],
 'Subscriber_Scalability':['NRP','NS','submission_seconds','initial_use_all_seconds','L_all_seconds','recipient_completed_at','shared_primary_evaluations'],
 'Epoch_Schedules':['NRP','NS','NE','total_rows','columns','rows_per_epoch','task_submission_gas','task_submission_transactions','first_epoch_L_all_seconds'],
}

def tables(rq):
    catalog=load();schema=json.loads((ROOT/'experiments/instrumentation/workbook_schema.json').read_text())
    names=list(dict.fromkeys(COMMON+SHEETS[rq]+[s for e in catalog['experiments'] if e['RQ']==rq for s in e['sheets']]+['Raw_Details','Failures','Definitions']))
    if rq=='RQ4':names=[n for n in names if not n.startswith(('E6','E7')) and n!='Lifecycle_Tasks']
    result={}
    for name in names:
        cols=schema['sheets'][rq].get(name,{}).get('columns',[])
        result[name]=[list(dict.fromkeys(PROVENANCE+cols+EXTRA.get(name,[])))]
    result['Configurations'][0]+= ['configuration_json','expected_operations_json','exclusion_reason']
    result['Transactions'][0]=list(dict.fromkeys(result['Transactions'][0]+['transaction_hash','estimated_gas','receipt_status','submit_to_receipt_seconds','raw_receipt_reference']))
    result['Failures'][0]+= ['attempt_reference','error_type','failure_operation','reason','counted_as_independent_sample']
    result['README']=[['Property','Value'],['Status','TEMPLATE_ONLY; no formal observations'],['Authority','Experimental Specification v0.9 / Phase4_6D aligned study'],['Separation','Development and warmup observations never promoted to formal results.'],['Statistics','One selected successful attempt/logical trial; arithmetic mean; type7 median/Q1/Q3; IQR=Q3-Q1; min/max/n; no outlier filtering.'],['Integers','Financial wei/U values and large integers are text, never floating-point spreadsheet values.'],['Missing','UNAVAILABLE differs from FAILED, N/A and genuine numerical zero.'],['Provenance','Every summary links logical trial IDs and exact raw file/line or execution.json references.'],['RQ4 figure layout','E6/E7 allocation retained; precise panels await researcher approval after measurements.']]
    result['Definitions']=[['Quantity','Boundary'],['Operation duration','Actual monotonic span; nested spans are not added as elapsed.'],['Accumulated operation seconds','Sum of identically named operation spans per independent trial; may overlap other operations.'],['Elapsed workflow','Explicit start/completion milestones; not the sum of concurrent recipient durations.'],['Validation','Evidence frozen through terminal result; idle challenge wait excluded; claim + independent verification + finalization/correction retained.'],['IPFS','Native single local Kubo service latency, not distributed retrieval.'],['Blockchain','Local Ganache submit-to-receipt latency, not isolated EVM computation or public-chain confirmation.'],['TPV-D','Sequential HPKE publisher ingress, one primary evaluation, recipient-specific asynchronous IPFS egress.'],['TPV-V','Preserved original transformed-evidence primary-validation mechanism; not TPV-D.']]
    result['Summary']=[SUMMARY]
    for experiment in catalog['experiments']:
        if experiment['RQ']!=rq:continue
        for i,cfg in enumerate(experiment['configurations']):
            row={'experiment_id':experiment['experiment_id'],'configuration_id':experiment['experiment_id']+'-c'+str(i),'configuration_json':json.dumps(cfg,sort_keys=True),'status':'PLANNED_NOT_RUN','observation_class':'CONFIGURATION_ONLY','source_record_reference':'results/manifests/phase4_7/campaign_catalog.json'}
            if cfg.get('scenario')=='unavailable':row.update(status='EXCLUDED_HISTORICAL',observation_class='EXCLUDED',exclusion_reason='Researcher decision: availability outside threat model; no execution, observation, statistic or denominator; no replacement.')
            result['Configurations'].append([row.get(k,'N/A') for k in result['Configurations'][0]])
    return result

def stats(values):
    q1,q3=quantile(values,.25),quantile(values,.75)
    return [len(values),statistics.mean(values),statistics.median(values),q1,q3,q3-q1,min(values),max(values)]

def create(output,root=None,development=False):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    roots=list(root) if isinstance(root,(list,tuple)) else [root] if root else []
    selected={}
    for folder in roots:
        observations=selected_attempts(folder,allow_development=development);assert not set(observations)&set(selected),'duplicate logical trial across roots';selected.update(observations)
    all_tables={rq:tables(rq) for rq in ('RQ1','RQ2','RQ3','RQ4')};groups=collections.defaultdict(list);effectiveness={}
    def append(table,row):
        table.append([str(row[k]) if 'exact_text' in k and k in row else row.get(k,'UNAVAILABLE') for k in table[0]])
    for trial_id,entry in selected.items():
        folder=Path(entry['directory']);meta=entry['identity'];rq=meta.get('research_question')
        if development and not rq:rq='RQ4'
        if rq not in all_tables:continue
        t=all_tables[rq];arch=meta['architecture'];path=meta['experimental_path'];exp=meta.get('experiment_id','DEVELOPMENT_READINESS');cid=meta.get('workload_configuration_id',meta['run_id'])
        base={**meta,'Architecture':arch,'Experimental_Path':path,'configuration_id':cid,'configuration_json':json.dumps(meta['configuration'],sort_keys=True),'source_record_reference':str(folder/'identity.json'),'status':'SUCCESS'}
        append(t['Configurations'],base)
        per_trial=collections.defaultdict(int);refs=collections.defaultdict(list);validation_receipts=[]
        for file in sorted(folder.glob('records-*.jsonl')):
            for i,line in enumerate(file.read_text().splitlines(),1):
                row=json.loads(line);ref=str(file)+':'+str(i)
                row.update(Architecture=arch,Experimental_Path=path,source_record_reference=ref,configuration_id=cid,source_sha256=meta['source']['sha256'])
                t['Raw_Trials'].append([row.get(k,'UNAVAILABLE') for k in t['Raw_Trials'][0]])
                t['Raw_Details'].append([row.get(k,'UNAVAILABLE') for k in t['Raw_Details'][0]])
                if 'complete_record_json' not in t['Raw_Details'][0]:
                    t['Raw_Details'][0].append('complete_record_json')
                    for prior in t['Raw_Details'][1:-1]:prior.append('UNAVAILABLE')
                if len(t['Raw_Details'][-1])==len(t['Raw_Details'][0]):t['Raw_Details'][-1][-1]=json.dumps(row,sort_keys=True)
                else:t['Raw_Details'][-1].append(json.dumps(row,sort_keys=True))
                if row['kind']=='transaction':
                    t['Transactions'].append([row.get(k,'UNAVAILABLE') for k in t['Transactions'][0]])
                    if validation_transaction(row,path):validation_receipts.append((row,ref))
                    if 'gas_used' in row:
                        key=('sum gas/'+str(row.get('stage')),'gas');per_trial[key]+=row['gas_used'];refs[key].append(ref)
                if row['kind'] in ('span','operation') and row.get('status')=='SUCCESS':
                    key=('accumulated operation/'+str(row.get('operation')),'seconds');per_trial[key]+=(row['end_ns']-row['start_ns'])/1e9;refs[key].append(ref)
                if rq=='RQ4':
                    semantic={**base,**row,'source_record_reference':ref,'count':1,'duration_ns':row.get('end_ns',0)-row.get('start_ns',0) if row.get('start_ns') is not None and row.get('end_ns') is not None else 'UNAVAILABLE','duration_semantics':'inclusive actual operation span; do not sum overlapping/nested operations as elapsed'}
                    if row['kind']=='batch':append(t['Batch_Transactions'],{**semantic,'CID':row.get('aggregate_cid'),'publisher_count':row.get('record_count'),'transaction_hash':row.get('transaction'),'safety_allowance':row.get('gas_allowance'),'requested_maximum':'largest remaining cohort (default)' if row.get('requested_maximum') is None else row['requested_maximum']})
                    if row['kind']=='ipfs':append(t['IPFS_Trials'],{**semantic,'CID':row.get('cid'),'logical_file_count':1 if row['operation'] in ('block/put','block/get') else 'N/A','application_bytes':row.get('content_bytes'),'publication_count':int(row['operation']=='block/put'),'retrieval_count':int(row['operation']=='block/get'),'upload_seconds':row.get('seconds') if row['operation']=='block/put' else 'N/A','pin_seconds':row.get('seconds') if row['operation']=='pin/add' else 'N/A','retrieve_seconds':row.get('seconds') if row['operation']=='block/get' else 'N/A','integrity_status':row.get('integrity_verified','N/A'),'availability_scope':'single native local Kubo; no Internet/distributed claim'})
                    if row['kind'] in ('span','operation'):
                        stage=str(row.get('stage','')).lower();sheet='Submission_Components' if 'submission' in stage or 'evidence' in stage else 'Delivery_Components' if 'delivery' in stage else 'Validation_Components'
                        append(t[sheet],semantic)
        execution=folder/'execution.json'
        if execution.exists():
            d=json.loads(execution.read_text())
            semantic={**base,'source_record_reference':str(execution)}
            if rq=='RQ3':
                gas=sum(v['gas_used'] for v,_ in validation_receipts if 'gas_used' in v)
                key=('complete validation gas','gas');per_trial[key]=gas;refs[key]=[ref for _,ref in validation_receipts]
                if validation_receipts:
                    key=('maximum individual validation transaction gas','gas');per_trial[key]=max(v['gas_used'] for v,_ in validation_receipts);refs[key]=[ref for _,ref in validation_receipts]
            if 'counts' in d:
                effect_config=meta['configuration'].get('configuration',meta['configuration'])
                semantic.update(d['counts']);semantic.update(d['rates']);semantic.update(amplitude=effect_config.get('amplitude','N/A'),affected=effect_config.get('affected','N/A'),provenance_limitation=d.get('provenance_limitation',False));append(t['Validation_Effectiveness'],semantic)
                if exp=='RQ1.2-effectiveness':effectiveness.setdefault(cid,{})[meta['dataset_seed']]={'counts':d['counts'],'reference':str(execution),'trial_id':trial_id,'configuration':meta['configuration']}
            if rq=='RQ1' and d.get('outputs'):
                for item in d['outputs']:
                    actual=item.get('output',item);ref=item.get('independent_reference',item.get('reference',{}))
                    row={**semantic,'comparable_entries':ref.get('publisher_rows','UNAVAILABLE'),'acceptance_disagreements':ref.get('acceptance_disagreements','UNAVAILABLE'),'maximum_score_error':ref.get('max_encoded_score_error','UNAVAILABLE'),'original_reference':ref}
                    row['Solidity_output' if arch=='MOCV' else 'subscriber_output']=actual
                    row['enclave_output']=item.get('independent_result','N/A' if arch=='MOCV' else 'UNAVAILABLE')
                    append(t['Numerical_Equivalence'],row)
            if rq=='RQ4' and 'deliveries' in d:
                for delivery in d['deliveries']:
                    append(t['TPV_Delivery'],{**semantic,'publisher_count':d['N'],'requester_count':d['NS'],'primary_evaluations':d['primary_evaluations'],'sequential_ingress_order':d['ingress_retrieval_order'],'recipient_actor':delivery['actor'],'delivery_CID':delivery['CID'],'recipient_start_ns':delivery['delivery_start_ns'],'recipient_complete_ns':delivery['use_complete_ns'],'L_all_seconds':d['L_all_seconds']})
            for name in ('submission_seconds','all_utilization_seconds','L_all_seconds'):
                if name in d:per_trial[(name,'seconds')]=d[name];refs[(name,'seconds')].append(str(execution)+'#'+name)
            epochs=d.get('milestones',[])
            if epochs:
                key=('cumulative active_validation_seconds','seconds');values=[e.get('active_validation_seconds') for e in epochs]
                if all(v is not None for v in values):per_trial[key]=sum(values);refs[key].append(str(execution)+'#milestones')
        for (metric,unit),value in per_trial.items():groups[(rq,exp,cid,arch,path,meta['source']['sha256'],metric,unit)].append((trial_id,value,refs[(metric,unit)]))
    for (rq,*key),items in groups.items():all_tables[rq]['Summary'].append(key+stats([v for _,v,_ in items])+[[t for t,_,_ in items],[r for _,_,rs in items for r in rs]])
    if roots:
        # Failed/unselected attempts remain visible without entering successful statistics.
        for file in sorted(file for folder in roots for file in Path(folder).rglob('status.json')):
            state=json.loads(file.read_text())
            if state['status']=='SUCCESS':continue
            ident=file.parent/'identity.json'
            if not ident.exists():continue
            meta=json.loads(ident.read_text());rq=meta.get('research_question')
            if rq not in all_tables or (not development and meta.get('observation_class')!='FORMAL'):continue
            failure=file.parent/'failure.json';detail=json.loads(failure.read_text()) if failure.exists() else {}
            append(all_tables[rq]['Failures'],{**meta,'status':state['status'],'attempt_reference':str(file.parent),'error_type':detail.get('error_type','UNAVAILABLE'),'failure_operation':detail.get('failure_operation','UNAVAILABLE'),'counted_as_independent_sample':False})
            for raw in file.parent.glob('records-*.jsonl'):
                for i,line in enumerate(raw.read_text().splitlines(),1):
                    record=json.loads(line);record.update(Architecture=meta['architecture'],Experimental_Path=meta['experimental_path'],source_record_reference=str(raw)+':'+str(i),status='FAILED_ATTEMPT/'+str(record.get('status')),counted_as_independent_sample=False)
                    if record['kind']=='transaction':append(all_tables[rq]['Transactions'],record)
                    append(all_tables[rq]['Raw_Trials'],record)
    # Confidence intervals require all paired cohorts. Partial campaigns never
    # receive fabricated bootstrap intervals or a reduced denominator.
    if len(effectiveness)==11 and all(set(rows)==set(range(2000,2100)) for rows in effectiveness.values()):
        from experiments.instrumentation.aggregation import bootstrap,rates
        cis=bootstrap({k:{seed:v['counts'] for seed,v in rows.items()} for k,rows in effectiveness.items()},2000,29001)
        for cid,rows in effectiveness.items():
            counts={k:sum(v['counts'][k] for v in rows.values()) for k in ('TP','FP','TN','FN')};summary=rates(counts)
            for sheet,metric in (('E1b_Recall','recall'),('E1c_FPR','false_positive_rate')):
                table=all_tables['RQ1'][sheet]
                columns=['amplitude','affected','shared_clean_control','metric','value','CI_lower','CI_upper','bootstrap_unit','bootstrap_resamples','bootstrap_seed','source_trial_ids','source_record_references']
                if len(table)==1:table[0]=list(dict.fromkeys(table[0]+columns))
                effect_config=next(iter(rows.values()))['configuration'];effect_config=effect_config.get('configuration',effect_config)
                append(table,{'configuration_id':cid,'amplitude':effect_config['amplitude'],'affected':effect_config['affected'],'shared_clean_control':effect_config['amplitude']==0,'metric':metric,'value':summary[metric],'CI_lower':cis[cid][metric]['lower_95'],'CI_upper':cis[cid][metric]['upper_95'],'bootstrap_unit':'whole cohort','bootstrap_resamples':2000,'bootstrap_seed':29001,'source_trial_ids':[r['trial_id'] for r in rows.values()],'source_record_references':[r['reference'] for r in rows.values()]})
    from .semantics import populate
    semantic_coverage=populate(all_tables,selected,roots,development)
    (output/'semantic_export_coverage.json').write_text(json.dumps({'development_only':development,'selected_logical_trials':len(selected),'specialized_rows':semantic_coverage},indent=2))
    counts={}
    for rq,t in all_tables.items():
        if selected:t['README'][1]=['Status','DEVELOPMENT_ONLY' if development else 'FORMAL selected successful attempts; historical references and unavailable quantities explicitly classified.']
        name=rq+('_DEVELOPMENT_ONLY' if development else '_Results')+'.xlsx';target=output/name
        temporary=target.with_suffix('.xlsx.preparing')
        counts[name]=write_workbook(temporary,t);temporary.replace(target)
    return counts

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--root',action='append');p.add_argument('--development',action='store_true');a=p.parse_args();print(json.dumps(create(a.output,a.root,a.development)))
