"""Independent exact-arithmetic financial oracle; stdlib only, no production accounting imports."""
from dataclasses import dataclass
from fractions import Fraction

class UnsupportedDomain(ValueError):pass

def exact(value):
    value=Fraction(value)
    if value.denominator!=1:raise UnsupportedDomain('unapproved monetary rounding/residual')
    return value.numerator

@dataclass(frozen=True)
class Terms:
    cps:int=10000
    fv:int=50000
    fee:int=30000
    nh:int=10
    ckg:int=2520
    fkv:int=2520
    fc:int=2520
    incentive:int=2520
    alpha:Fraction=Fraction(2)
    delta:int=200
    delta_v:int=1000
    delta_kg:int=2000
    def security(self):return self.nh*self.ckg+self.fkv+self.fc+self.incentive
    def subscriber_security(self):return exact(self.alpha*self.security())
    def advances(self,N,shapes):
        budget=N*self.cps*sum(m*n for m,n in shapes);reserve=len(shapes)*self.fv
        return self.security(),budget+self.subscriber_security()+reserve+self.fee,budget,reserve


def epoch(A,S,n,subscribers,terms,guilty=None):
    if len(A)!=len(S) or any(len(a)!=len(s) for a,s in zip(A,S)):raise ValueError('financial input shape')
    ordinary=[]
    for ar,sr in zip(A,S):
        ordinary.append(sum(exact(Fraction(a*s*n*terms.cps,10000)) for a,s in zip(ar,sr)))
    per_sub=[sum(ordinary)]*subscribers
    rewards=[subscribers*b for b in ordinary]
    if guilty is not None:
        extra=[len(A[i])*n*terms.cps-b for i,b in enumerate(ordinary)]
        per_sub[guilty]+=sum(extra);rewards=[r+d for r,d in zip(rewards,extra)]
    charges=[terms.fv if guilty==i else 0 for i in range(subscribers)]
    return ordinary,per_sub,rewards,charges


def gdh(security,terms,recipients,successful=False,sp=False):
    if not 0<recipients<=terms.nh:raise UnsupportedDomain('zero/excess affected recipients')
    challenge=terms.fc+(0 if sp else terms.incentive) if successful else 0
    remaining=security-terms.fkv-challenge
    if remaining<0:raise ValueError('insufficient security')
    return {'verification':terms.fkv,'challenge':challenge,'per_recipient':exact(Fraction(remaining,recipients))}


def reputation(old,terms,wrong=0,gdh_fault=False,successful=False,fulfilled=True):
    if gdh_fault:return max(0,old-terms.delta_kg)
    if wrong:return max(0,old-wrong*terms.delta_v)
    return min(10000,old+terms.delta) if successful and fulfilled else old
