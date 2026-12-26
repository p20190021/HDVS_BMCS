"""Independent numerical and financial checks of retained Phase4.4C lifecycle records."""
import json,sys,runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tests'))
from financial_reference import Terms,epoch,reputation
from protocol.integrated import synthetic_cohort
oracle=runpy.run_path(str(ROOT/'RQ1 experiments/scripts/reference.py'))['oracle']

def check(path):
    d=json.loads(path.read_text());assert d['status']=='PASS',d.get('error')
    w=d['workload'];N=w['NRP'];m=w['m'];n=w['n'];ns=w['NS'];ne=w['NE']
    original=oracle(synthetic_cohort(N,m,n),1,5000,6666)
    terms=Terms(nh=d['financial_terms']['NH'])
    pub,sub,budget,reserve=terms.advances(N,[(m,n)]*ne)
    spent=[0]*ns;charges=[0]*ns;rewards=[0]*N;wrong=[0]*ns;checked=0
    def packed(A,S,F):
        return N.to_bytes(4,'big')+bytes(F)+b''.join(((a<<14)|s).to_bytes(2,'big') for ar,sr in zip(A,S) for a,s in zip(ar,sr))
    for e,actual in enumerate(d['epoch_outputs']):
        A=original['acceptance'];S=original['scores'];F=original['flags']
        assert (actual['signed_acceptance'],actual['signed_scores'],actual['signed_flags'])==(A,S,F)
        incorrect=d['scenario']=='mismatch' and e==min(1,ne-1)
        posted=[row[:] for row in S]
        if incorrect:posted[0][0]=max(0,posted[0][0]-1)
        assert bytes.fromhex(actual['original_compact'])==packed(A,posted,F)
        assert bytes.fromhex(actual['authoritative_compact'])==(packed(A,S,F) if incorrect else b'')
        _,costs,paid,fees=epoch(A,S,n,ns,terms,guilty=e%ns if incorrect else None)
        for i in range(ns):spent[i]+=costs[i];charges[i]+=fees[i]
        for i in range(N):rewards[i]+=paid[i]
        if incorrect:wrong[e%ns]+=1
        checked+=N*m
    expected={who:terms.security() for who in d['reserved_publishers']}
    for i,who in enumerate(d['selected_publishers']):expected[who]+=rewards[i]
    for i,who in enumerate(d['subscribers']):expected[who]=sub-spent[i]-charges[i]-terms.fee
    expected[d['service_provider']]=ns*terms.fee+sum(charges)
    assert expected==d['payouts']
    assert d['conservation_error_wei']==0
    for i,who in enumerate(d['subscribers']):assert d['reputation'][who]==reputation(5000,terms,wrong=wrong[i],successful=True)
    for who in d['reserved_publishers']:assert d['reputation'][who]==reputation(5000,terms,successful=who in d['selected_publishers'])
    assert all(t['status']==1 and t['gas_allowance']<=16777216 and t['gas_used']<=16777216 for t in d['transactions'])
    formation=[t for t in d['transactions'] if t['operation'] in ['task_creation','funded_subscription']]
    return {'execution':path.parent.name,'status':'PASS','publisher_rows_compared':checked,'original_and_corrected_compact_bytes_exact':True,'numerical_disagreements':0,'payout_discrepancy_wei':0,'conservation_error_wei':0,'creation_and_creator_subscription_gas':sum(t['gas_used'] for t in formation[:2]),'formation_transactions':formation[:2]}

if __name__=='__main__':
    p=ROOT/'archive/source_changes/phase4_4C'
    rows=[check(p/name/'execution.json') for name in ['after_epochs20','after_publishers30','after_rows100']]
    (p/'independent_reference_checks.json').write_text(json.dumps(rows,indent=2)+'\n')
    print(json.dumps(rows))
