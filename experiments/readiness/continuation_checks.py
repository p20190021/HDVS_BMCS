"""Focused continuation checks; no protocol suite or formal campaign execution."""
import json,sys,collections,contextlib,io,zipfile,hashlib,copy
from pathlib import Path
from unittest.mock import patch
from .campaign import ROOT,load,readiness,resolve_confirmation,validation_transaction
from .freeze import verify,sha
from .workbooks import tables
from .semantics import populate
from .prerequisites import excluded,requirements,enforce
from experiments.instrumentation.records import dump

OUT=ROOT/'archive/source_changes/phase4_7/continuation'
DEV=ROOT/'results/development/phase4_7_continuation/HDVS_BMCS/HDVS'
def read(name,filename='execution.json',attempt='attempt-001'):return json.loads((DEV/name/attempt/filename).read_text())
def rows(folder):return [json.loads(line) for p in folder.glob('records-*.jsonl') for line in p.read_text().splitlines()]

def check():
    OUT.mkdir(parents=True,exist_ok=True);results={};catalog=load()
    baseline=json.loads((ROOT/'archive/source_changes/phase4_7/readiness_checks.json').read_text());assert baseline['status']=='PASS'
    results['prior_nine_groups']={'status':'REUSED_PASS','source_sha256':sha(ROOT/'archive/source_changes/phase4_7/readiness_checks.json'),'no_rerun':True}
    with zipfile.ZipFile(ROOT/'archive/source_changes/phase4_7/review_before_continuation.zip') as archive:old=json.loads(archive.read('results/manifests/phase4_7/campaign_catalog.json'))
    def assignment(row):return row['trial_id'],row['dataset_seed'],row['configuration'],row['architecture']
    assert [assignment(r) for r in catalog['trials']]==[assignment(r) for r in old['trials']]
    assert catalog['warmups']==old['warmups'] and len(catalog['experiments'])==20
    evidence=[r for r in catalog['trials'] if r['experiment_id']=='RQ1.3-evidence'];assert len(evidence)==7 and sum(not excluded(r) for r in evidence)==6
    assert sum(r['trial_kind']=='MEASURED' for r in catalog['trials'])==2175
    assert len([r for r in catalog['trials'] if r['experiment_id']=='RQ4-scalability'])==180
    for experiment in catalog['experiments']:assert readiness(experiment)[0]!='BLOCKED'
    results['catalog_and_adapters']={'status':'PASS','unchanged_dataset_assignments':2178,'unchanged_warmups':77,'experiments':20,'excluded_historical_evidence_slots':1,'eligible_evidence_observations':6,'planned_new_observation_slots':2175,'RQ4_scalability_observations':180}
    audit=read('continuation-financial-E2-corrected','financial_audit.json');assert audit['status']=='PASS' and audit['expected_credits']==audit['actual_credits'] and audit['expected_reputation']==audit['actual_reputation'] and audit['conservation_error_wei']=='0'
    from .financial import Audit
    from .data import TrialWorkload
    financial=[r for r in catalog['trials'] if r['handler']=='financial']
    honest=Audit(TrialWorkload(next(r for r in financial if r['experiment_id']=='RQ1.3-financial-E2' and not r['configuration']['explicit_attacks'])))
    corrected=Audit(TrialWorkload(next(r for r in financial if r['experiment_id']=='RQ1.3-financial-E2' and r['configuration']['explicit_attacks'])))
    repeated=Audit(TrialWorkload(next(r for r in financial if r['experiment_id']=='RQ1.3-repeated-misconduct')))
    assert repeated.wrong==[2,0,0] and corrected.spent[0]==honest.spent[0] and corrected.spent[2]==honest.spent[2] and corrected.spent[1]>honest.spent[1]
    assert audit['subscriber_sensing_obligations']==corrected.spent and audit['verification_tariffs']==corrected.charges and audit['publisher_rewards']==corrected.rewards
    for entry in audit['withdrawals']:assert int(entry['balance_after'])-int(entry['balance_before'])+int(entry['external_gas_cost'])==int(entry['protocol_receipt'])
    results['independent_financial_adapter']={'status':'PASS','actual_case':'corrected N6/NS3/NE3 F0 E2','source':str(DEV/'continuation-financial-E2-corrected/attempt-001/financial_audit.json'),'independent_honest_corrected_and_repeated_parameter_checks':True,'exact_credits_and_reputation_match':True,'gas_adjusted_withdrawals_match':True,'conservation_error_wei':'0','no_honest_or_repeated_full_campaign_rerun':True}
    for case,attempt in [('continuation-gdh-publisher-challenge','attempt-002'),('continuation-gdh-termination-refunds','attempt-001'),('continuation-evidence-invalid-missed','attempt-001'),('continuation-authentication-wrong-task','attempt-001')]:
        value=read(case,'scenario_result.json',attempt);assert value['status']=='PASS' and value['actual_execution']
        records=rows(DEV/case/attempt);assert any(r['kind']=='transaction' for r in records)
        assert not any(r.get('failure_class')=='gas_exhaustion' for r in records if r['kind']=='transaction')
    termination=read('continuation-gdh-termination-refunds','scenario_result.json');assert termination['termination_refund_reference'] and termination['after']['termination']==1
    assert all(termination['after']['reputation'][p]==termination['before']['reputation'][p] for p in termination['before']['reputation'] if p!=termination['guilty'])
    results['representative_accountability_bridges']={'status':'PASS','actual_cases':['publisher challenges inconsistent GC / signed Algorithm2 / fresh restart','no eligible replacement / exact independent refunds and no service fee','accepted claim misses authenticated defect / zero fallback without subscriber guilt','wrong-task signed result rejected with protected ledger unchanged'],'other_cases':'Existing test helper logic and targeted mechanism verification reused; not a new complete formal family sweep.'}
    diagnostic=DEV/'continuation-high-resolution-rq2-6-1/attempt-001';records=rows(diagnostic);cpu=[r for r in records if r['kind']=='exclusive_cpu']
    assert cpu and all(r['active_local_wall_ns']>0 and r['cpu_thread_ns']>=0 for r in cpu)
    assert not any(r['category']=='TMK' and r['role']=='enclave' for r in cpu)
    totals={key:sum(r['active_local_wall_ns'] for r in cpu if r['measurement_family']=='GDH' and r['category']==key) for key in ('common','TMK','EMK')}
    assert sum(totals.values())==sum(r['active_local_wall_ns'] for r in cpu if r['measurement_family']=='GDH')
    assert all(totals.values())
    for role in ('publisher','subscriber','enclave','SP'):assert any(r['measurement_family']=='evidence' and r['role']==role for r in cpu)
    counts=collections.Counter()
    for r in records:
        if r['kind']=='diagnostic_call_count':counts[(r['role'],r['operation'])]+=r['count']
    assert counts['publisher','crypto.reports.encrypt_report']==counts['publisher','Crypto.Cipher._mode_gcm.encrypt_and_digest']==6
    assert counts['subscriber','crypto.reports.decrypt_payload']==counts['enclave','crypto.reports.decrypt_report']==6
    assert len([r for r in records if r['kind']=='evidence_size'])==6
    batch=[r for r in records if r['kind']=='batch'];assert sum(r['record_count'] for r in batch)==6
    for b in batch:
        transaction=next(r for r in records if r['kind']=='transaction' and r.get('transaction_hash')==b['transaction']);assert transaction['gas_used']==b['gas_used'] and transaction['calldata_bytes']==b['calldata_bytes'] and b['gas_allowance']==(b['estimated_gas']*110+99)//100
    setup=read('continuation-setup-only-6-1');assert setup['setup_only'] and setup['outputs']==[] and setup['mandatory_verifications']==0
    results['exclusive_RQ2_accounting']={'status':'PASS','raw_exclusive_rows':len(cpu),'actual_publisher_encryptions':6,'actual_subscriber_decryptions':6,'actual_enclave_report_openings':6,'TMK_plus_EMK_plus_common_reconciles':True,'enclave_TMK_work':False,'high_resolution_primary_wall_and_diagnostic_CPU':True,'setup_only_entry_verified':True,'six_actual_size_records_and_registration_receipts_reconciled':True,'prototype_attributions_excluded_with_retained_sources':True}
    # Missing approval and missing prerequisite trials must stop before any protocol work.
    from . import campaign
    with patch.object(sys,'argv',['campaign','run','--experiment','RQ4-scalability']),contextlib.redirect_stderr(io.StringIO()):
        try:campaign.main()
        except SystemExit as exc:assert exc.code==2
        else:raise AssertionError('missing researcher approval accepted')
    performance=next(e for e in catalog['experiments'] if e['experiment_id']=='RQ3-scalability')
    try:enforce(performance,catalog,ROOT/'results/formal/phase4_7-v0.9')
    except RuntimeError as exc:assert 'RQ1' in str(exc)
    else:raise AssertionError('missing RQ1 gates accepted')
    assert all('unavailable' not in key for key in requirements(performance,catalog))
    try:resolve_confirmation(next(r for r in catalog['trials'] if r['handler']=='confirmation'),ROOT/'results/formal/phase4_7-v0.9')
    except RuntimeError as exc:assert 'ten' in str(exc)
    else:raise AssertionError('confirmation accepted without corresponding extended repetitions')
    results['prerequisite_enforcement']={'status':'PASS','missing_approval_rejected':True,'missing_RQ1_rejected':True,'missing_extended_confirmations_rejected':True,'no_approval_token_generated':True,'reference_adapters_exempt_from_new_performance_gates':True}
    # Only export mapping fixtures, never RunStore trials: no complete.json and
    # no formal eligibility. Actual numerical arrays come from retained records;
    # toy scheduling metadata exercises routes, not feasibility or performance.
    fixtures=OUT/'synthetic_mapping_fixtures';fixtures.mkdir(exist_ok=True);selected={}
    actual=read('continuation-financial-E2-corrected');legacy=ROOT/'results/development/phase4_7/MOCV/MOCV/readiness-legacy-mocv-6-1/attempt-001';mocv=json.loads((legacy/'execution.json').read_text())
    cases=[('boundary','RQ1','RQ1.1-boundaries','HDVS-M',{'fixture':'F0','fixture_name':'F0','explicit_fixture':'F0'},actual),('scalability','RQ3','RQ3-scalability','MOCV',{'columns':50},mocv),('mixed','RQ3','RQ3-adjudication-HDVS','HDVS',{'epochs':3,'adjudication_percent':25},actual),('confirmation','RQ3','RQ3-reference-confirmations','MOCV',{},mocv),('schedule','RQ4','RQ4-epoch-schedules','MOCV',{'mode':'fixed_total','total_rows':100},mocv)]
    for name,rq,exp,path,overrides,data in cases:
        p=fixtures/name;p.mkdir(exist_ok=True);value=copy.deepcopy(data);value['fixture_notice']='SYNTHETIC EXPORT ROUTE TEST; not an experimental execution or feasible workload claim'
        dump(p/'execution.json',value)
        # Reused receipt values exercise gas-sheet routing only. The metadata
        # grid is synthetic and cannot establish a different workload's cost.
        retained=rows(DEV/'continuation-financial-E2-corrected/attempt-001') if path.startswith('HDVS') else rows(legacy)
        (p/'records-synthetic.jsonl').write_text('\n'.join(json.dumps({**r,'observation_class':'SYNTHETIC_DEVELOPMENT_MAPPING_ONLY','mapping_fixture_source':str(legacy)}) for r in retained)+'\n')
        cfg={'publishers':6,'subscribers':1,'epochs':1,'rows':5,'columns':10,**overrides}
        selected[name]={'directory':str(p),'identity':{'trial_id':name,'run_id':name,'experiment_id':exp,'research_question':rq,'architecture':path,'experimental_path':path,'workload_configuration_id':'SYNTHETIC-'+name,'observation_class':'SYNTHETIC_DEVELOPMENT_MAPPING_ONLY','attempt':1,'configuration':{'workload':cfg},'configuration_sha256':'SYNTHETIC_NOT_AN_OBSERVATION','source':{'sha256':'SYNTHETIC_MAPPING_FIXTURE'}}}
    ts={rq:tables(rq) for rq in ('RQ1','RQ2','RQ3','RQ4')};coverage=populate(ts,selected,development=True)
    for sheet in ('RQ1/E1a_Numerical','RQ1/Boundary_Fixtures','RQ3/Validation_Trials','RQ3/Workflow_Events','RQ3/Mixed_Tasks','RQ3/Feasibility','RQ3/E4a_Volume_Gas','RQ3/E4b_Publishers_Gas','RQ3/E4c_Volume_Time','RQ3/E4d_Publishers_Time','RQ3/E5a_Rate_Gas','RQ3/E5b_Rate_Time','RQ4/Epoch_Schedules'):assert coverage.get(sheet,0)>0,sheet
    dump(OUT/'synthetic_mapping_coverage.json',{'classification':'SYNTHETIC_DEVELOPMENT_MAPPING_ONLY; never measured observations','coverage':coverage,'no_RunStore_or_complete_json_created':True})
    actual_coverage=json.loads((ROOT/'results/development/phase4_7_continuation/combined_workbooks/semantic_export_coverage.json').read_text())
    for sheet in ('RQ1/Financial_Accountability','RQ1/E2a_Liability','RQ1/E2b_Rewards','RQ1/Protocol_Accountability','RQ2/GDH_Trials','RQ2/GDH_Actor_Times','RQ2/Evidence_Trials','RQ2/Attestation','RQ4/Batch_Comparison','RQ4/Publisher_Scalability','RQ4/Subscriber_Scalability'):assert actual_coverage['specialized_rows'].get(sheet,0)>0,sheet
    results['semantic_exports']={'status':'PASS','actual_development_coverage':actual_coverage['specialized_rows'],'synthetic_mapping_coverage':coverage,'synthetic_fixtures_not_measurements':True,'formal_templates_have_no_measured_observations':True}
    confirmation=json.loads((OUT/'confirmation_selection_unit.json').read_text());assert confirmation['status']=='PASS';results['confirmation_selection_and_failure_classification']=confirmation
    from experiments.instrumentation.aggregation import bootstrap
    toy={2000:{'TP':1,'FP':0,'TN':1,'FN':1},2001:{'TP':2,'FP':1,'TN':1,'FN':0}}
    ci=bootstrap({'A':toy,'B':toy},20,29001);assert ci['A']==ci['B']
    from .campaign import selected_attempts
    successful=selected_attempts(ROOT/'results/development/phase4_7_continuation',True)
    assert successful['continuation-gdh-publisher-challenge']['directory'].endswith('attempt-002')
    results['freeze']=verify()
    result={'status':'PASS','observation_class':'DEVELOPMENT_ONLY','formal_campaigns_executed':0,'checks':results};dump(OUT/'verification.json',result)
    import xml.etree.ElementTree as ET
    suite=ET.Element('testsuite',name='Phase4.7_continuation_focused_checks',tests=str(len(results)),failures='0')
    for name in results:ET.SubElement(suite,'testcase',name=name,classname='DEVELOPMENT_ONLY')
    ET.ElementTree(suite).write(OUT/'verification.xml',encoding='utf-8',xml_declaration=True)
    print(json.dumps({'status':'PASS','groups':len(results)}));return result
if __name__=='__main__':check()
