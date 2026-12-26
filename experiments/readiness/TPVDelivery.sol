// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "../baselines/tpv/contracts/QuaEvaEvidence.sol";
/// Comparison parameterization only: one ingress/evaluation, immutable recipient-specific delivery.
contract TPVDelivery is QuaEvaEvidence {
    address[] public recipients;
    bytes32[] public recipientKeys;
    mapping(uint32=>bytes) public delivery;
    constructor(bytes32 p,bytes32 c,bytes32 n,uint64 e,bytes[] memory rs,bytes32[] memory re,bytes memory es,bytes32 ee,bytes[] memory ws,bytes[] memory rp,bytes[] memory ep)
      QuaEvaEvidence(p,c,n,e,rs[0],re[0],es,ee,ws,rp[0],ep[0]) {
        require(rs.length>0 && rs.length<=5 && re.length==rs.length && rp.length==rs.length && ep.length==rs.length,"recipients");
        bytes32 roster=keccak256(abi.encode(ws));
        for(uint32 i;i<rs.length;i++) {
            require(rs[i].length==64 && re[i]!=0,"recipient key");address who=address(uint160(uint256(keccak256(rs[i]))));
            require(who!=address(0) && who!=enclaveSigner,"recipient identity");
            for(uint256 j;j<i;j++)require(recipients[j]!=who && recipientKeys[j]!=re[i],"duplicate recipient");
            bytes32 digest=keccak256(abi.encode(SETUP,block.chainid,p,c,n,e,who,re[i],enclaveSigner,ee,roster));
            require(recoverCanonical(digest,rp[i])==who && recoverCanonical(digest,ep[i])==enclaveSigner,"possession");
            recipients.push(who);recipientKeys.push(re[i]);
        }
    }
    function recoverCanonical(bytes32 digest,bytes memory sig) private pure returns(address who) {
        require(sig.length==65,"signature");bytes32 r;bytes32 s;uint8 v;
        assembly ("memory-safe") {r:=mload(add(sig,32)) s:=mload(add(sig,64)) v:=byte(0,mload(add(sig,96)))}
        require(uint256(s)>0 && uint256(s)<=0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0 && (v==27||v==28),"canonical");return ecrecover(digest,v,r,s);
    }
    function publishDelivery(uint32 index,bytes calldata ref,bytes calldata sig) external {
        require(index<recipients.length && submissions==workers.length && delivery[index].length==0,"delivery context");
        require(ref.length==36 && bytes4(ref[:4])==0x01551220,"CID");
        bytes32 digest=keccak256(abi.encode("QUAEVA-CONTROLLED-IPFS-DELIVERY-V1",block.chainid,address(this),epoch,recipients[index],ref));
        require(recoverCanonical(digest,sig)==enclaveSigner,"enclave delivery");delivery[index]=ref;
    }
}
