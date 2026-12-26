// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// Comparison-only exact Algorithm 1. No import by the proposed application.
library Algorithm1 {
    function evaluate(int256[][] calldata data,uint256 m,uint256 n,uint32 sigma,uint16 smt,uint16 mtv)
        internal pure returns(bytes memory output)
    {
        uint256 N=data.length;
        require(N>0 && N<=65535 && m>0 && n>0 && smt<=10000 && mtv<=10000,"shape/threshold");
        for(uint256 i;i<N;i++) {
            require(data[i].length==m*n,"matrix shape");
            for(uint256 k;k<data[i].length;k++)
                require(data[i][k]>=-9223372039002259456 && data[i][k]<=9223372039002259454,"numeric range");
        }
        output=new bytes(2*N*m);
        uint256[] memory counts=new uint256[](N*N);
        for(uint256 x;x<m;x++) {
            for(uint256 i;i<N;i++) for(uint256 j=i+1;j<N;j++) {
                uint256 matches;
                for(uint256 y;y<n;y++) {
                    int256 d=data[i][x*n+y]-data[j][x*n+y];
                    if(uint256(d<0?-d:d)<=sigma) matches++;
                }
                counts[i*N+j]=matches;counts[j*N+i]=matches;
            }
            for(uint256 i;i<N;i++) {
                uint256 peers;uint256 sum;
                for(uint256 j;j<N;j++) if(i!=j && 10000*counts[i*N+j]>=n*smt) {
                    peers++;sum+=counts[i*N+j];
                }
                if(peers>0 && 10000*(1+peers)>=N*mtv) {
                    uint256 score=(2*10000*sum+n*peers)/(2*n*peers);
                    uint256 pos=2*(i*m+x);uint256 cell=16384+score;
                    output[pos]=bytes1(uint8(cell>>8));output[pos+1]=bytes1(uint8(cell));
                }
            }
        }
    }
}
