"""One actual non-publication observation per distinct comparison architecture."""
import copy
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from reproduction.services import local_services
from experiments.readiness import campaign

def main():
    catalog=campaign.load();out=ROOT/'outputs/comparison-smoke'/str(time.time_ns());out.mkdir(parents=True)
    results={}
    with local_services():
        for path,rq in [('MOCV','RQ3'),('TPV-V','RQ3'),('TPV-D','RQ4')]:
            row=copy.deepcopy(next(r for r in catalog['trials'] if r['architecture']==path and r['RQ']==rq and 'scalability' in r['experiment_id']))
            row.update(trial_id='SMOKE-'+path,observation_class='DEVELOPMENT',trial_kind='SMOKE')
            try:
                campaign.dispatch(row,out);results[path]={'status':'PASS','classification':'DEVELOPMENT functional smoke, not publication measurement'}
            except Exception as e:
                results[path]={'status':'FAIL','error':str(e),'error_type':type(e).__name__}
            print(json.dumps({path:results[path]}),flush=True)
    (ROOT/'outputs/comparison-smoke.json').write_text(json.dumps({'results':results,'records':out.relative_to(ROOT).as_posix()},indent=2)+'\n')
    return 0 if all(r['status']=='PASS' for r in results.values()) else 1

if __name__=='__main__':raise SystemExit(main())
