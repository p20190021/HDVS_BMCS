"""Public v0.9 workloads; explicit fixtures and protocol RNG remain separate."""
import sys,random,json,hashlib
from dataclasses import asdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'src'))
from experiments.instrumentation.workloads import Workload

class TrialWorkload:
    def __init__(self,row):
        cfg=row['configuration'];seed=row.get('dataset_seed');self.cfg=cfg
        fields={k:v for k,v in cfg.items() if k in Workload.__dataclass_fields__};fields['seed']=seed if isinstance(seed,int) else 0
        fields.setdefault('candidates',fields.get('publishers',6));self.base=Workload(**fields)
    def __getattr__(self,key):return getattr(self.base,key)
    def cohorts(self):
        if 'explicit_originals' in self.cfg:return (tuple(tuple(tuple(r) for r in p) for p in self.cfg['explicit_originals']),)
        if self.base.fixture=='accountability':
            fields=asdict(self.base);fields['fixture']='runtime';templates=Workload(**fields).cohorts()
            order=list(range(self.base.publishers));random.Random(self.base.seed).shuffle(order)
            return tuple(tuple(tuple(tuple(cohort[0][x][y]+i%2+(20*(i-3) if i>=4 else 0) for y in range(self.base.columns)) for x in range(self.epoch_rows)) for i in order) for cohort in templates)
        data=self.base.cohorts()
        if self.base.fixture=='numerical' and 1015<=self.base.seed<=1019:
            fields=asdict(self.base);fields['fixture']='runtime';raw=Workload(**fields).cohorts();data=[[list(map(list,p)) for p in cohort] for cohort in raw]
            rng=random.Random(self.base.seed);order=list(range(self.base.publishers));rng.shuffle(order);coords=list(range(self.base.columns));rng.shuffle(coords);matches=set(coords[:self.base.columns//2])
            for cohort in data:
                for p in order[self.base.publishers//2:]:
                    for row in cohort[p]:
                        for y in range(self.base.columns):
                            if y not in matches:row[y]+=4
            data=tuple(tuple(tuple(tuple(r) for r in p) for p in cohort) for cohort in data)
        return data
    def attacked_epochs(self):return self.cfg['explicit_attacks'] if 'explicit_attacks' in self.cfg else self.base.attacked_epochs()
    def manifest(self):
        return {**asdict(self.base),'generator_version':'v0.9-public-v1','epoch_rows':self.epoch_rows,'cohort_sha256':[hashlib.sha256(json.dumps(d).encode()).hexdigest() for d in self.cohorts()],'attacked_epochs':self.attacked_epochs(),'explicit_fixture':self.cfg.get('fixture_name'),'actual_adjudication_fraction':str(len(self.attacked_epochs()))+'/'+str(self.epochs),'experimental_configuration':self.cfg}
