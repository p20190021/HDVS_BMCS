"""Public sensing seeds only. Cryptographic randomness is never seeded here."""
from dataclasses import dataclass,asdict
import hashlib,json,math,random
from .records import ROOT

@dataclass(frozen=True)
class Workload:
    seed:int
    publishers:int=6
    subscribers:int=1
    candidates:int=12
    epochs:int=1
    rows:int=5
    columns:int=10
    mode:str='per_epoch'
    total_rows:int=100
    sigma:int=1
    smt:int=5000
    mtv:int=6666
    adjudication_percent:int=0
    fixture:str='runtime'
    def __post_init__(self):
        assert self.publishers>=2 and self.subscribers>0 and self.epochs>0 and self.candidates>=self.publishers
        assert self.mode in ('per_epoch','fixed_total')
        assert self.fixture in ('runtime','F0','numerical','accountability')
        assert self.mode!='fixed_total' or self.total_rows%self.epochs==0
        assert 0<=self.adjudication_percent<=100 and self.epochs*self.adjudication_percent%100==0
    @property
    def epoch_rows(self):return self.total_rows//self.epochs if self.mode=='fixed_total' else self.rows
    def cohorts(self):
        rng=random.Random(self.seed);m=self.total_rows if self.mode=='fixed_total' else self.rows*self.epochs;n=self.columns;N=self.publishers
        # Generate the complete chronological sensing sequence exactly once.
        base=[[100+2*x+round(10*math.sin(2*math.pi*y/max(1,n))) for y in range(n)] for x in range(m)]
        data=[]
        for i in range(N):
            matrix=[]
            for x in range(m):
                row_rng=random.Random(f'sensing-v1:{self.seed}:{i}:{x}')
                matrix.append([base[x][y]+row_rng.choice((-1,0,1)) for y in range(n)])
            data.append(matrix)
        if self.fixture=='F0':
            from protocol.integrated import synthetic_cohort
            assert (N,self.epoch_rows,n)==(6,5,10)
            return tuple(synthetic_cohort(N,5,10) for e in range(self.epochs))
        if self.fixture=='numerical':
            assert 1000<=self.seed<=1019
            section=(self.seed-1000)//5
            if section in (1,2):
                for i in rng.sample(range(N),section):
                    for x in range(m):
                        shift=rng.choice((-1,1))*rng.randint(2,8);data[i][x]=[v+shift for v in data[i][x]]
            elif section==3:
                order=list(range(N));rng.shuffle(order)
                for k,i in enumerate(order):
                    if k>=N//2:
                        for x in range(m):
                            for y in range(n//2,n):data[i][x][y]+=4
        if self.fixture=='accountability':
            assert 4000<=self.seed<=4009
            for i in range(N):
                offset=0 if i<4 else 20*(i-3)
                data[i]=[[base[x][y]+i%2+offset for y in range(n)] for x in range(m)]
        width=self.epoch_rows
        return tuple(tuple(tuple(tuple(row) for row in matrix[e*width:(e+1)*width]) for matrix in data) for e in range(self.epochs))
    def attacked_epochs(self):
        order=list(range(self.epochs));random.Random(self.seed+810000).shuffle(order)
        return sorted(order[:self.epochs*self.adjudication_percent//100])
    def manifest(self):
        data=self.cohorts();return {**asdict(self),'epoch_rows':self.epoch_rows,'cohort_sha256':[hashlib.sha256(json.dumps(c).encode()).hexdigest() for c in data],'attacked_epochs':self.attacked_epochs()}

def effectiveness(seed,amplitude,affected):
    assert 2000<=seed<=2099 and amplitude in (0,1,2,3,4,8) and affected in (1,2)
    rng=random.Random(seed);base=[[round(100+10*math.sin(2*math.pi*y/10)+2*x) for y in range(10)] for x in range(5)]
    data=[[[base[x][y]+rng.choice((-1,0,1)) for y in range(10)] for x in range(5)] for i in range(6)]
    order=list(range(6));rng.shuffle(order);labels=[[0]*5 for i in range(6)]
    signs=[[rng.choice((-1,1)) for x in range(5)] for i in range(6)]
    for i in order[:affected]:
        for x in range(5):
            data[i][x]=[v+signs[i][x]*amplitude for v in data[i][x]];labels[i][x]=int(amplitude>0)
    return data,labels

def seed_manifest():
    groups={
        'RQ1_numerical':list(range(1000,1020)),'RQ1_effectiveness':list(range(2000,2100)),
        'RQ1_plausible_fabrication':list(range(3000,3100)),'RQ1_accountability':list(range(4000,4010)),
        'RQ2_GDH':{f'config_{i}':list(range(50000+10*i,50010+10*i)) for i in range(9)},
        'RQ2_evidence':{f'config_{i}':list(range(51000+10*i,51010+10*i)) for i in range(3)},
        'E4':{f'config_{i}':list(range(60000+10*i,60010+10*i)) for i in range(7)},
        'E5_E6a_shared_reference':list(range(64000,64010)),
        'E6b_E7_epoch_partitions':{f'NE_{ne}':list(range(70000,70010)) for ne in (1,5,10,20)},
        'E6c_E7_subscribers':{f'NS_{ns}':list(range(71000,71010)) for ns in (1,2,3,4,5)},
        'warmup':list(range(90000,90010)),'development':[990001,990002]}
    # These are deliberate paired seed reuse, not extra independent samples.
    groups['E6b_E7_epoch_partitions']['NE_20']=groups['E5_E6a_shared_reference']
    groups['E6c_E7_subscribers']['NS_1']=groups['E5_E6a_shared_reference']
    # All NE choices must share one total dataset; use the reference seeds for all partitions.
    for ne in (1,5,10,20):groups['E6b_E7_epoch_partitions'][f'NE_{ne}']=groups['E5_E6a_shared_reference']
    for ns in (1,2,3,4,5):groups['E6c_E7_subscribers'][f'NS_{ns}']=groups['E5_E6a_shared_reference']
    orders=[];base_paths=['MOCV','TPV-V','HDVS-M','HDVS-A'];random.Random(91000).shuffle(base_paths)
    for trial in range(10):
        rotation=trial%4;paths=base_paths[rotation:]+base_paths[:rotation]
        orders.append({'trial':trial,'paths':paths,'order_seed':91000+trial})
    return {'schema_version':'1.0','status':'PROPOSED_OPERATIONAL_SEEDS_PENDING_RESEARCHER_APPROVAL','formal_execution_authorized':False,'groups':groups,'bootstrap_seed':29001,'bootstrap_resamples':2000,'trial_order':orders,'default_independent_paired_trials':10,'warmups_are_not_samples':True,'reuse':'Identical underlying seed across epoch/subscriber variants is deliberate pairing. Shared E5/E6/E7 observations reuse run IDs only with identical workload/boundary/source. Other operational seed ranges do not overlap. No cryptographic RNG is seeded.'}

def boundary_fixtures():
    """Prescribed public deterministic numerical inputs; preparation only, no execution."""
    cases=[]
    def add(name,data,sigma=1,smt=5000,mtv=6666,**tags):cases.append({'name':name,'originals':data,'sigma':sigma,'smt':smt,'mtv':mtv,**tags})
    def offsets(values,n=10):return [[[10*y+value for y in range(n)]] for value in values]
    for distance in (0,1,2):add('tolerance_'+str(distance),offsets([0,distance,distance,distance,20,40]))
    for k in (4,5,6):add('SMT_count_'+str(k),[[[10*y for y in range(10)]]]+[[[10*y+(0 if y<k else 10) for y in range(10)]] for _ in range(3)]+offsets([40,80]))
    for votes in (3,4,5):add('majority_votes_'+str(votes),offsets([0]*votes+[20*(i+1) for i in range(6-votes)]))
    add('majority_equality',offsets([0,0,0,20,40,60]),mtv=5000)
    add('zero_peers',offsets([0,10,20,30,40,50]),mtv=1666)
    add('half_up_5313',[[[0]*32]]+[[[0]*17+[10*i]*15] for i in range(1,4)]+[[[40]*32],[[80]*32]])
    add('single_value',offsets([0,0,1,1,20,40],1))
    from protocol.integrated import synthetic_cohort
    F0=synthetic_cohort(6,5,10)
    permutation=(5,2,0,4,1,3);add('F0_permutation',[F0[i] for i in permutation],publisher_remapping=permutation)
    add('F0_negative',[[[v-1000 for v in row] for row in matrix] for matrix in F0])
    add('legal_original_limits',[[[-2**31+i],[2**31-1-i]] for i in range(6)],sigma=1)
    assert len(cases)==16
    return cases

def plausible_fabrication(seed):
    assert 3000<=seed<=3099
    raw=Workload(seed).cohorts()[0]
    # Designated publisher samples the same latent/noise law; labels indicate fabrication,
    # not a numerical defect or a promise of rejection.
    return raw,{'designated_publisher':0,'physical_provenance_established':False}
