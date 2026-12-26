// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// Comparison-only single-cohort evidence/key publication. No rewards or result recording.
/// Key possession/program assertion is SIMULATION ONLY, never hardware attestation.
contract QuaEvaEvidence {
    bytes32 public constant SETUP=keccak256("QUAEVA-A1-SIMULATED-SETUP-V1");
    bytes32 public immutable program;
    bytes32 public immutable configuration;
    bytes32 public immutable setupNonce;
    uint64 public immutable epoch;
    address public immutable requester;
    address public immutable enclaveSigner;
    bytes32 public immutable requesterEncryptionKey;
    bytes32 public immutable enclaveEncryptionKey;
    bytes public requesterSigningKey;
    bytes public enclaveSigningKey;
    address[] public workers;
    mapping(uint32=>bytes) public workerSigningKey;
    struct Evidence {bytes cid;bytes32 commitment;bytes signature;}
    mapping(uint32=>Evidence) private reports;
    uint256 public submissions;
    event WorkerSubmitted(uint64 indexed epoch,uint32 indexed worker,address indexed signer,bytes cid,bytes32 commitment);

    constructor(bytes32 prog,bytes32 config,bytes32 nonce,uint64 ep,bytes memory rsign,bytes32 renc,bytes memory esign,bytes32 eenc,bytes[] memory wsign,bytes memory rproof,bytes memory eproof) {
        require(prog!=0 && config!=0 && nonce!=0 && ep>0 && renc!=0 && eenc!=0 && renc!=eenc && wsign.length>=2,"setup");
        address rr=identity(rsign);address ee=identity(esign);require(rr!=ee,"role keys");
        bytes32 roster=keccak256(abi.encode(wsign));
        bytes32 digest=keccak256(abi.encode(SETUP,block.chainid,prog,config,nonce,ep,rr,renc,ee,eenc,roster));
        require(recover(digest,rproof)==rr && recover(digest,eproof)==ee,"key possession");
        program=prog;configuration=config;setupNonce=nonce;epoch=ep;requester=rr;enclaveSigner=ee;requesterEncryptionKey=renc;enclaveEncryptionKey=eenc;requesterSigningKey=rsign;enclaveSigningKey=esign;
        for(uint32 i;i<wsign.length;i++) {
            address who=identity(wsign[i]);require(who!=rr && who!=ee,"worker role");
            for(uint256 j;j<i;j++) require(workers[j]!=who,"duplicate worker");
            workers.push(who);workerSigningKey[i]=wsign[i];
        }
    }
    function identity(bytes memory key) private pure returns(address) {require(key.length==64,"public signing key");address who=address(uint160(uint256(keccak256(key))));require(who!=address(0),"identity");return who;}
    function recover(bytes32 digest,bytes memory sig) private pure returns(address who) {
        require(sig.length==65,"signature");bytes32 r;bytes32 s;uint8 v;
        assembly ("memory-safe") {r:=mload(add(sig,32)) s:=mload(add(sig,64)) v:=byte(0,mload(add(sig,96)))}
        require(uint256(s)>0 && uint256(s)<=0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0 && (v==27 || v==28),"canonical signature");who=ecrecover(digest,v,r,s);
    }
    function submit(uint64 ep,uint32 index,bytes calldata ref,bytes32 commitment,bytes calldata signature) external {
        require(ep==epoch && index<workers.length && msg.sender==workers[index],"worker context");
        require(reports[index].cid.length==0 && ref.length==36 && bytes4(ref[:4])==0x01551220 && commitment!=0 && signature.length==65,"individual evidence");
        reports[index]=Evidence(ref,commitment,signature);submissions++;
        emit WorkerSubmitted(ep,index,msg.sender,ref,commitment);
    }
    function evidence(uint32 index) external view returns(Evidence memory){return reports[index];}
}
