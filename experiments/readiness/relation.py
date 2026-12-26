"""Isolated effectiveness runner; fresh masks, independent original-domain oracle."""
import secrets
from .campaign import ROOT
from experiments.instrumentation.records import RunStore,dump
from experiments.instrumentation.workloads import effectiveness,plausible_fabrication
from experiments.instrumentation.aggregation import confusion,rates
from experiments.baselines.shared.reference import oracle
from crypto.mask import mask_matrix,transform
from validation.relation import validate

def run(row,output,ident):
    cfg=row['configuration'];seed=row['dataset_seed'];store=RunStore(output,ident,{'profile':{'name':'isolated-numerical'},'configuration':cfg,'dataset_seed':seed})
    rec=store.begin(resume=True)
    if rec is None:return {'status':'SKIPPED_COMPLETED'}
    try:
        if row['handler']=='plausible':
            data,provenance=plausible_fabrication(seed);labels=[[int(i==provenance['designated_publisher'])]*5 for i in range(6)]
        else:data,labels=effectiveness(seed,cfg['amplitude'],max(1,cfg['affected']))
        mask=mask_matrix(secrets.token_bytes(32),b'phase4.7-isolated-effectiveness',5,10)
        transformed=[transform(p,mask) for p in data];ids=tuple(range(6))
        result=validate(dict(zip(ids,transformed)),ids,cfg['sigma'],cfg['smt'],cfg['mtv'])
        expected=oracle(data,cfg['sigma'],cfg['smt'],cfg['mtv'])
        actual={'acceptance':[list(r) for r in result.acceptance],'scores':[list(r) for r in result.scores]}
        assert actual['acceptance']==expected['acceptance'] and actual['scores']==expected['scores']
        counts=confusion(labels,actual['acceptance'])
        dump(store.attempt/'execution.json',{'status':'PASS','originals':data,'labels':labels,'output':actual,'independent_reference':expected,'counts':counts,'rates':rates(counts),'publisher_rows':30,'scope':'Isolated relation experiment; no protocol or blockchain execution','provenance_limitation':row['handler']=='plausible'})
        rec.emit('effectiveness',operation='cohort_confusion',status='SUCCESS',**counts,**rates(counts),source_result_reference='execution.json')
        store.finish('SUCCESS');return {'status':'SUCCESS','directory':str(store.attempt)}
    except Exception:
        store.finish('FAILED');raise
