// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
/// Adopted fixed3072-bit full-group profile; one prime and one modexp invocation.
library DH3072 {
    error DHEncoding();
    function prime() internal pure returns(bytes memory){return hex"ffffffffffffffffadf85458a2bb4a9aafdc5620273d3cf1d8b9c583ce2d3695a9e13641146433fbcc939dce249b3ef97d2fe363630c75d8f681b202aec4617ad3df1ed5d5fd65612433f51f5f066ed0856365553ded1af3b557135e7f57c935984f0c70e0e68b77e2a689daf3efe8721df158a136ade73530acca4f483a797abc0ab182b324fb61d108a94bb2c8e3fbb96adab760d7f4681d4f42a3de394df4ae56ede76372bb190b07a7c8ee0a6d709e02fce1cdf7e2ecc03404cd28342f619172fe9ce98583ff8e4f1232eef28183c3fe3b1b4c6fad733bb5fcbc2ec22005c58ef1837d1683b2c6f34a26c1b2effa886b4238611fcfdcde355b3b6519035bbc34f4def99c023861b46fc9d6e6c9077ad91d2691f7f7ee598cb0fac186d91caefe130985139270b4130c93bc437944f4fd4452e2d74dd364f2e21e71f54bff5cae82ab9c9df69ee86d2bc522363a0dabc521979b0deada1dbf9a42d5c4484e0abcd06bfa53ddef3c1b20ee3fd59d7c25e41d2b66c62e37ffffffffffffffff";}
    function order() internal pure returns(bytes memory value){value=prime();value[383]=0xfe;}
    function generator() internal pure returns(bytes memory value){value=prime();value[383]=0xfd;}
    function halfOrder() internal pure returns(bytes memory value){
        value=prime();
        assembly ("memory-safe") {
            let carry:=0
            for {let i:=0} lt(i,384) {i:=add(i,32)} {
                let slot:=add(add(value,32),i)
                let word:=mload(slot)
                mstore(slot,or(shr(1,word),carry))
                carry:=shl(255,and(word,1))
            }
        }
    }
    function less(bytes memory a,bytes memory b) internal pure returns(bool){
        for(uint256 i;i<384;i+=32){uint256 x;uint256 y;
            assembly ("memory-safe") {x:=mload(add(add(a,32),i)) y:=mload(add(add(b,32),i))}
            if(x!=y)return x<y;
        }return false;
    }
    function validateElement(bytes memory x) internal pure {
        require(x.length==384,DHEncoding());bytes memory one=new bytes(384);one[383]=0x01;
        require(less(one,x) && less(x,order()),DHEncoding());
    }
    function validatePublic(bytes memory x) internal view {
        validateElement(x);
        require(keccak256(modExp(x,halfOrder()))==keccak256(order()),DHEncoding());
    }
    function modExp(bytes memory base,bytes memory exponent) internal view returns(bytes memory result){
        require(base.length==384 && exponent.length==384,DHEncoding());
        bytes memory input=abi.encodePacked(uint256(384),uint256(384),uint256(384),base,exponent,prime());
        result=new bytes(384);bool ok;
        assembly ("memory-safe") {ok:=staticcall(gas(),5,add(input,32),mload(input),add(result,32),384) ok:=and(ok,eq(returndatasize(),384))}
        require(ok,DHEncoding());
    }
}
