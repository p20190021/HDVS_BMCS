"""One prescribed accountability scenario, using existing production test helpers."""
import os,subprocess,sys,json
from .campaign import ROOT
from experiments.instrumentation.records import RunStore,dump

def run(row,output,ident):
    if row['configuration']['scenario']=='unavailable':return {'status':'EXCLUDED','new_observations':0,'reason':'Researcher continuation decision; availability outside threat model.'}
    store=RunStore(output,ident,{'profile':{'name':'reference-cap','rpc':'http://127.0.0.1:18546'},'configuration':row['configuration']});rec=store.begin(True)
    if rec is None:return {'status':'SKIPPED_COMPLETED'}
    dump(store.attempt/'scenario_request.json',row)
    env=os.environ.copy();env['HDVS_SCENARIO_ATTEMPT']=str(store.attempt.resolve());env['HDVS_CHECK_OUTPUT']=str(store.attempt.resolve());env['PYTHONDONTWRITEBYTECODE']='1'
    try:
        result=subprocess.run([sys.executable,'-B','-W','ignore','scripts/run_integration_regressions.py','experiments/readiness/scenario_bridge.py','-q','--disable-warnings','--junitxml='+str((store.attempt/'scenario.xml').resolve())],cwd=ROOT,env=env,stdout=(store.attempt/'runner.stdout.txt').open('w'),stderr=(store.attempt/'runner.stderr.txt').open('w'))
        assert result.returncode==0,'Focused scenario adapter failed; retained XML and receipts'
        assert json.loads((store.attempt/'scenario_result.json').read_text())['status']=='PASS'
        store.finish('SUCCESS');return {'status':'SUCCESS','directory':str(store.attempt)}
    except Exception:
        store.finish('FAILED');raise
