"""Declared linear/type7 quantiles; independent trial IDs and failures retained."""
import random

def quantile(values,p):
    xs=sorted(values)
    if not xs:return None
    index=(len(xs)-1)*p;lo=int(index);hi=min(lo+1,len(xs)-1)
    return xs[lo]+(xs[hi]-xs[lo])*(index-lo)

def summarize(trials,field):
    ids=[x['trial_id'] for x in trials]
    if len(set(ids))!=len(ids):raise ValueError('duplicate independent trial identity')
    valid=[x[field] for x in trials if x['status']=='SUCCESS' and x.get(field) is not None]
    return {'attempted':len(trials),'successful':sum(x['status']=='SUCCESS' for x in trials),'failed':sum(x['status']!='SUCCESS' for x in trials),'available':len(valid),'median':quantile(valid,.5),'q1':quantile(valid,.25),'q3':quantile(valid,.75),'iqr':quantile(valid,.75)-quantile(valid,.25) if valid else None,'minimum':min(valid) if valid else None,'maximum':max(valid) if valid else None,'quantile_convention':'linear/type7','source_run_ids':[x['run_id'] for x in trials]}

def confusion(labels,acceptance):
    tp=fp=tn=fn=0
    for L,A in zip(labels,acceptance):
        for label,accepted in zip(L,A):
            positive=not accepted
            if label and positive:tp+=1
            elif label:fn+=1
            elif positive:fp+=1
            else:tn+=1
    return {'TP':tp,'FP':fp,'TN':tn,'FN':fn}

def rates(counts):
    tp,fp,tn,fn=(counts[x] for x in ('TP','FP','TN','FN'))
    return {'recall':tp/(tp+fn) if tp+fn else None,'false_positive_rate':fp/(fp+tn) if fp+tn else None,'precision':tp/(tp+fp) if tp+fp else None,'specificity':tn/(tn+fp) if tn+fp else None,'F1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None}

def bootstrap(cohorts_by_condition,resamples=2000,seed=29001):
    ids=sorted(next(iter(cohorts_by_condition.values())))
    assert all(sorted(v)==ids for v in cohorts_by_condition.values())
    rng=random.Random(seed);samples={k:{'recall':[],'false_positive_rate':[]} for k in cohorts_by_condition}
    for _ in range(resamples):
        chosen=rng.choices(ids,k=len(ids))
        for condition,cohorts in cohorts_by_condition.items():
            counts={key:sum(cohorts[i][key] for i in chosen) for key in ('TP','FP','TN','FN')}
            for metric,value in rates(counts).items():
                if metric in samples[condition] and value is not None:samples[condition][metric].append(value)
    return {k:{metric:{'lower_95':quantile(xs,.025),'upper_95':quantile(xs,.975)} for metric,xs in metrics.items()} for k,metrics in samples.items()}

def numerical(expected,actual,attempted):
    if actual is None:return {'attempted_cohorts':attempted,'comparable_entries':0,'exact_cohorts':0,'acceptance_disagreements':None,'maximum_score_error':None}
    pairs=list(zip((v for row in expected['acceptance'] for v in row),(v for row in actual['acceptance'] for v in row)))
    errors=[abs(a-b) for A,B in zip(expected['scores'],actual['scores']) for a,b in zip(A,B)]
    assert len(pairs)==sum(map(len,expected['acceptance']))==sum(map(len,actual['acceptance']))
    disag=sum(a!=b for a,b in pairs)
    return {'attempted_cohorts':attempted,'comparable_entries':len(pairs),'exact_cohorts':int(disag==0 and max(errors,default=0)==0),'acceptance_disagreements':disag,'maximum_score_error':max(errors,default=0)}

def select_confirmations(rows):
    """Prepare later28 confirmations: select actual max sampled successful tx only."""
    selected={}
    for row in rows:
        if row.get('receipt_status')!=1 or row.get('profile')!='extended-local-characterization' or row.get('stage')!='runtime':continue
        key=(row['workload_configuration_id'],row['experimental_path'])
        if key not in selected or row['gas_used']>selected[key]['gas_used']:selected[key]=row
    return list(selected.values())

def interval_union(spans):
    intervals=sorted((r['start_ns'],r['end_ns']) for r in spans);total=0;end=None
    for a,b in intervals:
        if end is None or a>end:total+=b-a;end=b
        elif b>end:total+=b-end;end=b
    return total
