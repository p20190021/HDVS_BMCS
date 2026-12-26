"""Independent E2 accounting adapter; expectations never read contract outputs."""
import importlib.util,json
from .campaign import ROOT
from experiments.baselines.shared.reference import oracle
spec=importlib.util.spec_from_file_location('readiness_independent_money',ROOT/'tests/financial_reference.py')
money=importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name]=money;spec.loader.exec_module(money)

class Audit:
    def __init__(self,workload):
        self.terms=money.Terms();self.N=workload.publishers;self.NS=workload.subscribers
        self.shapes=[(len(d[0]),len(d[0][0])) for d in workload.cohorts()]
        self.pub,self.sub,self.budget,self.reserve=self.terms.advances(self.N,self.shapes)
        self.expected=[];self.wrong=[0]*self.NS;self.spent=[0]*self.NS;self.charges=[0]*self.NS;self.rewards=[0]*self.N
        attacks=workload.attacked_epochs()
        for e,raw in enumerate(workload.cohorts()):
            reference=oracle(raw,workload.sigma,workload.smt,workload.mtv)
            guilty=e%self.NS if e in attacks else None
            ordinary,paid,rewards,charges=money.epoch(reference['acceptance'],reference['scores'],self.shapes[e][1],self.NS,self.terms,guilty)
            if guilty is not None:self.wrong[guilty]+=1
            self.spent=[a+b for a,b in zip(self.spent,paid)];self.charges=[a+b for a,b in zip(self.charges,charges)];self.rewards=[a+b for a,b in zip(self.rewards,rewards)]
            self.expected.append({'epoch':e,'assigned_subscriber_index':e%self.NS,'guilty_subscriber_index':guilty,'original_domain_reference':reference,'ordinary_publisher_costs':ordinary,'subscriber_sensing_obligations':paid,'publisher_rewards':rewards,'verification_tariffs':charges})
    def start(self,w3,broker,task,setup,config,preformation_balances):
        assert tuple(config[7])==(10000,50000,2520,2520,2520,2520,10,2,1,200,1000,2000,30000),'E2 terms differ from v0.9'
        self.subscribers=list(setup.subscribers);self.publishers=list(setup.publishers);self.sp=config[1]
        self.initial_funds={p:list(task.functions.funds(p).call()) for p in (*self.subscribers,*self.publishers)}
        self.initial_balances=preformation_balances;self.initial_reputations={p:broker.functions.reputationOf(p).call() for p in (*self.subscribers,*self.publishers)}
        assert all(self.initial_reputations[p]==5000 for p in self.initial_reputations)
        assert all(sum(self.initial_funds[p][:4])==(self.sub if p in self.subscribers else self.pub) for p in self.initial_funds)
    def settle(self,w3,broker,task,outputs):
        expected={p:self.sub-self.spent[i]-self.charges[i]-self.terms.fee for i,p in enumerate(self.subscribers)}
        expected.update({p:self.pub+self.rewards[i] for i,p in enumerate(self.publishers)})
        expected[self.sp]=self.NS*self.terms.fee+sum(self.charges)
        actual={p:task.functions.funds(p).call()[4] for p in expected}
        expected_rep={p:money.reputation(self.initial_reputations[p],self.terms,wrong=self.wrong[i],successful=True) for i,p in enumerate(self.subscribers)}
        expected_rep.update({p:money.reputation(self.initial_reputations[p],self.terms,successful=True) for p in self.publishers})
        actual_rep={p:broker.functions.reputationOf(p).call() for p in expected_rep}
        assert actual==expected and actual_rep==expected_rep
        assert sum(actual.values())==self.N*self.pub+self.NS*self.sub==w3.eth.get_balance(task.address)
        for expected_epoch,observed in zip(self.expected,outputs):
            ref=expected_epoch['original_domain_reference'];assert observed['acceptance']==tuple(map(tuple,ref['acceptance'])) and observed['scores']==tuple(map(tuple,ref['scores']))
        self.result={'status':'PASS','expectations_source':'tests/financial_reference.py plus independent original-domain Fraction oracle; computed before protocol results','terms':{k:str(v) for k,v in self.terms.__dict__.items()},'initial_balances':self.initial_balances,'initial_deposits':self.initial_funds,'initial_reputations':self.initial_reputations,'subscriber_advance':str(self.sub),'publisher_advance':str(self.pub),'epochs':[{**e,'accepted_claim':o['initial_claim'],'independent_verified_result':o['independent_result'],'authoritative_result':{'acceptance':o['acceptance'],'scores':o['scores'],'flags':o['flags']}} for e,o in zip(self.expected,outputs)],'subscribers':self.subscribers,'publishers':self.publishers,'subscriber_sensing_obligations':self.spent,'verification_tariffs':self.charges,'additional_liabilities':[self.spent[j]-sum(sum(e['ordinary_publisher_costs']) for e in self.expected) for j in range(self.NS)],'subscriber_plot_liability':[a+b for a,b in zip(self.spent,self.charges)],'publisher_rewards':self.rewards,'service_fees':str(self.NS*self.terms.fee),'refunds':{p:str(expected[p]) for p in self.subscribers},'expected_credits':{p:str(v) for p,v in expected.items()},'actual_credits':{p:str(v) for p,v in actual.items()},'expected_reputation':expected_rep,'actual_reputation':actual_rep,'wrong_claim_counts':self.wrong,'conservation_error_wei':'0','withdrawals':[]}
    def withdrawal(self,w3,who,before,receipt):
        tx=w3.eth.get_transaction(receipt.transactionHash);after=w3.eth.get_balance(who);gas=receipt.gasUsed*tx['gasPrice']
        assert after-before+gas==int(self.result['expected_credits'][who])
        self.result['withdrawals'].append({'actor':who,'balance_before':str(before),'balance_after':str(after),'external_gas_cost':str(gas),'protocol_receipt':self.result['expected_credits'][who],'transaction':receipt.transactionHash.hex()})

def run(row,output,ident):
    from .data import TrialWorkload
    from experiments.instrumentation.run import execute_one
    from experiments.instrumentation.chain import Profile
    w=TrialWorkload(row);w.audit_financial=True
    return execute_one('HDVS',w,output,row['trial_id'],Profile(),True,trial_identity=ident)
