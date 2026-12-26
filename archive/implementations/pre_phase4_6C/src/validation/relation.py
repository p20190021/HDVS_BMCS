"""One exact Algorithm1 relation shared by future subscriber/adjudicator callers."""
from dataclasses import dataclass
from eth_utils import keccak
from crypto.mask import checked_matrix,LOW,HIGH

U=10000
ALGORITHM=keccak(text='HDVS-BMCS-V4E-ALGORITHM1-U10000-HALFUP-V1')
FALLBACK=keccak(text='HDVS-BMCS-V4E-ANY-INVALID-ZERO-EPOCH-V1')


class InvalidCohort(ValueError):
    """Full-roster numerical validation is undefined; never drop a peer."""


@dataclass(frozen=True)
class ValidationResult:
    publishers: tuple
    acceptance: tuple
    scores: tuple


def validate(reports,publishers,sigma,smt_u,mtv_u):
    publishers=tuple(publishers)
    if not publishers or len(set(publishers))!=len(publishers) or set(reports)!=set(publishers):
        raise InvalidCohort('missing/extra/duplicate frozen publisher')
    if type(sigma)!=int or not 0<=sigma<2**32 or any(type(v)!=int or not 0<=v<=U for v in (smt_u,mtv_u)):
        raise ValueError('validation parameter range')
    matrices=[]
    for pid in publishers:
        try:matrices.append(checked_matrix(reports[pid],LOW,HIGH))
        except (ValueError,TypeError) as exc:raise InvalidCohort('invalid full-cohort input') from exc
    N=len(publishers);m=len(matrices[0]);n=len(matrices[0][0])
    if N>65535 or any(len(d)!=m or len(d[0])!=n for d in matrices):raise InvalidCohort('cohort shape')
    A=[[0]*m for _ in publishers];S=[[0]*m for _ in publishers]
    for x in range(m):
        # Store integer match counts, never rounded pair similarities.
        counts=[[0]*N for _ in publishers]
        for i in range(N):
            for j in range(i+1,N):
                q=sum(abs(a-b)<=sigma for a,b in zip(matrices[i][x],matrices[j][x]))
                counts[i][j]=counts[j][i]=q
        for i in range(N):
            neighbors=[j for j in range(N) if j!=i and U*counts[i][j]>=n*smt_u]
            q=len(neighbors)
            if q and U*(1+q)>=N*mtv_u:
                A[i][x]=1
                S[i][x]=(2*U*sum(counts[i][j] for j in neighbors)+n*q)//(2*n*q)
    return ValidationResult(publishers,tuple(map(tuple,A)),tuple(map(tuple,S)))
