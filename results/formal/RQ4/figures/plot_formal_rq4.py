"""RQ4 supplementary extraction and publication figures. Existing records only.
Run with scientific Python; --from-csv reproduces all outputs from compact inputs.
"""
import sys,json,csv,hashlib,statistics,collections,zipfile,shutil,argparse
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text
import openpyxl
O=Path(__file__).resolve().parent;ROOT=O.parents[3];R=ROOT/'results/formal/RQ4'
COL={'HDVS':'#007A53','TPV-D':'#0072B2','MOCV':'#404040'};MARK={'HDVS':'^','TPV-D':'s','MOCV':'o'};LINE={'HDVS':'-.','TPV-D':'--','MOCV':'-'}
def read(p):return json.loads(Path(p).read_text())
def jl(p):return [json.loads(l) for l in Path(p).read_text().splitlines()]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):Path(p).write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def csvwrite(name,rows):
 keys=list(dict.fromkeys(k for r in rows for k in r)) or ['status']
 with (O/name).open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)
def csvread(name):
 with (O/name).open(encoding='utf-8') as f:return list(csv.DictReader(f))
def quant(v,p):
 v=sorted(v);x=(len(v)-1)*p;i=int(x);return v[i]+(v[min(i+1,len(v)-1)]-v[i])*(x-i)
def stat(v):
 return dict(n=len(v),mean=statistics.mean(v),median=statistics.median(v),Q1=quant(v,.25),Q3=quant(v,.75),IQR=quant(v,.75)-quant(v,.25),minimum=min(v),maximum=max(v))
def union(xs):
 result=[]
 for a,b in sorted(xs):
  if b<=a:continue
  if result and a<=result[-1][1]:result[-1][1]=max(b,result[-1][1])
  else:result.append([a,b])
 return sum(b-a for a,b in result)
def summary(rows,dimensions,value='value'):
 groups=collections.defaultdict(list)
 for r in rows:groups[tuple(r[k] for k in dimensions)].append(r)
 return [{**dict(zip(dimensions,key)),**stat([r[value] for r in vs])} for key,vs in groups.items()]
