// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "../tpv/contracts/QuaEvaEvidence.sol";

/// Controlled transport variant; delivery references are not payment/result gates.
contract QuaEvaIPFSEvidence is QuaEvaEvidence {
    bytes public deliveryCID;
    constructor(bytes32 p,bytes32 c,bytes32 n,uint64 e,bytes memory rs,bytes32 re,bytes memory es,bytes32 ee,bytes[] memory ws,bytes memory rp,bytes memory ep)
        QuaEvaEvidence(p,c,n,e,rs,re,es,ee,ws,rp,ep) {}
    function publishDelivery(bytes calldata ref,bytes calldata sig) external {
        require(deliveryCID.length==0 && submissions==workers.length && ref.length==36 && bytes4(ref[:4])==0x01551220,"delivery context");
        bytes32 digest=keccak256(abi.encode("QUAEVA-CONTROLLED-IPFS-DELIVERY-V1",block.chainid,address(this),epoch,requester,ref));
        require(sig.length==65,"signature");bytes32 r;bytes32 s;uint8 v;
        assembly ("memory-safe") {r:=calldataload(sig.offset) s:=calldataload(add(sig.offset,32)) v:=byte(0,calldataload(add(sig.offset,64)))}
        require(uint256(s)>0 && uint256(s)<=0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0 && (v==27 || v==28) && ecrecover(digest,v,r,s)==enclaveSigner,"enclave delivery signature");
        deliveryCID=ref;
    }
}
