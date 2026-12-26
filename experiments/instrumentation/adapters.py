"""Scoped experimental adaptations; no frozen source changes or secret exports."""
from contextlib import contextmanager
import os,sys,json

@contextmanager
def adapted(chain,clock,detailed_profile=False):
    import protocol.deployment as deployment
    import experiments.baselines.shared.fixture as fixture
    import experiments.baselines.tpv.run as tpv
    old_gas=deployment.transaction_gas;old_cap=deployment.enforce_transaction_cap;changed=[]
    replacements={old_gas:lambda w3:min(chain.profile.transaction_cap,w3.eth.get_block('latest').gasLimit),old_cap:(old_cap if chain.profile.name=='reference-cap' else lambda w3:None)}
    # Only imported function bindings change temporarily in this experimental process.
    for module in list(sys.modules.values()):
        if module is None or not getattr(module,'__name__','').startswith(('protocol.','experiments.baselines.')):continue
        for name in ('transaction_gas','enforce_transaction_cap'):
            value=getattr(module,name,None)
            if value in (old_gas,old_cap):changed.append((module,name,value));setattr(module,name,replacements[value])
    for module in (fixture,tpv):changed.append((module,'advance',module.advance));module.advance=clock.advance
    env={k:os.environ.get(k) for k in ('HDVS_MEASUREMENT_DIR','HDVS_MEASUREMENT_IDENTITY')}
    if detailed_profile:
        os.environ['HDVS_MEASUREMENT_DIR']=str(chain.records.directory.resolve());os.environ['HDVS_MEASUREMENT_IDENTITY']=json.dumps(chain.records.identity)
    else:
        os.environ.pop('HDVS_MEASUREMENT_DIR',None);os.environ.pop('HDVS_MEASUREMENT_IDENTITY',None)
    try:yield
    finally:
        for module,name,value in reversed(changed):setattr(module,name,value)
        for key,value in env.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value

def gdh_restart(chain,storage,workload,fault='participant'):
    """Optional future contribution-linked trace, not another phase4.6 execution."""
    import protocol.integrated as original
    from experiments.baselines.tpv.process import PrimaryProcess
    old_worker=original.EmulatorProcess;old_cohort=original.synthetic_cohort;index=[0];cohorts=workload.cohorts()
    def cohort(*args):
        value=cohorts[index[0]];index[0]+=1;return value
    original.EmulatorProcess=PrimaryProcess;original.synthetic_cohort=cohort
    try:
        return original.run_task(chain.w3,storage,chain.output/'gdh_restart',nrp=workload.publishers,ns=workload.subscribers,ne=workload.epochs,m=workload.epoch_rows,n=workload.columns,reservations=workload.candidates,scenario='setup-restart',setup_fault=fault)
    finally:original.EmulatorProcess=old_worker;original.synthetic_cohort=old_cohort
