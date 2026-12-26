"""RQ3 publication figures from accepted records only. No chain/protocol calls.
Run: python plot_formal_rq3.py; compact-package reproduction: --from-csv.
"""
import argparse,csv,json,hashlib,statistics,zipfile,shutil
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator, FuncFormatter
from matplotlib.text import Text
import openpyxl
O=Path(__file__).resolve().parent
ROOT=O.parents[3]
R=ROOT/'results/formal/RQ3'
COL={'MOCV':'#404040','TPV':'#0072B2','HDVS-BMCS':'#007A53'}
MARK={'MOCV':'o','TPV':'s','HDVS-BMCS':'^'}
LINE={'MOCV':'-','TPV':'--','HDVS-BMCS':'-.'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_text())
def save(p,x):Path(p).write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def csvwrite(name,rows):
 with (O/name).open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def csvread(name):
 with (O/name).open(encoding='utf-8') as f:return list(csv.DictReader(f))
def quant(v,p):
 v=sorted(v);x=(len(v)-1)*p;i=int(x);return v[i]+(v[min(i+1,len(v)-1)]-v[i])*(x-i)
def stat(v):return dict(n=len(v),mean=statistics.mean(v),median=statistics.median(v),Q1=quant(v,.25),Q3=quant(v,.75))
def jsonl(p):return [json.loads(l) for l in Path(p).read_text().splitlines()]
def prepare():
 protected=[R/'RQ3_Results.xlsx',R/'RQ3_execution_summary.json',R/'primary_accountability_supplement/RQ3_Primary_Accountability_Supplement.xlsx',R/'functionality_matched_gas_supplement/RQ3_Functionality_Matched_Gas.xlsx']
 protected=[p for p in protected if p.exists()]
 before={str(p.relative_to(ROOT)):sha(p) for p in protected}
 trials=jsonl(R/'RQ3_trials.jsonl');tx=jsonl(R/'RQ3_validation_transactions.jsonl');txmap={v['transaction_hash'].removeprefix('0x'):v for v in tx}
 pairs=load(R/'functionality_matched_gas_supplement/Pairs.json')
 accepted=load(R/'RQ3_execution_summary.json')
 # Primary start is independently reconstructed below from the raw frozen-evidence milestone.
 raw=[];gasraw=[]
 chosen=[t for t in trials if t['experiment_id']=='RQ3-scalability' and t['path'] in ['HDVS-M','TPV-V','MOCV']];assert len(chosen)==210
 for t in chosen:
  p=ROOT/t['source'].replace('\\','/');records=[]
  for f in p.glob('records-*.jsonl'):
   for i,line in enumerate(f.read_text().splitlines(),1):records.append({**json.loads(line),'source_reference':str(f.relative_to(ROOT))+':'+str(i)})
  frozen=next(x for x in records if x['kind']=='milestone' and x['operation']=='evidence_frozen' and x.get('epoch')==0)
  op={'HDVS-M':'subscriber_claim','TPV-V':'TPV_primary_terminal_result','MOCV':'MOCV_Algorithm1_terminal'}[t['path']]
  end=next(x for x in records if x['kind']=='transaction' and x.get('transaction_hash','').removeprefix('0x') in txmap and txmap[x['transaction_hash'].removeprefix('0x')]['operation']==op)
  start=frozen;adjustment='Frozen-evidence milestone'
  if t['path']=='TPV-V':
   freeze=next(x for x in records if x['kind']=='transaction' and x['operation']=='TPV_common_evidence_freeze');start={'at_ns':freeze['end_ns'],'source_reference':freeze['source_reference']};adjustment='AFTER TPV evidence-freeze transaction receipt; excludes freeze tx and preceding gap'
  a,b=start['at_ns'],end['end_ns'];assert b>a and end['receipt_status']==1
  assert not any(x['kind']=='clock' and x['end_ns']>a and x['start_ns']<b for x in records)
  if t['path']=='HDVS-M':assert start is frozen
  value=(b-a)/1e9;path={'HDVS-M':'HDVS-BMCS','TPV-V':'TPV','MOCV':'MOCV'}[t['path']]
  common={'trial_id':t['trial_id'],'configuration':t['configuration_id'],'series':path,'NRP':t['NRP'],'NDP':t['rows']*t['matrix_columns'],'seed':t['seed']}
  raw.append({**common,'seconds':value,'start_ns':str(a),'end_ns':str(b),'start_reference':start['source_reference'],'end_reference':end['source_reference'],'transaction_hash':end['transaction_hash'],'boundary':adjustment})
  if t['path']!='TPV-V':gasraw.append({**common,'gas':end['gas_used'],'transaction_hash':end['transaction_hash'],'source_reference':end['source_reference']})
 time=[];gas=[];auth=[]
 for c in range(7):
  cfg=f'RQ3-scalability-c{c}';ps=[v for v in pairs if v['configuration']==c];ds=[v['delta_gas'] for v in ps];delta=statistics.median(ds)
  auth.append({'configuration':cfg,'NRP':ps[0]['NRP'],'NDP':ps[0]['NDP'],'paired_n':len(ps),'increment_min':min(ds),'increment_median':delta,'increment_max':max(ds),'extra_calldata_bytes':160,'source':'functionality_matched_gas_supplement/Pairs.json; pair IDs '+','.join(str(p['pair']) for p in ps)})
  for series in ['MOCV','TPV','HDVS-BMCS']:
   rs=[v for v in raw if v['configuration']==cfg and v['series']==series];assert len(rs)==10
   time.append({'configuration':cfg,'series':series,'NRP':rs[0]['NRP'],'NDP':rs[0]['NDP'],**stat([v['seconds'] for v in rs]),'unit':'s/epoch','classification':'MEASURED primary interval; TPV original compact recorder'})
   gs=[v['gas'] for v in gasraw if v['configuration']==cfg and v['series']==('HDVS-BMCS' if series=='TPV' else series)];assert len(gs)==10
   values=[g+delta for g in gs] if series=='TPV' else gs
   gas.append({'configuration':cfg,'series':series,'NRP':rs[0]['NRP'],'NDP':rs[0]['NDP'],**stat(values),'unit':'gas/epoch','classification':'DERIVED HDVS claim gas + config-specific observed median increment' if series=='TPV' else 'MEASURED primary receipt','inherited_claim_n':10 if series=='TPV' else 0,'authentication_pair_n':len(ps) if series=='TPV' else 0,'authentication_min':min(ds) if series=='TPV' else 0,'authentication_max':max(ds) if series=='TPV' else 0,'inherited_Q1_at_median_delta':quant(gs,.25)+delta if series=='TPV' else quant(gs,.25),'inherited_Q3_at_median_delta':quant(gs,.75)+delta if series=='TPV' else quant(gs,.75),'median_with_delta_min':statistics.median(gs)+min(ds) if series=='TPV' else statistics.median(gs),'median_with_delta_max':statistics.median(gs)+max(ds) if series=='TPV' else statistics.median(gs)})
 # Means of disjoint operations in exactly the same ten trials, reconciled per trial.
 components=[];component_raw=[]
 for path,label in [('HDVS-M','Honest claim'),('HDVS-A','Incorrect claim')]:
  ts=[t for t in trials if t['configuration_id']=='RQ3-scalability-c6' and t['path']==path];assert len(ts)==10
  selected=[]
  for t in ts:
   vs=[v for v in tx if v['trial_id']==t['trial_id']];assert sum(v['gas_used'] for v in vs)==t['validation_gas']
   row={'trial_id':t['trial_id'],'path':path,'claim':sum(v['gas_used'] for v in vs if v['operation']=='subscriber_claim'),'finalization':sum(v['gas_used'] for v in vs if v['operation']=='ordinary_finalization'),'adjudication':sum(v['gas_used'] for v in vs if v['operation']=='atomic_adjudication'),'actual_total':t['validation_gas']};selected.append(row);component_raw.append(row)
  vals={k:statistics.mean(v[k] for v in selected) for k in ['claim','finalization','adjudication','actual_total']};assert abs(sum(vals[k] for k in ['claim','finalization','adjudication'])-vals['actual_total'])<1e-8
  components.append({'bar':label,'n':10,**vals,'classification':'MEASURED additive arithmetic means from same trials'})
 base=components[0]
 components.insert(0,{'bar':'Primary claim only','n':10,'claim':base['claim'],'finalization':0,'adjudication':0,'actual_total':base['claim'],'classification':'MEASURED primary boundary only, not a standalone protocol configuration'})
 rates=[];rates_raw=[]
 for percent in [0,5,25,50,100]:
  ts=[t for t in trials if t['experiment_id']=='RQ3-adjudication-HDVS' and t['adjudication_percent']==percent];assert len(ts)==10
  for t in ts:rates_raw.append({k:t[k] for k in ['trial_id','seed','adjudication_percent','NE','NRP','NS','validation_gas','active_validation_seconds','source']})
  for metric,unit in [('validation_gas','gas/task'),('active_validation_seconds','s/task')]:rates.append({'adjudication_percent':percent,'metric':metric,'unit':unit,**stat([t[metric] for t in ts]),'classification':'MEASURED actual 20-epoch tasks; no epoch extrapolation'})
 feasibility=[]
 for f in sorted(accepted['feasibility_records'],key=lambda x:(x['NRP'],x['matrix_columns'],['MOCV','TPV-V','HDVS-M','HDVS-A'].index(x['path']))):
  feasibility.append({'NRP':f['NRP'],'NDP':5*f['matrix_columns'],'original_path':f['path'],'largest_sampled_extended_tx_gas':f['selected_extended_max_gas'],'actual_constrained_outcome':f['actual_constrained_status'],'actual_constrained_max_or_failed_tx_gas':f.get('maximum_transaction_gas',f.get('gas_used','UNAVAILABLE')),'transaction_cap':16777216,'constrained_profile':'Shanghai cap-enforced reference approximation; block 30M','selected_source_trial_id':f['selected_source_trial_id'],'confirmation_trial_id':f['trial_id'],'source':f['source']})
 assert len(feasibility)==28 and sum(v['actual_constrained_outcome']=='GAS_LIMIT_FAILURE' for v in feasibility)==5
 for name,data in [('E4_Time_Summary.csv',time),('E4_Gas_Summary.csv',gas),('E4_Primary_Intervals.csv',raw),('E4_Measured_Gas_Inputs.csv',gasraw),('Authentication_Increments.csv',auth),('E5_Components.csv',components),('E5_Component_Trials.csv',component_raw),('E5_Frequency_Summary.csv',rates),('E5_Task_Inputs.csv',rates_raw),('Feasibility.csv',feasibility)]:csvwrite(name,data)
 save(O/'Accepted_Source_Hashes.json',before)
 assert all(sha(ROOT/p)==v for p,v in before.items())

if __name__=='__main__':
 prepare()
