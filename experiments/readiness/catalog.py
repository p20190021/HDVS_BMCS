"""Exact v0.9 planned workloads; generation never executes a protocol trial."""
import json,hashlib,random,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'results/manifests/phase4_7'
sys.path.insert(0,str(ROOT/'src'))
AUTH=ROOT/'config/public_profile.json'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def build():
    OUT.mkdir(parents=True,exist_ok=True);experiments=[];trials=[]
    def add(id,rq,handler,paths,configs,seeds,figures,sheets,boundary,repetitions=None,notes=''):
        row={'experiment_id':id,'RQ':rq,'handler':handler,'architectures':paths,'configurations':configs,'figures_tables':figures,'workbook':rq+'_Results.xlsx','sheets':sheets,'measurement_boundary':boundary,'repetitions':repetitions,'notes':notes,'status':'PREPARED_UNEXECUTED','runner':'python -m experiments.readiness.campaign run --experiment '+id+' --approval-file APPROVAL.json'}
        for i,cfg in enumerate(configs):
            ss=seeds(i) if callable(seeds) else seeds
            base=list(paths);random.Random(91600+i).shuffle(base)
            for iteration,seed in enumerate(ss):
                order=base[iteration%len(base):]+base[:iteration%len(base)]
                for path in order:
                    config_id=id+'-c'+str(i);trial_id=config_id+'-'+path+'-i'+str(iteration)
                    trials.append({'experiment_id':id,'RQ':rq,'trial_id':trial_id,'configuration_id':config_id,'architecture':path,'handler':handler,'iteration':iteration,'dataset_seed':seed,'configuration':cfg,'paired_workload_id':config_id+'-seed'+str(seed),'trial_kind':'MEASURED','observation_class':'FORMAL','status':'NOT_RUN','source_freeze':'archive/source_changes/phase4_7/architecture_freeze.json'})
        row['planned_measured_runs']=sum(t['experiment_id']==id for t in trials);experiments.append(row)
    base={'publishers':6,'subscribers':1,'epochs':1,'rows':5,'columns':10,'sigma':1,'smt':5000,'mtv':6666,'candidates':6}
    add('RQ1.1-seeded','RQ1','numerical',['HDVS-M','MOCV'],[{**base,'publishers':N,'candidates':N,'columns':n,'fixture':'numerical'} for N,n in ((6,10),(6,50),(12,10))],list(range(1000,1020)),['E1a','numerical prose'],['Numerical_Equivalence','E1a_Numerical'],'Actual subscriber/enclave/Solidity outputs vs independent original Fraction oracle; no timing claim',20,'60 cohorts; HDVS supplies two actual numerical paths; MOCV supplies Solidity; independent reference is the fourth output, not another protocol task.2400 publisher-row comparisons per implementation before boundaries.')
    from experiments.instrumentation.workloads import boundary_fixtures
    cases=[{'fixture_name':'F0','fixture':'F0'}]+[{'fixture_name':c['name'],'explicit_originals':c['originals'],'rows':len(c['originals'][0]),'columns':len(c['originals'][0][0]),'sigma':c['sigma'],'smt':c['smt'],'mtv':c['mtv']} for c in boundary_fixtures()]
    add('RQ1.1-boundaries','RQ1','boundary',['HDVS-M','MOCV'],[{**base,**c} for c in cases],[None],['E1a','numerical prose'],['Boundary_Fixtures','Numerical_Equivalence'],'F0 plus16 deterministic cases, legitimate common-mask protocol; low-level encoding bounds separate',1)
    effect=[{**base,'amplitude':0,'affected':0}]+[{**base,'amplitude':a,'affected':k} for k in (1,2) for a in (1,2,3,4,8)]
    add('RQ1.2-effectiveness','RQ1','relation',['HDVS-relation'],effect,list(range(2000,2100)),['E1b','E1c'],['Validation_Effectiveness','E1b_Recall','E1c_FPR'],'Isolated production transform/relation and independent oracle; real valid synthetic masks; no full task per condition',100,'1100 cohorts/33000 publisher-row observations; shared clean control;2000 whole-cohort bootstrap resamples seed29001.')
    add('RQ1.2-plausible','RQ1','plausible',['HDVS-relation'],[base],list(range(3000,3100)),['limitation prose'],['Validation_Effectiveness'],'Same latent/noise law, designated fabricated publisher; provenance cannot be inferred from numerical consistency',100)
    claims=[{**base,'subscribers':3,'fixture':'accountability','mutation':k,'adjudication_percent':0 if k=='honest' else 100} for k in ('honest','score','acceptance','invalidity')]
    add('RQ1.3-accepted-claims','RQ1','hdvs', ['HDVS'],claims,list(range(4000,4010)),['accountability prose'],['Protocol_Accountability'],'40 accepted claims:10 honest/30 incorrect; actual mandatory verification/correction/terminal states; no subscriber cooperation after posting required',10)
    add('RQ1.3-financial-E2','RQ1','financial',['HDVS'],[{**base,'subscribers':3,'epochs':3,'fixture':'F0','explicit_attacks':x} for x in ([],[1])],[None],['E2a','E2b'],['Financial_Accountability','E2a_Liability','E2b_Rewards'],'Actual complete paired tasks, integer/rational obligations, payments/refunds/reputation; external gas separate',1)
    add('RQ1.3-repeated-misconduct','RQ1','financial',['HDVS'],[{**base,'subscribers':3,'epochs':4,'fixture':'F0','explicit_attacks':[0,3]}],[None],['financial prose'],['Financial_Accountability'],'Same subscriber wrong twice; actual sequential state, financial reference and saturation guards',1)
    for family,names in [('gdh',['publisher_GC_fault','subscriber_GC_fault','SP_GC_fault','false_publisher','false_subscriber','no_replacement_termination']),('evidence',['cross_publisher_access','copied_ciphertext','stale_report','invalid_alleged','invalid_missed','non_authoritative','unavailable']),('authentication',['wrong_signer','wrong_task','wrong_epoch','wrong_attempt','wrong_claim','unauthorized_caller','replayed_correction','duplicate_settlement'])]:
        add('RQ1.3-'+family,'RQ1','guard',['HDVS'],[{**base,'subscribers':3,'scenario':x,'family':family} for x in names],[None],['accountability prose'],['Protocol_Accountability','Financial_Accountability'],'One distinct deterministic scenario; shared positive controls; actual evaluated operation denominators, not attack probability',1,'Unavailable scenarios are prepared only, never executed during readiness. Existing fixture/regression coverage reused; no Cartesian campaign.')
    scalable=[{**base,'publishers':n,'candidates':n} for n in (6,12,18,24,30)]+[{**base,'subscribers':s} for s in (2,3,4,5)]
    add('RQ2.1-GDH','RQ2','setup',['HDVS'],scalable,lambda i:list(range(50000+10*i,50010+10*i)),['E3a','E3b','Setup_Table'],['GDH_Trials','GDH_Actor_Times','E3a_Publishers','E3b_Subscribers','Setup_Table'],'Disjoint actor-local common/TMK/all-EMK computation; actual setup receipts, group bytes/retrievals; wait/RPC separate',10,'90 honest setup attempts; reference6/1 reused between directions. Detailed diagnostics confined to setup, not latency comparisons.')
    volumes=[{**base,'columns':n} for n in (10,50,200)]
    add('RQ2.2-evidence','RQ2','evidence',['HDVS'],volumes,lambda i:list(range(51000+10*i,51010+10*i)),['E3c'],['Evidence_Trials','E3c_Evidence'],'Per-role cohort-local evidence computation/6, excluding Algorithm1/result signing/RPC/IPFS waits; SP separate',10,'30 independent epochs/180 reports; records may be reused only with exact matching scope and independent trial identity.')
    add('RQ2.3-attestation','RQ2','historical_attestation',['historical'],[{'classification':'HISTORICAL_OR_DERIVED','reuse_K':[1,5,10,20]}],[None],['attestation prose'],['Attestation'],'Established genuine proof/receipt hashes; historical versions separate, derived registration/K; no proof generation',1,'Not a new measured registration or proving campaign; historical measurements retain provenance/classification.')
    e4=[{**base,'columns':n,'profile':'extended-local'} for n in (10,50,200)]+[{**base,'publishers':N,'candidates':N,'columns':50,'profile':'extended-local'} for N in (12,18,24,30)]
    paths=['MOCV','TPV-V','HDVS-M','HDVS-A']
    add('RQ3-scalability','RQ3','validation',paths,e4,lambda i:list(range(60000+10*i,60010+10*i)),['E4a','E4b','E4c','E4d','Feasibility_Table'],['Validation_Trials','Workflow_Events','E4a_Volume_Gas','E4b_Publishers_Gas','E4c_Volume_Time','E4d_Publishers_Time'],'Frozen evidence to terminal disposition; HDVS includes actual mandatory verification and normal finalization or atomic correction; setup/evidence/settlement excluded',10,'7 unique workloads x4 paths x10=280 observations; shared6/250 point measured once. Extended profile common to all paths.')
    add('RQ3-reference-confirmations','RQ3','confirmation',paths,[{**c,'profile':'reference-cap','select_seed':'largest_observed_transaction_after_extended_trials'} for c in e4],[None],['Feasibility_Table'],['Feasibility'],'28 actual complete constrained path confirmations; choose measured max-gas seed after trials; no estimated success',1)
    rates=[{**base,'epochs':20,'adjudication_percent':p,'profile':'extended-local'} for p in (0,5,25,50,100)]
    add('RQ3-adjudication-HDVS','RQ3','hdvs',['HDVS'],rates,list(range(64000,64010)),['E5a','E5b'],['Mixed_Tasks','E5a_Rate_Gas','E5b_Rate_Time'],'Actual20-epoch tasks; sum actual epoch gas/active intervals; nested mismatch sets; no extrapolated rates',10)
    add('RQ3-adjudication-references','RQ3','validation',['MOCV','TPV-V'],[{**base,'epochs':20,'profile':'extended-local'}],list(range(64000,64010)),['E5a','E5b'],['Mixed_Tasks','E5a_Rate_Gas','E5b_Rate_Time'],'20 actual baseline epochs per seed, reused constant across rates, no fictitious subscriber misconduct',10,'Together50HDVS+20baseline=70 paths/1400 actual epoch-path observations.')
    add('RQ4-scalability','RQ4','delivery',['HDVS','TPV-D'],scalable,lambda i:list(range(72000+10*i,72010+10*i)),['E6','E7','mechanism prose'],['Submission_Components','Validation_Components','Delivery_Components','Batch_Transactions','Publisher_Scalability','Subscriber_Scalability','TPV_Delivery'],'Prepared keys/masks; complete submission then concurrent initial use; official claim/independent verifier/settlement separate',10,'Exactly9 unique configurations/90 measured runs per architecture/180 total. E6/E7 precise panel mapping awaits researcher approval after measurements; no old lifecycle panels.')
    add('RQ4-epoch-schedules','RQ4','schedule',['HDVS','MOCV'],[{**base,'epochs':ne,'mode':'fixed_total','total_rows':100,'rows':100//ne} for ne in (1,5,10,20)],list(range(74000,74010)),['E6','E7'],['Epoch_Schedules','Epoch_Events','Shared_Evidence'],'Actual chronological partitions of one100x10 original cohort; first-epoch L_all one observation per task; actual task submission totals, no settlement comparison',10,'80 task paths before valid reuse. Not interchangeable with RQ3 extended-profile rate trials without matching profile/boundaries.')
    add('RQ4-batching-IPFS','RQ4','retained_batching',['HDVS'],[{'source':'archive/source_changes/phase4_6D/verification.json','default_policy':'largest fit,10% margin'}],[None],['mechanism prose'],['Batch_Comparison','IPFS_Trials','Batch_Transactions'],'Reuse verified A-D functional records; IPFS resources also taken from actual RQ4 trials; no new timed singleton campaign',0)
    # Historical/derived/readiness reuse slots are not new measured formal trials.
    for t in trials:
        if t['configuration'].get('scenario')=='unavailable':
            t.update(trial_kind='EXCLUDED_HISTORICAL',observation_class='EXCLUDED',status='EXCLUDED_BY_RESEARCHER',exclusion_reason='Confirmed continuation decision: outside availability assumptions; no execution, observation, statistic or success-rate denominator; no replacement.')
        if t['handler'] in ('historical_attestation','retained_batching'):t['trial_kind']='REFERENCE_ONLY';t['observation_class']='HISTORICAL_OR_REUSED'
        if t['handler']=='confirmation':t['dataset_seed']='SELECT_FROM_ACTUAL_EXTENDED_RECORDS'
        c=t['configuration'];N=c.get('publishers',6);NS=c.get('subscribers',1);NE=c.get('epochs',1);path=t['architecture']
        if t['handler'] in ('relation','plausible'):counts={'cohorts':1,'publisher_rows':30,'production_relation_calls':1,'independent_original_oracle_calls':1,'blockchain_transactions':0}
        elif t['handler'] in ('guard','setup','evidence','financial','historical_attestation','retained_batching'):counts={'policy':'Scenario/component-specific denominator; see readiness blocker/reference index. No invented fixed transaction counts.'}
        elif path=='TPV-D':counts={'publisher_reports':N,'publisher_transactions':N,'ingress_IPFS_puts':N,'sequential_ingress_IPFS_gets':N,'primary_evaluations':1,'delivery_IPFS_puts':NS,'recipient_IPFS_gets':NS,'delivery_transactions':NS,'recipient_HPKE_encryptions':N*NS,'recipient_HPKE_decryptions':N*NS}
        elif path.startswith('HDVS'):counts={'publisher_reports':N*NE,'aggregate_IPFS_puts':NE,'subscriber_aggregate_IPFS_gets':NS*NE,'subscriber_Algorithm1_calls':NS*NE,'official_claims':NE,'mandatory_independent_verifications':NE,'evidence_batch_count':'live-state largest-fit policy; not forced','terminal_transactions':NE,'settlement':'excluded from comparative boundaries'}
        elif path=='MOCV':counts={'actual_Solidity_validations':NE,'publisher_reports':N*NE,'settlement':'excluded from comparative boundaries'}
        else:counts={'primary_enclave_evaluations':NE,'authenticated_primary_result_transactions':NE,'settlement':'excluded from comparative boundaries'}
        t['expected_operations']=counts
    for row in experiments:
        row['planned_executable_observations']=sum(t['experiment_id']==row['experiment_id'] and t['trial_kind']=='MEASURED' for t in trials)
        row['excluded_historical_slots']=sum(t['experiment_id']==row['experiment_id'] and t['trial_kind']=='EXCLUDED_HISTORICAL' for t in trials)
    warmups=[]
    for row in experiments:
        if row['handler'] in ('setup','evidence','validation','hdvs','delivery','schedule') and row['repetitions']==10:
            for i,cfg in enumerate(row['configurations']):
                for path in row['architectures']:
                    warmups.append({'trial_id':'warmup-'+row['experiment_id']+'-'+str(i)+'-'+path,'experiment_id':row['experiment_id'],'configuration':cfg,'architecture':path,'handler':row['handler'],'RQ':row['RQ'],'dataset_seed':4000 if cfg.get('fixture')=='accountability' else 980000+len(warmups),'iteration':-1,'trial_kind':'WARMUP','observation_class':'WARMUP','status':'NOT_RUN'})
    result={'authority':AUTH.name,'authority_sha256':sha(AUTH),'study':'config/public_profile.json','manuscript_sha256':sha(ROOT/'config/public_profile.json'),'formal_execution_authorized':False,'statistics':'Type7 quantiles; mean/median/Q1/Q3/IQR/min/max; retry is not independent trial; no slow-observation filtering','seeds':'Fixed v0.9 RQ1 ranges; predeclared operational50000/51000/60000/64000/72000/74000;980000+ warmups. Paired architecture seeds shared; crypto RNG never seeded. Epoch/rate variants deliberately share underlying total datasets.','experiments':experiments,'trials':trials,'warmups':warmups}
    (OUT/'campaign_catalog.json').write_text(json.dumps(result,indent=2));print(json.dumps({'experiments':len(experiments),'planned_trial_slots':len(trials),'warmup_slots':len(warmups),'RQ4_scalability_runs':sum(t['experiment_id']=='RQ4-scalability' for t in trials)}));return result
if __name__=='__main__':build()
