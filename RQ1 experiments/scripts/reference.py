"""Independent exact-rational reading of printed Algorithm 1, pp.11-12.

No production validation imports. Scores are rounded only after the peer mean.
"""
from fractions import Fraction

def oracle(matrices,sigma,smt_u,mtv_u):
    N=len(matrices);m=len(matrices[0]);n=len(matrices[0][0]);acceptance=[];scores=[]
    for i,own in enumerate(matrices):
        aa=[];ss=[]
        for row in range(m):
            peers=[]
            for j,other in enumerate(matrices):
                if i==j:continue
                proportion=sum(abs(own[row][y]-other[row][y])<=sigma for y in range(n))
                similarity=Fraction(proportion,n)
                if similarity>=Fraction(smt_u,10000):peers.append(similarity)
            ok=bool(peers) and Fraction(1+len(peers),N)>=Fraction(mtv_u,10000)
            aa.append(int(ok))
            mean=sum(peers,Fraction())/len(peers) if ok else Fraction()
            exact=10000*mean+Fraction(1,2)
            ss.append(exact.numerator//exact.denominator)
        acceptance.append(aa);scores.append(ss)
    return {'acceptance':acceptance,'scores':scores,'flags':[0]*N}

def verify_hand_examples():
    examples=[
      {'name':'three-publisher peer mean','inputs':[[[0,10]],[[1,10]],[[9,10]]],'sigma':1,'smt_u':5000,'mtv_u':10000,'expected':{'acceptance':[[1],[1],[1]],'scores':[[7500],[7500],[5000]],'flags':[0,0,0]},'working':'Q01=2,Q02=1,Q12=1; all qualify; peer means 3/4,3/4,1/2.'},
      {'name':'half-up exact tie','inputs':[[[0]*32],[[0]+[1]*31]],'sigma':0,'smt_u':312,'mtv_u':10000,'expected':{'acceptance':[[1],[1]],'scores':[[313],[313]],'flags':[0,0]},'working':'1/32=0.03125; 312.5 basis points rounds up to313; threshold312 qualifies.'},
      {'name':'no early rounding','inputs':[[[0]*32],[[0]+[1]*31]],'sigma':0,'smt_u':313,'mtv_u':10000,'expected':{'acceptance':[[0],[0]],'scores':[[0],[0]],'flags':[0,0]},'working':'312.5 is below313 before rounding; neither peer qualifies.'},
      {'name':'inclusive majority lower boundary','inputs':[[[0]],[[0]],[[10]]],'sigma':0,'smt_u':10000,'mtv_u':6666,'expected':{'acceptance':[[1],[1],[0]],'scores':[[10000],[10000],[0]],'flags':[0,0,0]},'working':'First two have 2/3 self-inclusive votes; 2/3>=0.6666; last has no peer.'},
      {'name':'majority upper adjacent unit','inputs':[[[0]],[[0]],[[10]]],'sigma':0,'smt_u':10000,'mtv_u':6667,'expected':{'acceptance':[[0],[0],[0]],'scores':[[0],[0],[0]],'flags':[0,0,0]},'working':'2/3<0.6667; no publisher accepted.'},
    ]
    for x in examples:assert oracle(x['inputs'],x['sigma'],x['smt_u'],x['mtv_u'])==x['expected'],x['name']
    return examples

def cases():
    z=[0]*32;v=[0]+[1]*31
    raw=[('consistent',[[[0,10]]]*6,1,5000,6666,0),
         ('no_qualified_peers',[[[i*10,i*10+2]] for i in range(6)],1,5000,6666,0),
         ('tolerance_similarity_boundary',[[[0,0]],[[1,2]],[[0,0]],[[0,0]],[[0,0]],[[0,0]]],1,5000,6666,0),
         ('majority_lower',[[[0]]]*4+[[[10]]]*2,0,10000,6666,0),
         ('majority_upper',[[[0]]]*4+[[[10]]]*2,0,10000,6667,0),
         ('half_up_and_smt_lower',[[z]]*3+[[v]]*3,0,312,0,0),
         ('smt_upper_no_intermediate_rounding',[[z]]*3+[[v]]*3,0,313,0,0),
         ('decimal_measurement_scale',[[[0,10]],[[1,10]],[[9,10]],[[0,10]],[[1,10]],[[9,10]]],1,5000,6666,1)]
    return [{'id':name,'input_scaled':data,'sigma':sig,'smt_u':smt,'mtv_u':mtv,'scale':scale,'m':len(data[0]),'n':len(data[0][0]),'kind':'correctness','claim':'correct'} for name,data,sig,smt,mtv,scale in raw]
