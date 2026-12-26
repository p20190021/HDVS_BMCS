from fractions import Fraction
import random
import pytest
from validation.relation import validate,InvalidCohort,U
from crypto.mask import transform


def printed_oracle(reports,order,sigma,smt,mtv):
    # Independent exact-rational reading of printed Algorithm1 (AV includes self).
    A=[];S=[];N=len(order);m=len(reports[order[0]]);n=len(reports[order[0]][0])
    for pid in order:
        ar=[];sr=[]
        for x in range(m):
            av=1;total=Fraction(0)
            for other in order:
                if other==pid:continue
                sim=Fraction(100*sum(abs(a-b)<=sigma for a,b in zip(reports[pid][x],reports[other][x])),n)
                if sim>=Fraction(smt,100):av+=1;total+=sim
            accepted=av>1 and Fraction(100*av,N)>=Fraction(mtv,100)
            ar.append(int(accepted));score=100*total/(av-1) if accepted else Fraction(0)
            sr.append((2*score.numerator+score.denominator)//(2*score.denominator))
        A.append(tuple(ar));S.append(tuple(sr))
    return tuple(A),tuple(S)


def test_no_self_average_and_inclusive_thresholds():
    data={'a':((0,10),),'b':((1,10),),'c':((9,10),)}
    out=validate(data,('a','b','c'),1,5000,10000)
    assert out.acceptance==((1,),(1,),(1,)) and out.scores==((7500,),(7500,),(5000,))
    # SMT100%: only a,b qualify; 2/3 majority accepted without rounding.
    assert validate(data,('a','b','c'),1,10000,6666).acceptance==((1,),(1,),(0,))
    assert validate(data,('a','b','c'),1,10000,6667).acceptance==((0,),(0,),(0,))


def test_no_intermediate_rounding_and_half_up():
    a=((0,)*32,);b=((0,)+(1,)*31,)
    assert validate({'a':a,'b':b},('a','b'),0,312,10000).scores==((313,),(313,))
    assert validate({'a':a,'b':b},('a','b'),0,313,10000).scores==((0,),(0,))
    # Pair10000/6 below1667, no rounded qualification.
    assert validate({'a':((0,)*6,),'b':((0,1,1,1,1,1),)},('a','b'),0,1667,0).acceptance==((0,),(0,))


def test_zero_threshold_and_single_publisher():
    assert validate({'p':((9,),)},('p',),0,0,0).scores==((0,),)
    out=validate({'a':((0,),),'b':((9,),)},('a','b'),0,0,10000)
    assert out.acceptance==((1,),(1,)) and out.scores==((0,),(0,))


@pytest.mark.parametrize('bad',[None,(),((1,), (1,2)),((1.2,),)])
def test_invalid_cohort_never_removed(bad):
    with pytest.raises(InvalidCohort):validate({'a':((1,),),'b':bad},('a','b'),0,0,0)
    with pytest.raises(InvalidCohort):validate({'a':((1,),)},('a','b'),0,0,0)


def test_original_transformed_and_independent_printed_equivalence():
    rng=random.Random(814) # deterministic nonsecret test data, never crypto entropy
    for N,m,n in [(1,1,1),(2,2,32),(3,2,3),(4,1,7)]:
        order=tuple('p'+str(i) for i in range(N));data={p:tuple(tuple(rng.randrange(-10,11) for _ in range(n)) for _ in range(m)) for p in order}
        mask=tuple(tuple(rng.randrange(-2**63,2**63) for _ in range(n)) for _ in range(m));masked={p:transform(data[p],mask) for p in order}
        for sigma,smt,mtv in [(0,0,0),(1,5000,10000),(3,3333,6667),(20,10000,10000)]:
            result=validate(data,order,sigma,smt,mtv)
            assert result==validate(masked,order,sigma,smt,mtv)
            assert (result.acceptance,result.scores)==printed_oracle(data,order,sigma,smt,mtv)


def test_signed_extreme_difference_and_canonical_roster():
    reports={'last':((2**31-1,),),'first':((-2**31,),)}
    out=validate(reports,('first','last'),2**32-1,10000,10000)
    assert out.publishers==('first','last') and out.scores==((10000,),(10000,))
    assert validate(reports,('first','last'),2**32-2,10000,10000).acceptance==((0,),(0,))
    with pytest.raises(InvalidCohort):validate(reports,('first','first'),0,0,0)
