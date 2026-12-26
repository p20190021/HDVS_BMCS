"""Semantic v0.9 exports from selected actual trials and labelled references only."""
import json,collections,statistics
from pathlib import Path
from experiments.instrumentation.aggregation import quantile
from .campaign import ROOT,validation_transaction

def append(table,row):
    extra=[k for k in row if k not in table[0]]
    if extra:
        table[0]+=extra
        for existing in table[1:]:existing+=['UNAVAILABLE']*len(extra)
    table.append([row.get(k,'UNAVAILABLE') for k in table[0]])

def config(meta):
    cfg=meta['configuration'];w=cfg.get('workload',cfg.get('configuration',cfg));w={**w.get('experimental_configuration',{}),**w}
    return {**w,'NRP':w.get('publishers',w.get('N')),'NS':w.get('subscribers',w.get('NS')),'NE':w.get('epochs',w.get('epoch',1)),'m':w.get('epoch_rows',w.get('rows',w.get('m'))),'n':w.get('columns',w.get('n'))}

def populate(tables,selected,root=None,development=False):
    figures=collections.defaultdict(list);coverage=collections.Counter()
    def put(rq,sheet,row):append(tables[rq][sheet],row);coverage[rq+'/'+sheet]+=1
    def metric(rq,sheet,base,name,value,unit):
        if value is None:return
        figures[(rq,sheet,base['experiment_id'],base['configuration_id'],base['Architecture'],base['Experimental_Path'],base['source_sha256'],name,unit)].append((value,base['trial_id'],base['source_record_reference'],{k:base.get(k) for k in ('NRP','NS','NE','m','n','adjudication_percent')}))
    for trial_id,entry in selected.items():
        folder=Path(entry['directory']);meta=entry['identity'];rq=meta.get('research_question','RQ4' if development else None)
        if rq not in tables:continue
        cfg=config(meta);exp=meta.get('experiment_id','DEVELOPMENT_READINESS');path=meta['experimental_path'];arch=meta['architecture']
        base={'trial_id':trial_id,'experiment_id':exp,'configuration_id':meta.get('workload_configuration_id',meta['run_id']),'Architecture':arch,'Experimental_Path':path,'source_sha256':meta['source']['sha256'],'configuration_sha256':meta['configuration_sha256'],'dataset_seed':meta.get('dataset_seed',cfg.get('seed')),'iteration':meta.get('iteration'),'attempt':meta['attempt'],'observation_class':meta['observation_class'],'status':'SUCCESS','source_record_reference':str(folder/'execution.json'),**{k:cfg.get(k) for k in ('NRP','NS','NE','m','n','adjudication_percent')}}
        records=[{**json.loads(line),'raw_reference':str(file)+':'+str(i)} for file in sorted(folder.glob('records-*.jsonl')) for i,line in enumerate(file.read_text().splitlines(),1)]
        d=json.loads((folder/'execution.json').read_text()) if (folder/'execution.json').exists() else {}
        tx=[r for r in records if r['kind']=='transaction' and r.get('gas_used') is not None];validtx=[r for r in tx if validation_transaction(r,path)];batches=[r for r in records if r['kind']=='batch']
        audit_path=folder/'financial_audit.json'
        if audit_path.exists():
            a=json.loads(audit_path.read_text());assert a['status']=='PASS' and a['actual_credits']==a['expected_credits']
            for role,actors in (('subscriber',a['subscribers']),('publisher',a['publishers'])):
                for i,actor in enumerate(actors):
                    row={**base,'actor':actor,'role':role,'initial_balance_wei_exact_text':a['initial_balances'][actor],'deposits_wei_exact_text':str(sum(a['initial_deposits'][actor][:4])),'actual_credit_wei_exact_text':a['actual_credits'][actor],'expected_credit_wei_exact_text':a['expected_credits'][actor],'initial_reputation':a['initial_reputations'][actor],'expected_reputation':a['expected_reputation'][actor],'actual_reputation':a['actual_reputation'][actor],'conservation_error_wei_exact_text':a['conservation_error_wei'],'source_record_reference':str(audit_path),'independent_reference':a['expectations_source']}
                    withdrawal=next((x for x in a['withdrawals'] if x['actor']==actor),None)
                    if withdrawal:row.update(final_balance_wei_exact_text=withdrawal['balance_after'],external_gas_cost_wei_exact_text=withdrawal['external_gas_cost'],withdrawal_transaction=withdrawal['transaction'])
                    if role=='subscriber':
                        row.update(sensing_obligation_wei_exact_text=str(a['subscriber_sensing_obligations'][i]),verification_tariff_wei_exact_text=str(a['verification_tariffs'][i]),additional_liability_wei_exact_text=str(a['additional_liabilities'][i]),refund_wei_exact_text=a['refunds'][actor],liability_wei_exact_text=str(a['subscriber_plot_liability'][i]),service_fee_wei_exact_text='30000',wrong_claims=a['wrong_claim_counts'][i])
                        if exp=='RQ1.3-financial-E2':put(rq,'E2a_Liability',{**row,'participant_index':i+1})
                    else:
                        row['reward_wei_exact_text']=str(a['publisher_rewards'][i])
                        if exp=='RQ1.3-financial-E2':put(rq,'E2b_Rewards',{**row,'participant_index':i+1})
                    put(rq,'Financial_Accountability',row)
            put(rq,'Financial_Accountability',{**base,'role':'SP','service_fees_wei_exact_text':a['service_fees'],'verification_tariffs_wei_exact_text':str(sum(a['verification_tariffs'])),'all_expected_credits':a['expected_credits'],'all_actual_credits':a['actual_credits'],'epoch_obligations_claims_and_corrections':a['epochs'],'conservation_error_wei_exact_text':a['conservation_error_wei'],'source_record_reference':str(audit_path)})
        scenario=folder/'scenario_result.json'
        if scenario.exists():
            s=json.loads(scenario.read_text());assert s['status']=='PASS' and s['actual_execution']
            put(rq,'Protocol_Accountability',{**base,**s,'source_record_reference':str(scenario),'transaction_receipts':[r['raw_reference'] for r in tx],'attempted_mined_transactions':len(tx),'accepted_transactions':sum(r['receipt_status']==1 for r in tx),'rejected_transactions':sum(r['receipt_status']==0 for r in tx),'operation_denominators':{k:v for k,v in s.items() if k.endswith(('attempts','operations','faults','restarts','defects','attributions'))}})
            if s.get('reference') or s.get('before'):put(rq,'Financial_Accountability',{**base,'scenario':s['scenario'],'independent_reference':s.get('reference','protected-state equality'),'before':s.get('before'),'after':s.get('after'),'source_record_reference':str(scenario)})
        if rq=='RQ1' and exp=='RQ1.3-accepted-claims':
            epochs=d.get('outputs',[]);incorrect=cfg.get('adjudication_percent',0)>0
            corrections=[r for r in validtx if r.get('operation')!='subscriber_claim'] if incorrect else []
            put(rq,'Protocol_Accountability',{**base,'accepted_claims':len(epochs),'mandatory_verifications':d.get('mandatory_verifications'),'incorrect_claims':int(incorrect)*len(epochs),'detected_incorrect_claims':sum(e.get('corrected',False) for e in d.get('milestones',[])),'successful_corrections':len(corrections),'false_alarms':0 if not incorrect and all(not e.get('corrected') for e in d.get('milestones',[])) else 'N/A','operation_denominator':len(epochs),'actual_claims_and_results':epochs})
        if rq=='RQ1' and d.get('outputs'):
            for item in d['outputs']:
                reference=item.get('independent_reference',item.get('reference',{}));actual=item.get('output',item)
                if 'expected' in reference:reference=reference['expected']
                if not all(k in reference for k in ('acceptance','scores')):continue
                outputs=[('independent_reference',reference),('MOCV' if path=='MOCV' else 'HDVS_subscriber',actual)]
                if 'independent_result' in item:outputs.append(('HDVS_enclave',{'acceptance':item['independent_result'][0],'scores':item['independent_result'][1]}))
                is_f0=(cfg.get('fixture')=='F0' or cfg.get('explicit_fixture')=='F0') and exp=='RQ1.1-boundaries'
                for label,result in outputs:
                    for p,(ar,sr) in enumerate(zip(result['acceptance'],result['scores'])):
                        if is_f0:
                            for row in (0,1):
                                put(rq,'E1a_Numerical',{**base,'numerical_path':label,'publisher_index':p+1,'sensing_row':row+1,'acceptance':ar[row],'score_U':sr[row],'score_percent':sr[row]/100,'class':'COMPUTED_INDEPENDENT_REFERENCE' if label=='independent_reference' else 'ACTUAL_PROTOCOL_OUTPUT'})
                if cfg.get('explicit_fixture') or cfg.get('explicit_originals'):put(rq,'Boundary_Fixtures',{**base,'fixture':cfg.get('explicit_fixture',cfg.get('fixture_name')),'actual':actual,'reference':reference,'acceptance_disagreements':reference.get('acceptance_disagreements',0) if actual.get('acceptance')==reference.get('acceptance') else 'UNAVAILABLE'})
        exclusive=[r for r in records if r['kind']=='exclusive_cpu']
        # A shared native driver may call a participant's public() method under
        # the SP context. Attribute its computation to the recorded key owner,
        # resolving roles from actual on-chain rosters, not the driver's caller.
        for r in records:
            if r['kind'] not in ('exclusive_cpu','diagnostic_call_count'):continue
            actor=r.get('actor');roster_role='subscriber' if actor in d.get('subscribers',[]) else 'publisher' if actor in d.get('publishers',[]) else None
            if roster_role:
                r['driver_context_role']=r['role'];r['role']=roster_role;r['group_controller']=actor==d.get('subscribers',[None])[0];r['role_resolution_reference']=str(folder/'execution.json')+'#participant_rosters'
        eligibility=folder/'measurement_eligibility.json'
        if eligibility.exists() and not json.loads(eligibility.read_text())['eligible']:exclusive=[]
        if rq=='RQ2':
            gdh=[r for r in exclusive if r['measurement_family']=='GDH'];evidence=[r for r in exclusive if r['measurement_family']=='evidence']
            if gdh:
                actor_totals=collections.defaultdict(lambda:collections.Counter())
                for r in gdh:actor_totals[(r['actor'],r['role'],r['group_controller'])][r['category']]+=r['cpu_thread_ns']
                for (actor,role,gc),counter in actor_totals.items():
                    active={k:sum(r['active_local_wall_ns'] for r in gdh if r['actor']==actor and r['category']==k) if all('active_local_wall_ns' in r for r in gdh if r['actor']==actor) else None for k in ('common','TMK','EMK')}
                    put(rq,'GDH_Actor_Times',{**base,'actor':actor,'role':role,'group_controller':gc,'common_cpu_ns':counter['common'],'TMK_cpu_ns':'N/A (not a member)' if role=='enclave' else counter['TMK'],'all_EMK_cpu_ns':counter['EMK'],'total_disjoint_cpu_ns':sum(counter.values()),'common_active_local_ns':active['common'],'TMK_active_local_ns':'N/A (not a member)' if role=='enclave' else active['TMK'],'all_EMK_active_local_ns':active['EMK'],'source_record_reference':[r['raw_reference'] for r in gdh if r['actor']==actor]})
                bycat={k:sum(r['cpu_thread_ns'] for r in gdh if r['category']==k) for k in ('common','TMK','EMK')};total=sum(bycat.values())
                setup_tx=[r for r in tx if r.get('stage')=='formation' and r['operation'] in ('subscribeWithDH','reservePublisherWithDH','registerEnclaveDH','commitGroupInformation','activateSetup')]
                objects=[r for r in records if r['kind']=='object' and r.get('stage')=='formation']
                row={**base,'common_cpu_ns':bycat['common'],'TMK_cpu_ns':bycat['TMK'],'all_EMK_cpu_ns':bycat['EMK'],'total_disjoint_cpu_ns':total,'setup_gas':sum(r['gas_used'] for r in setup_tx),'setup_calldata_bytes':sum(r['calldata_bytes'] for r in setup_tx),'setup_transaction_count':len(setup_tx),'mixed_formation_key_gas':sum(r['gas_used'] for r in setup_tx if r['operation'] in ('subscribeWithDH','reservePublisherWithDH')),'actual_enclave_DH_registrations':sum(r['operation']=='registerEnclaveDH' for r in setup_tx),'actual_member_DH_registrations':sum(r['operation'] in ('subscribeWithDH','reservePublisherWithDH') for r in setup_tx),'group_information_publications':sum(r['operation']=='published' for r in objects),'group_information_retrievals':sum(r['operation']=='retrieved' for r in objects),'group_information_unique_bytes':sum(r['stored_application_bytes'] for r in objects if r['operation']=='published'),'group_information_retrieved_application_bytes':sum(r['retrieved_application_bytes'] for r in objects if r['operation']=='retrieved'),'source_record_reference':[r['raw_reference'] for r in gdh+setup_tx+objects]}
                high_resolution={k:sum(r['active_local_wall_ns'] for r in gdh if r['category']==k) for k in ('common','TMK','EMK')} if all('active_local_wall_ns' in r for r in gdh) else None
                if high_resolution:row.update(common_active_local_ns=high_resolution['common'],TMK_active_local_ns=high_resolution['TMK'],all_EMK_active_local_ns=high_resolution['EMK'],total_active_local_ns=sum(high_resolution.values()))
                row['actual_operation_counts']=[{k:r[k] for k in ('operation','actor','role','count')} for r in records if r['kind']=='diagnostic_call_count' and r['measurement_family']=='GDH']
                put(rq,'GDH_Trials',row)
                for sheet in ('E3a_Publishers','E3b_Subscribers','Setup_Table'):
                    if sheet=='E3a_Publishers' and cfg['NS']!=1 or sheet=='E3b_Subscribers' and cfg['NRP']!=6 or sheet=='Setup_Table' and (cfg['NRP'],cfg['NS']) not in ((6,1),(30,1),(6,5)):continue
                    for k,v in row.items():
                        if k.endswith(('_active_local_ns','_gas','_bytes')):metric(rq,sheet,base,k,v,'ns' if k.endswith('_ns') else 'gas' if k.endswith('_gas') else 'bytes')
            if evidence and exp=='RQ2.2-evidence':
                for role in ('publisher','subscriber','enclave','SP'):
                    rows=[r for r in evidence if r['role']==role]
                    if not rows:continue
                    cpu=sum(r['cpu_thread_ns'] for r in rows);row={**base,'role':role,'computation_cpu_ns':cpu,'report_count':cfg['NRP'],'per_report_cpu_ns':cpu/cfg['NRP'],'amortized_ms_per_report':cpu/cfg['NRP']/1e6,'component_disjoint_cpu_ns':dict(sum((collections.Counter({r['operation']:r['cpu_thread_ns']}) for r in rows),collections.Counter())),'Algorithm1_included':False,'result_signing_included':False,'transfer_or_RPC_wait_included':False,'source_record_reference':[r['raw_reference'] for r in rows]}
                    wall=sum(r['active_local_wall_ns'] for r in rows) if all('active_local_wall_ns' in r for r in rows) else None
                    row.update(active_local_computation_ns=wall,amortized_ms_per_report=wall/cfg['NRP']/1e6 if wall is not None else None,actual_operation_counts=[{k:r[k] for k in ('operation','actor','role','count')} for r in records if r['kind']=='diagnostic_call_count' and r['measurement_family']=='evidence' and r['role']==role])
                    put(rq,'Evidence_Trials',row)
                    if role=='publisher':
                        sizes=[r for r in records if r['kind']=='evidence_size']
                        if sizes:put(rq,'Evidence_Trials',{**base,'row_type':'ACTUAL_SIZE_RECORDS','report_count':len(sizes),'individual_encrypted_report_bytes':[r['report_ciphertext_bytes'] for r in sizes],'original_matrix_encoding_bytes':[r['original_matrix_encoding_bytes'] for r in sizes],'signed_record_encoding_bytes':[r['publisher_signed_record_encoding_bytes'] for r in sizes],'SP_wire_bytes':[r['SP_wire_bytes'] for r in sizes],'aggregate_object_bytes':[r['stored_application_bytes'] for r in records if r['kind']=='object' and r['operation']=='published' and r.get('stage')=='evidence'],'actual_registration_gas':sum(r['gas_used'] for r in batches),'actual_registration_calldata_bytes':sum(r['calldata_bytes'] for r in batches),'source_record_reference':[r['raw_reference'] for r in sizes+batches]})
                    if role!='SP':metric(rq,'E3c_Evidence',{**base,'Experimental_Path':path+'/'+role},role+' amortized evidence computation',row['amortized_ms_per_report'],'ms/report')
        if rq=='RQ3' and d:
            ms=d.get('milestones',[]);active=[m.get('active_validation_seconds') for m in ms];gas=sum(r['gas_used'] for r in validtx) if validtx else None
            elapsed=sum(active) if active and all(x is not None for x in active) else None
            primary=[e for e in d.get('events',[]) if e.get('operation')=='subscriber_Algorithm1']
            primary_seconds=sum((e['end_ns']-e['start_ns'])/1e9 for e in primary) if primary else None
            if path=='TPV-V':primary_seconds=sum(event['seconds'] for row in d.get('worker_events',[]) for event in row['events'] if event['operation']=='Algorithm1')
            row={**base,'complete_validation_gas':gas,'active_validation_seconds':elapsed,'primary_computation_seconds':primary_seconds,'actual_terminal_receipts':len(validtx),'primary_submission_gas':sum(r['gas_used'] for r in validtx if r['operation'] in ('subscriber_claim','TPV_primary_terminal_result')),'independent_verifications':d.get('mandatory_verifications','N/A'),'maximum_validation_transaction_gas':max((r['gas_used'] for r in validtx),default=None),'ordinary_or_correction_receipts':[r['raw_reference'] for r in validtx if r['operation']!='subscriber_claim'],'milestones':ms,'source_record_reference':[r['raw_reference'] for r in validtx]+[str(folder/'execution.json')]}
            put(rq,'Workflow_Events',row)
            for index,m in enumerate(ms):
                e=m['epoch'];rt=[r for r in validtx if r.get('epoch')==e]
                if path=='TPV-V':rt=sorted(validtx,key=lambda r:r['end_ns'])[index:index+1]
                verification_start=next((x['at'] for x in d.get('events',[]) if x.get('event')=='independent_verification_started' and x.get('epoch_index')==e),None)
                verification_end=m.get('independent_verification_completed_at')
                upper=ms[index+1]['ready'] if index+1<len(ms) else float('inf')
                cpu=[x for x in primary if m['ready']<=x['start_ns']/1e9<upper]
                put(rq,'Validation_Trials',{**base,'epoch':e,'complete_validation_gas':sum(r['gas_used'] for r in rt) if rt else None,'active_validation_seconds':m.get('active_validation_seconds'),'primary_computation_seconds':sum((x['end_ns']-x['start_ns'])/1e9 for x in cpu) if cpu else primary_seconds if len(ms)==1 else 'UNAVAILABLE','primary_computation_scope':'Subscriber/primary-enclave Algorithm1 wall span; on-chain isolated EVM computation is N/A','independent_verification_inclusive_seconds':verification_end-verification_start if verification_start is not None and verification_end is not None else 'N/A' if path in ('MOCV','TPV-V') else 'UNAVAILABLE','verification_completed_at':verification_end,'terminal_path':'atomic correction' if m.get('corrected') else 'ordinary finalization' if path.startswith('HDVS') else 'mandatory primary result','actual_receipt_references':[r['raw_reference'] for r in rt]})
            if exp=='RQ3-reference-confirmations':put(rq,'Feasibility',{**row,'actual_constrained_status':'PASS','profile':cfg.get('profile'),'cap':16777216,'selected_seed':meta.get('dataset_seed'),'sampled_max_transaction_gas':cfg.get('selected_extended_max_gas'),'receipt_hash':[r['transaction_hash'] for r in validtx]})
            if cfg['NE']>1:put(rq,'Mixed_Tasks',{**row,'epochs':cfg['NE'],'actual_disputed_epochs':[m['epoch'] for m in ms if m.get('corrected')],'actual_cumulative_validation_gas':gas,'actual_cumulative_active_seconds':elapsed})
            for sheet,value,unit in (('E4a_Volume_Gas',gas,'gas'),('E4b_Publishers_Gas',gas,'gas'),('E4c_Volume_Time',elapsed,'seconds'),('E4d_Publishers_Time',elapsed,'seconds'),('Feasibility_Table',row['maximum_validation_transaction_gas'],'gas')):
                if sheet in ('E4a_Volume_Gas','E4c_Volume_Time') and cfg['NRP']!=6 or sheet in ('E4b_Publishers_Gas','E4d_Publishers_Time') and cfg['n']!=50:continue
                if exp=='RQ3-scalability' or exp=='RQ3-reference-confirmations' and sheet=='Feasibility_Table':metric(rq,sheet,base,'maximum individual validation gas' if sheet=='Feasibility_Table' else 'cumulative validation',value,unit)
            if cfg['NE']>1:
                for sheet,value,unit in (('E5a_Rate_Gas',gas,'gas'),('E5b_Rate_Time',elapsed,'seconds')):metric(rq,sheet,base,'actual cumulative validation',value,unit)
        if rq=='RQ4' and d:
            ms=d.get('milestones',[])
            # HDVS explicit batch observations; MOCV actual transformed-evidence
            # receipts; TPV-D actual sequential ingress and recipient delivery.
            if path=='MOCV':submission=[r for r in tx if r.get('stage')=='transformed_evidence']
            elif arch=='TPV-D' or 'Sequential_HPKE' in path:submission=[r for r in tx if r['operation']=='publisher_evidence_transaction']
            else:submission=[r for r in tx if r.get('stage')=='evidence']
            times=[m.get('submission_seconds',m['frozen']-m['ready'] if 'frozen' in m else None) for m in ms]
            submission_seconds=d.get('submission_seconds',sum(times) if times and all(v is not None for v in times) else None)
            L=d.get('L_all_seconds',ms[0].get('L_all_seconds') if ms else None)
            utilization=ms[0].get('initial_use_all_seconds',max((u['used_at'] for u in ms[0].get('uses',[])),default=ms[0].get('frozen',0))-ms[0]['frozen'] if 'frozen' in ms[0] else None) if ms else None
            row={**base,'submission_seconds':submission_seconds,'L_all_seconds':L,'initial_use_all_seconds':d.get('all_utilization_seconds',utilization),'submission_gas':sum(r['gas_used'] for r in submission) if submission else None,'submission_transactions':len(submission),'logical_files':sum(r['kind']=='object' and r['operation']=='published' and r.get('stage') not in ('formation','setup') for r in records),'per_recipient_completion':d.get('deliveries',[m.get('uses',[]) for m in ms]),'source_record_reference':[r['raw_reference'] for r in submission]+[str(folder/'execution.json')]}
            for sheet in ('Publisher_Scalability','Subscriber_Scalability'):
                if exp not in ('RQ4-scalability','DEVELOPMENT_READINESS'):continue
                if sheet=='Publisher_Scalability' and cfg['NS']!=1 or sheet=='Subscriber_Scalability' and cfg['NRP']!=6:continue
                put(rq,sheet,row)
                for name in ('submission_seconds','initial_use_all_seconds','L_all_seconds','submission_gas','submission_transactions'):metric(rq,sheet,base,name,row[name],'gas' if name.endswith('_gas') else 'count' if name.endswith('_transactions') else 'seconds')
            if cfg.get('mode')=='fixed_total':
                put(rq,'Epoch_Schedules',{**row,'total_rows':cfg['total_rows'],'columns':cfg['n'],'rows_per_epoch':cfg['m'],'task_submission_gas':row['submission_gas'],'task_submission_transactions':row['submission_transactions'],'first_epoch_L_all_seconds':L})
                for name in ('submission_gas','submission_transactions','L_all_seconds'):metric(rq,'Epoch_Schedules',base,name,row[name],'gas' if name.endswith('_gas') else 'count' if name.endswith('_transactions') else 'seconds')
            for m in ms:put(rq,'Epoch_Events',{**base,**m,'source_record_reference':str(folder/'execution.json')+'#milestones'})
            for r in records:
                if r['kind']=='object':put(rq,'Shared_Evidence',{**base,**r,'source_record_reference':r['raw_reference']})
        # Always retain actual operational timings/bytes under their own labels.
        if rq=='RQ4':
            for row in d.get('worker_events',[]):
                for event in row.get('ipfs',[]):put(rq,'IPFS_Trials',{**base,**event,'scope':'actual retained worker-side Kubo operation','source_record_reference':str(folder/'execution.json')+'#worker_events'})
    # References have no independent measured-trial identity and are never pooled
    # with current formal observations or promoted to hardware attestation.
    if root:
        roots=list(root) if isinstance(root,(list,tuple)) else [root]
        for marker in sorted(file for folder in roots for file in Path(folder).rglob('reference_failure_complete.json')):
            value=json.loads(marker.read_text());attempt=marker.parent/value['failed_attempt'];meta=json.loads((attempt/'identity.json').read_text());cfg=config(meta)
            if not development and meta['observation_class']!='FORMAL':continue
            rows=[json.loads(line) for p in attempt.glob('records-*.jsonl') for line in p.read_text().splitlines()];tx=[r for r in rows if r['kind']=='transaction']
            row={'trial_id':meta['trial_id'],'configuration_id':meta['workload_configuration_id'],'Architecture':meta['architecture'],'Experimental_Path':meta['experimental_path'],'observation_class':meta['observation_class'],'status':value['status'],'actual_constrained_status':'GAS_LIMIT_FAILURE','selected_seed':value['dataset_seed'],'source_record_reference':str(marker),'failed_operation':tx[-1].get('operation','UNAVAILABLE') if tx else 'UNAVAILABLE','gas_consumed_before_failure':sum(r['gas_used'] for r in tx if r.get('gas_used') is not None),'counts_as_successful_protocol_trial':False,**{k:cfg.get(k) for k in ('NRP','NS','NE','m','n')}}
            put('RQ3','Feasibility',row);put('RQ3','Feasibility_Table',{**row,'row_type':'ACTUAL_CONSTRAINED_FAILURE'})
        for file in sorted(file for folder in roots for file in Path(folder).glob('_references/*/reference.json')):
            r=json.loads(file.read_text());historical=r['source_data'];base={'trial_id':r['trial_id'],'observation_class':r['observation_class'],'source_record_reference':str(file),'new_measurements':0}
            if 'records' in historical:
                for observation in historical['records']:put('RQ2','Attestation',{**base,**observation,'provenance_limitation':r['reference'].get('limitation')})
            else:put('RQ4','Batch_Comparison',{**base,'reference_verification':historical,'interpretation':'Reused labelled development functional evidence, not a new timing campaign.'})
    for (rq,sheet,experiment,cid,arch,path,source,name,unit),values in figures.items():
        xs=[v[0] for v in values];q1,q3=quantile(xs,.25),quantile(xs,.75)
        dimensions=dict(values[0][3])
        if rq=='RQ2' and sheet=='E3c_Evidence':
            dimensions['matrix_columns']=dimensions.pop('n')
            dimensions['n']=len(xs)
        put(rq,sheet,{'row_type':'STATISTICAL_SUMMARY','experiment_id':experiment,'configuration_id':cid,'Architecture':arch,'Experimental_Path':path,'source_sha256':source,'metric':name,'unit':unit,'n':len(xs),'mean':statistics.mean(xs),'median':statistics.median(xs),'Q1':q1,'Q3':q3,'IQR':q3-q1,'minimum':min(xs),'maximum':max(xs),'source_trial_ids':[v[1] for v in values],'source_record_references':[v[2] for v in values],**dimensions})
    return dict(coverage)