def prepare():
 protected=[R/'RQ4_Results.xlsx',R/'RQ4_Review.xlsx',R/'RQ4_execution_summary.json',ROOT/'docs/RQ4_Execution_Report.md']
 protected=[p for p in protected if p.exists()]
 save(O/'Accepted_Source_Hashes.json',{str(p.relative_to(ROOT)):sha(p) for p in protected})
 trials=jl(R/'RQ4_trials.jsonl');epochs=jl(R/'RQ4_epoch_events.jsonl');cons=jl(R/'RQ4_consumers.jsonl');txs=jl(R/'RQ4_transactions.jsonl');resource=jl(R/'RQ4_resource_operations.jsonl');ops=jl(R/'RQ4_operations.jsonl')
 selected=[t for t in trials if t['experiment_id']=='RQ4-scalability'];assert len(selected)==180
 trby={t['trial_id']:t for t in selected};individual=[];trial_metrics=[];tpv_detail=[]
 for t in selected:
  base={k:t[k] for k in ['trial_id','configuration_id','seed','path','NRP','NS']}
  # General accepted measured metrics; combined costs formed within each trial.
  for metric,value,unit in [('post_collection_all',t['all_subscribers_seconds'],'s'),('committed_to_all',t['all_initial_utilization_seconds'],'s'),('post_collection_first',t['first_subscriber_seconds'],'s'),('committed_to_first',t['first_initial_utilization_seconds'],'s'),('submission',t['submission_seconds'],'s'),('primary_stage',t['primary_validation_and_recovery_elapsed_seconds'],'s'),('additional_delivery',t['recipient_specific_delivery_elapsed_seconds'],'s'),('combined_gas',t['submission_gas']+t['delivery_gas'],'gas')]:trial_metrics.append({**base,'metric':metric,'unit':unit,'value':value,'classification':'STRUCTURALLY ABSENT stage' if metric=='additional_delivery' and t['path']=='HDVS' else 'MEASURED or timestamp-derived from accepted monotonic boundaries'})
  aops=[v for v in ops if v['trial_id']==t['trial_id']]
  # Actual published objects only; deduplicate each class by CID within trial.
  pub=[v for v in resource if v['trial_id']==t['trial_id'] and v['kind']=='object' and v['operation']=='published']
  buckets=collections.defaultdict(dict)
  for v in pub:
   kind='recipient_delivery' if t['path']=='TPV-D' and v.get('stage')=='Data_Delivery' else 'shared_aggregate' if t['path']=='HDVS' else 'publisher_ingress'
   buckets[kind][v['unique_object_id']]=v['stored_application_bytes']
  assert sum(sum(v.values()) for v in buckets.values())==t['unique_published_application_bytes']
  trial_metrics.append({**base,'metric':'payload_total','unit':'bytes','value':sum(sum(v.values()) for v in buckets.values()),'classification':'MEASURED unique published bytes per trial'})
  trial_metrics.append({**base,'metric':'objects_total','unit':'logical objects','value':sum(len(v) for v in buckets.values()),'classification':'MEASURED unique logical objects per trial'})
  for kind in ['shared_aggregate','publisher_ingress','recipient_delivery']:
   trial_metrics.append({**base,'metric':'payload_'+kind,'unit':'bytes','value':sum(buckets[kind].values()),'classification':'MEASURED unique published application payload, not wire traffic'})
   trial_metrics.append({**base,'metric':'objects_'+kind,'unit':'logical objects','value':len(buckets[kind]),'classification':'MEASURED unique logical publication count'})
  if t['NRP']!=6:continue
  p=ROOT/t['source'].replace('\\','/');d=read(p/'execution.json');records=[]
  for f in p.glob('records-*.jsonl'):
   for i,line in enumerate(f.read_text().splitlines(),1):records.append({**json.loads(line),'source_reference':str(f.relative_to(ROOT))+':'+str(i)})
  customers=[c for c in cons if c['trial_id']==t['trial_id']];assert len(customers)==t['NS']
  if t['path']=='HDVS':
   requests=[]
   for c in customers:
    actor=c['actor'];ip=[v for v in records if v['kind']=='ipfs' and v['operation']=='block/get' and v.get('role')=='subscriber' and v.get('actor')==actor and v.get('epoch')==c['epoch']];assert len(ip)==1
    ip=ip[0];start=int(round(ip['started_at']*1e9));end=int(c['t_use_ns']);commit=int(c['t_commit_ns']);assert end>=start>=commit
    native_end=start+int(round(ip['seconds']*1e9));parts=[(start,min(end,native_end))];values={}
    for key,op in [('decryption','subscriber_decryption'),('Algorithm1','subscriber_Algorithm1'),('original_recovery','subscriber_original_recovery'),('extraction','aggregate_report_extraction'),('CID_read','aggregate_CID_read')]:
     vs=[v for v in aops if v.get('actor')==actor and v.get('operation')==op];assert len(vs)==1,(t['trial_id'],actor,op,len(vs))
     values[key+'_seconds']=sum((v['end_ns']-v['start_ns'])/1e9 for v in vs)
     if key!='CID_read':parts.extend((max(start,v['start_ns']),min(end,v['end_ns'])) for v in vs)
    outer=next(v for v in aops if v.get('actor')==actor and v.get('operation')=='aggregate_IPFS_retrieval')
    processing=(end-start)/1e9;covered=union(parts)/1e9;residual=processing-covered;assert residual>=-1e-8
    individual.append({**base,'epoch':c['epoch'],'actor':actor,'request_start_ns':str(start),'request_end_ns':str(native_end),'commit_ns':str(commit),'use_ns':str(end),'pre_IPFS_seconds':(start-commit)/1e9,'IPFS_seconds':ip['seconds'],'outer_retrieval_seconds':(outer['end_ns']-outer['start_ns'])/1e9,'own_request_to_use_seconds':processing,'recorded_disjoint_union_seconds':covered,'residual_seconds':max(0,residual),**values,'source_IPFS':ip['source_reference'],'source_completion':'RQ4_consumers.jsonl#'+t['trial_id']+'/'+actor,'qualification':'Native request start converted from recorded monotonic seconds; subscriber mean within trial, then n=10 trial aggregation'})
    requests.append(start)
   mine=[v for v in individual if v['trial_id']==t['trial_id']]
   values={'commit_to_first_IPFS':(min(requests)-int(customers[0]['t_commit_ns']))/1e9}
   for metric,key in [('individual_IPFS','IPFS_seconds'),('individual_processing','own_request_to_use_seconds'),('individual_pre_IPFS','pre_IPFS_seconds'),('individual_decryption','decryption_seconds'),('individual_Algorithm1','Algorithm1_seconds'),('individual_recovery','original_recovery_seconds'),('individual_residual','residual_seconds'),('individual_CID_read','CID_read_seconds'),('individual_outer_retrieval','outer_retrieval_seconds')]:values[metric]=statistics.mean(v[key] for v in mine)
   for metric,value in values.items():trial_metrics.append({**base,'metric':metric,'unit':'s','value':value,'classification':'DERIVED from matched recorded timestamps/operations; subscriber-level arithmetic mean within each independent trial' if metric!='commit_to_first_IPFS' else 'DERIVED earliest actual subscriber IPFS request minus committed-evidence boundary'})
  else:
   assert d['primary_evaluations']==1
   for c in customers:
    actor=c['actor'];delivery=next(v for v in d['deliveries'] if v['actor']==actor)
    rs=[v for v in records if v['kind']=='operation' and v.get('actor')==actor and v.get('role')=='requester']
    registration=[v for v in txs if v['trial_id']==t['trial_id'] and v['category']=='delivery' and v.get('requester_index')==delivery['requester']];assert len(registration)==1
    receive=next(v for v in records if v['kind']=='ipc' and v['operation']=='receive' and v['thread_id']==registration[0]['thread_id'] and delivery['delivery_start_ns']<=v['start_ns']<=v['end_ns']<=delivery['use_complete_ns'])
    assert all(receive['start_ns']<=v['start_ns']<=v['end_ns']<=receive['end_ns'] for v in rs)
    values={}
    for metric,op in [('requester_retrieval','requester_IPFS_retrieval'),('requester_decryption','requester_HPKE_decryption'),('recipient_encryption','enclave_requester_HPKE_reencryption'),('assessment_signing','enclave_assessment_signing'),('envelope_publication','enclave_delivery_IPFS_publication')]:
     os=[v for v in aops if v.get('actor')==actor and v['operation']==op];values[metric+'_seconds']=sum((v['end_ns']-v['start_ns'])/1e9 for v in os) if os else None
    registration=[v for v in txs if v['trial_id']==t['trial_id'] and v['category']=='delivery' and v.get('requester_index')==delivery['requester']];assert len(registration)==1
    values['delivery_registration_seconds']=(registration[0]['end_ns']-registration[0]['start_ns'])/1e9
    pubop=next(v for v in aops if v.get('actor')==actor and v['operation']=='enclave_delivery_IPFS_publication')
    values['envelope_prepublication_elapsed_seconds']=(pubop['start_ns']-delivery['delivery_start_ns'])/1e9
    values['requester_receive_roundtrip_seconds']=(receive['end_ns']-receive['start_ns'])/1e9
    # Authentication/decoding not independently wrapped. Retain residual as unseparated, not pure authentication.
    contained=[(max(receive['start_ns'],v['start_ns']),min(receive['end_ns'],v['end_ns'])) for v in rs]
    values['requester_unseparated_residual_seconds']=values['requester_receive_roundtrip_seconds']-union(contained)/1e9
    tpv_detail.append({**base,'actor':actor,'requester':delivery['requester'],'receive_start_ns':str(receive['start_ns']),'receive_end_ns':str(receive['end_ns']),'use_ns':c['t_use_ns'],**values,'requester_authentication_seconds':'UNAVAILABLE (not separately timed)','envelope_encoding_seconds':'UNAVAILABLE (not separately timed)','qualification':'Per-recipient operation work and inclusive IPC views; not additive elapsed stage decomposition','source_receive':receive['source_reference']})
   mine=[v for v in tpv_detail if v['trial_id']==t['trial_id']]
   for key in values:
    vs=[v[key] for v in mine if v[key] is not None]
    if len(vs)==t['NS']:trial_metrics.append({**base,'metric':'TPV_'+key.removesuffix('_seconds'),'unit':'s','value':statistics.mean(vs),'classification':'MEASURED operation or IPC interval; recipient mean within trial; inclusive work, not sum of elapsed stages'})
 sums=summary(trial_metrics,['configuration_id','path','NRP','NS','metric','unit']);assert all(x['n']==10 for x in sums)
 # Additive stacks: same-trial actual stage totals, not sums of independently aggregated medians.
 stacks=[]
 for nrp in [6,30]:
  for path in ['HDVS','TPV-D']:
   ts=[t for t in selected if t['NRP']==nrp and t['NS']==1 and t['path']==path];assert len(ts)==10
   for t in ts:assert abs(t['submission_seconds']+t['primary_validation_and_recovery_elapsed_seconds']+t['recipient_specific_delivery_elapsed_seconds']-t['all_subscribers_seconds'])<1e-7
   stacks.append({'NRP':nrp,'path':path,'n':10,'submission':statistics.mean(t['submission_seconds'] for t in ts),'primary':statistics.mean(t['primary_validation_and_recovery_elapsed_seconds'] for t in ts),'delivery':statistics.mean(t['recipient_specific_delivery_elapsed_seconds'] for t in ts),'total':statistics.mean(t['all_subscribers_seconds'] for t in ts),'classification':'MEASURED disjoint per-trial elapsed stages; additive means'})
 # Epoch paths, including valid measured submission before the later MOCV cap failure.
 epoch_trials=[]
 for t in trials:
  if t['experiment_id']=='RQ4-epoch-schedules':
   for metric,key,unit in [('first_use','first_epoch_L_all_seconds','s'),('submission_gas','submission_gas','gas'),('submission_transactions','submission_transactions','transactions')]:epoch_trials.append({'trial_id':t['trial_id'],'NE':t['NE'],'path':t['path'],'metric':metric,'unit':unit,'value':t[key],'classification':'MEASURED completed task path'})
 partial=read(R/'RQ4_execution_summary.json')['partial_submission_observations'];assert len(partial)==10
 for t in partial:
  assert t['path']=='MOCV' and t['NE']==1
  for metric,key,unit in [('submission_gas','submission_gas','gas'),('submission_transactions','submission_transactions','transactions')]:epoch_trials.append({'trial_id':t['trial_id'],'NE':1,'path':'MOCV','metric':metric,'unit':unit,'value':t[key],'classification':'MEASURED successful evidence submission BEFORE subsequent validation gas-cap failure'})
 es=summary(epoch_trials,['NE','path','metric','unit']);assert all(x['n']==10 for x in es)
 # Explicit operation groups for table A; use operation names, not old broad heuristic families.
 groups=[('Submission: transformation',['publisher_transformation']),('Submission: encryption',['publisher_encryption','publisher_HPKE_encryption']),('Submission: signing',['publisher_signing']),('Submission: SP authentication',['SP_authentication']),('Submission: aggregation',['SP_aggregation']),('Submission: IPFS publication',['aggregate_IPFS_publication','publisher_IPFS_publication']),('Validation: evidence/CID reference',['aggregate_CID_read','chain_fetch_publisher_reference']),('Validation: IPFS retrieval',['aggregate_IPFS_retrieval','enclave_IPFS_retrieval']),('Validation: publisher authentication',['enclave_publisher_signature_verification']),('Validation: extraction/decoding',['aggregate_report_extraction','enclave_decoding']),('Validation: decryption',['subscriber_decryption','enclave_HPKE_decryption']),('Validation: Algorithm 1',['subscriber_Algorithm1','enclave_Algorithm1']),('Validation: original recovery',['subscriber_original_recovery']),('Delivery: recipient encryption',['enclave_requester_HPKE_reencryption']),('Delivery: assessment signing',['enclave_assessment_signing']),('Delivery: envelope publication',['enclave_delivery_IPFS_publication']),('Delivery: CID retrieval',['chain_fetch_delivery_reference']),('Delivery: requester retrieval',['requester_IPFS_retrieval']),('Delivery: requester decryption',['requester_HPKE_decryption'])]
 operation_rows=[]
 for nrp in [6,30]:
  for path in ['HDVS','TPV-D']:
   ts=[t for t in selected if t['NRP']==nrp and t['NS']==1 and t['path']==path]
   for category,label in [('submission','Submission: blockchain registration'),('delivery','Delivery: CID registration')]:
    vals=[sum((v['end_ns']-v['start_ns'])/1e6 for v in txs if v['trial_id']==t['trial_id'] and v['category']==category) for t in ts]
    operation_rows.append({'NRP':nrp,'NS':1,'path':path,'operation':label,'unit':'accumulated local transaction receipt ms/trial','n':10,'median':statistics.median(vals),'Q1':quant(vals,.25),'Q3':quant(vals,.75),'interpretation':'Actual local receipt work; not isolated EVM or public-chain latency'})
   for label,names in groups:
    vals=[]
    for t in ts:
     vs=[v for v in ops if v['trial_id']==t['trial_id'] and v['operation'] in names and v['family'] not in ['Secondary_Accountability','Excluded_Preparation','Excluded_Outside_Initial_Use']]
     if vs:vals.append(sum(v['duration_seconds'] for v in vs)*1000)
    operation_rows.append({'NRP':nrp,'NS':1,'path':path,'operation':label,'unit':'accumulated operation ms/trial','n':len(vals),'median':statistics.median(vals) if vals else 'N/A (absent or not separately timed)','Q1':quant(vals,.25) if vals else 'N/A','Q3':quant(vals,.75) if vals else 'N/A','interpretation':'Inclusive work; may nest/overlap; never add to elapsed stage totals'})
 for name,rows in [('Figure_Trial_Metrics.csv',trial_metrics),('Figure_Summaries.csv',sums),('HDVS_Individual_Timing.csv',individual),('TPVD_Recipient_Timing.csv',tpv_detail),('E6a_Elapsed_Stacks.csv',stacks),('Epoch_Trial_Inputs.csv',epoch_trials),('Epoch_Summaries.csv',es),('Operation_Comparison.csv',operation_rows)]:csvwrite(name,rows)
 assert all(sha(ROOT/p)==v for p,v in read(O/'Accepted_Source_Hashes.json').items())

if __name__=='__main__':
 prepare()
