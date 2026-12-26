"""Small equation checks with E2 terms; not the paired E2/F0 experimental campaign."""
import unittest,json
from pathlib import Path
from fractions import Fraction
from financial_reference import Terms,exact,epoch,gdh,reputation,UnsupportedDomain

class FinancialReferenceChecks(unittest.TestCase):
    def test_deposits_and_validator_specific_conservation(self):
        p=Terms();pub,sub,budget,reserve=p.advances(6,[(5,10)]*3)
        self.assertEqual((pub,sub,budget,reserve),(32760,9245520,9000000,150000))
        # Structurally valid authoritative outputs, deliberately not asserted to be F0 outputs.
        S=tuple((score,)*5 for score in [10000,5000,0,7500,2500,0]);A=tuple(tuple(int(v>0) for v in row) for row in S)
        baseline=[epoch(A,S,10,3,p) for _ in range(3)]
        corrected=[epoch(A,S,10,3,p,guilty=1 if e==1 else None) for e in range(3)]
        initial=6*pub+3*sub
        records=[]
        for name,run in [('ordinary',baseline),('one_incorrect_claim',corrected)]:
            spent=[sum(e[1][i] for e in run) for i in range(3)];charges=[sum(e[3][i] for e in run) for i in range(3)]
            rewards=[sum(e[2][i] for e in run) for i in range(6)]
            refunds=[sub-spent[i]-charges[i]-p.fee for i in range(3)]
            sp=3*p.fee+sum(charges)
            self.assertEqual(initial,sum(refunds)+sum(rewards)+6*pub+sp)
            records.append({'case':name,'sensing':spent,'verification':charges,'publisher_rewards':rewards,'refunds':refunds,'sp':sp,'conservation_error':0})
        self.assertEqual(records[0]['sensing'],[3750000]*3)
        self.assertEqual(records[1]['sensing'],[3750000,5500000,3750000])
        self.assertEqual(records[1]['verification'],[0,50000,0])
        path=Path('archive/source_changes/phase4_4A/reference_results.json');path.write_text(json.dumps({'terms':'Prescribed E2 parameters; illustrative authoritative outputs, not F0/RQ measurements','deposits':{'publisher':pub,'subscriber':sub},'cases':records},indent=2))
    def test_gdh_exact_splits_and_policy_guards(self):
        p=Terms()
        for security in [p.security(),p.subscriber_security()]:
            for success,sp in [(False,False),(True,False),(True,True)]:
                for count in range(1,11):
                    split=gdh(security,p,count,success,sp)
                    self.assertEqual(security,split['verification']+split['challenge']+count*split['per_recipient'])
        for count in [0,11]:
            with self.assertRaises(UnsupportedDomain):gdh(p.security(),p,count)
        with self.assertRaises(UnsupportedDomain):exact(Fraction(1,3))
    def test_reputation_and_exceptional_zero_reward_policy(self):
        p=Terms();self.assertEqual(reputation(5000,p,wrong=2),3000)
        self.assertEqual(reputation(5000,p,gdh_fault=True,successful=True),3000)
        self.assertEqual(reputation(9999,p,successful=True),10000)
        self.assertEqual(reputation(1,p,wrong=2),0)
        self.assertEqual(reputation(5000,p,successful=True,fulfilled=False),5000)
        self.assertEqual(reputation(5000,p,successful=True),5200)
        zero=((0,)*5,)*6
        self.assertEqual(epoch(zero,zero,10,3,p)[1],[0,0,0])

if __name__=='__main__':unittest.main(verbosity=1)
