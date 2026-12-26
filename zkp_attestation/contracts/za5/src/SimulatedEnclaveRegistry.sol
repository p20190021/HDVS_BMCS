// SPDX-License-Identifier: MIT
pragma solidity 0.8.27;

/// Separate test-authority service registry. Never hardware-attested.
/// ZA5 uses standalone fixture keys; existing adjudicator integration is ZA6.
contract SimulatedEnclaveRegistry {
    error InvalidEnrollment();
    error InvalidSignature();
    uint8 public constant MODE=2; // SIMULATED_SERVICE
    bytes32 public constant SERVICE_ID=keccak256("HDVS-BMCS-V4E:ZA5:SIMULATED");
    bytes32 public constant TYPE_HASH=keccak256("SimulatedServiceEnrollment(bytes32 serviceId,address signer,bytes32 nonce,uint64 expiry)");
    address public immutable authority;
    bytes32 public immutable DOMAIN_SEPARATOR;
    mapping(bytes32=>bool) public usedNonce;
    mapping(address=>uint64) public expiresAt;
    event SimulatedIdentityRegistered(address indexed signer,bytes32 indexed nonce,uint64 expiry);
    constructor(address testAuthority) {
        if (testAuthority == address(0)) revert InvalidEnrollment();
        authority=testAuthority;
        DOMAIN_SEPARATOR=keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256("HDVS-BMCS-SimulatedService"),keccak256("1"),block.chainid,address(this)
        ));
    }
    function enrollmentDigest(address signer,bytes32 nonce,uint64 expiry) public view returns (bytes32) {
        return keccak256(abi.encodePacked(hex"1901",DOMAIN_SEPARATOR,keccak256(abi.encode(TYPE_HASH,SERVICE_ID,signer,nonce,expiry))));
    }
    function recover(bytes32 digest,bytes calldata sig) private pure returns (address who) {
        if (sig.length != 65) revert InvalidSignature();
        bytes32 r;bytes32 s;uint8 v;
        assembly {r:=calldataload(sig.offset) s:=calldataload(add(sig.offset,32)) v:=byte(0,calldataload(add(sig.offset,64)))}
        uint256 n=0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141;
        if (uint256(r)==0 || uint256(r)>=n || uint256(s)==0 || uint256(s)>n/2 || (v!=27 && v!=28)) revert InvalidSignature();
        who=ecrecover(digest,v,r,s);
        if (who==address(0)) revert InvalidSignature();
    }
    function registerSimulated(address signer,bytes32 nonce,uint64 expiry,bytes calldata possession,bytes calldata authorization) external {
        if (signer==address(0) || signer==authority || nonce==0 || usedNonce[nonce] || expiresAt[signer]!=0 || expiry<=block.timestamp) revert InvalidEnrollment();
        bytes32 digest=enrollmentDigest(signer,nonce,expiry);
        if (recover(digest,possession)!=signer || recover(digest,authorization)!=authority) revert InvalidSignature();
        usedNonce[nonce]=true;expiresAt[signer]=expiry;
        emit SimulatedIdentityRegistered(signer,nonce,expiry);
    }
    function isAuthorizedSigner(address signer) external view returns (bool) {return block.timestamp<expiresAt[signer];}
    function isHardwareAuthorizedSigner(address) external pure returns (bool) {return false;}
}
