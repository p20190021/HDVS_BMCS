// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "contracts/TaskTypes.sol";
contract MatchedCrypto {
error SharedCrypto();
    function signatureSigner(bytes32 digest,bytes calldata signature) public pure returns(address){
        require(signature.length==65,SharedCrypto());bytes32 r;bytes32 s;uint8 v;
        assembly ("memory-safe") {r:=calldataload(signature.offset) s:=calldataload(add(signature.offset,32)) v:=byte(0,calldataload(add(signature.offset,64)))}
        uint256 n=0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141;
        require(uint256(r)>0 && uint256(r)<n && uint256(s)>0 && uint256(s)<=n/2 && (v==27||v==28),SharedCrypto());
        return ecrecover(digest,v,r,s);
    }
    function _checkOutput(uint256 count,uint256 m,TaskTypes.Output memory v,bool emptyMatrices) private pure returns(bool flagged){
        require(v.flags.length==count,SharedCrypto());
        for(uint256 i;i<count;i++){require(v.flags[i]<=1,SharedCrypto());flagged=flagged||v.flags[i]!=0;}
        if(emptyMatrices){require(v.acceptance.length==0 && v.scores.length==0 && flagged,SharedCrypto());return flagged;}
        require(v.acceptance.length==count && v.scores.length==count,SharedCrypto());
        for(uint256 i;i<count;i++){
            require(v.acceptance[i].length==m && v.scores[i].length==m,SharedCrypto());
            for(uint256 j;j<m;j++)require(v.acceptance[i][j]<=1 && v.scores[i][j]<=10000 && (v.acceptance[i][j]!=0||v.scores[i][j]==0) && (!flagged||(v.acceptance[i][j]==0 && v.scores[i][j]==0)),SharedCrypto());
        }
    }
    function claimData(bytes calldata context,address validator,uint256 count,uint256 m,bytes calldata value) external pure returns(bytes memory encoded,bytes32 digest){
        TaskTypes.Output memory v;
        (v.acceptance,v.scores,v.flags)=abi.decode(value,(uint8[][],uint16[][],uint8[]));
        _checkOutput(count,m,v,false);encoded=abi.encode(v.acceptance,v.scores,v.flags);
        require(keccak256(value)==keccak256(encoded),SharedCrypto());
        digest=keccak256(abi.encode("CLAIM",context,validator,v.acceptance,v.scores,v.flags));
        encoded=_pack(v);
    }
    function _pack(TaskTypes.Output memory v) private pure returns(bytes memory packed){
        uint256 count=v.flags.length;uint256 m=v.acceptance.length==0?0:v.acceptance[0].length;
        packed=new bytes(4+count+2*count*m);
        uint32 size=uint32(count);assembly ("memory-safe") {mstore(add(packed,32),shl(224,size))}
        uint256 k=4+count;
        for(uint256 i;i<count;i++){
            packed[4+i]=bytes1(v.flags[i]);
            for(uint256 j;j<m;j++){
                uint16 cell=(uint16(v.acceptance[i][j])<<14)|v.scores[i][j];
                packed[k++]=bytes1(uint8(cell>>8));packed[k++]=bytes1(uint8(cell));
            }
        }
    }
}
