// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "contracts/TaskTypes.sol";
/// Isolated ready-state gas fixture; not a production protocol contract.
contract MatchedProvisional {
 error SetupContext();
 address public immutable broker;
 bool private initialized;
 TaskTypes.Config private configuration;
 address private creator;
 address[] private subscribers;
 address private _enclaveSigner;
 uint64 private _enclaveVersion;
 bool public selected;
 bool public keyActive;
 uint64 public setupAttempt;
 mapping(uint256=>uint32) public submissionCount;
 uint8 public terminationReason;
 struct EpochClaim {bytes encoded;bytes32 digest;uint64 challengeEnd;uint8 state;bool incorrect;bytes authoritative;}
 mapping(uint256=>EpochClaim) private claims;
 constructor(address shared,address signer,uint32 count,uint32 columns) {
  broker=shared;creator=msg.sender;subscribers.push(msg.sender);
  _enclaveSigner=signer;_enclaveVersion=1;selected=true;keyActive=true;setupAttempt=1;
  configuration.epochs.push();_configure(count,columns);
 }
 function configure(uint32 count,uint32 columns) external {
  require(msg.sender==creator && claims[0].state==0,SetupContext());_configure(count,columns);
 }
 function _configure(uint32 count,uint32 columns) private {
  configuration.publisherCount=count;
  TaskTypes.EpochConfig storage p=configuration.epochs[0];
  p.id=1;p.freezeTime=1;p.claimEnd=type(uint64).max-10000;p.challengeDuration=1000;p.m=5;p.n=columns;
  submissionCount[0]=count;
 }
 function signingContext() external view returns(address,uint64,uint64,bytes memory) {
  return (_enclaveSigner,_enclaveVersion,setupAttempt,_epochContext(0));
 }
 function uploadResult(uint64 attempt,uint256 e,bytes calldata value) external {_record(attempt,e,value);}
 function uploadResultAuthenticated(uint64 attempt,uint256 e,bytes calldata value,bytes calldata signature) external {
  _record(attempt,e,value);
  bytes32 digest=keccak256(abi.encode("MATCHED-TPV-CLAIM",block.chainid,address(this),_enclaveVersion,e,claims[e].digest));
  require(_enclaveSigner!=address(0) && IBroker(broker).signatureSigner(digest,signature)==_enclaveSigner,SetupContext());
 }
    function _config() private view returns(TaskTypes.Config storage){return configuration;}
    function evidenceState(uint256 e) public view returns(uint8){
        TaskTypes.Config storage cfg=_config();require(e<cfg.epochs.length,SetupContext());
        return !keyActive || block.timestamp<cfg.epochs[e].freezeTime?0:(submissionCount[e]==cfg.publisherCount?1:2);
    }
    function _epochContext(uint256 e) private view returns(bytes memory){
        TaskTypes.Config storage cfg=_config();
        TaskTypes.EpochConfig memory p=cfg.epochs[e];
        return abi.encode(address(this),setupAttempt,p.id,p.m,p.n,keccak256("HDVS-BMCS-V4E-ALGORITHM1-U10000-HALFUP-V1"));
    }
    function epochClaim(uint256 e) external view returns(EpochClaim memory){return claims[e];}
    function _record(uint64 attempt,uint256 e,bytes calldata value) private {
        TaskTypes.Config storage cfg=_config();
        require(keyActive && terminationReason==0 && attempt==setupAttempt && e<cfg.epochs.length && evidenceState(e)==1 && claims[e].state==0,SetupContext());
        require(msg.sender==subscribers[e%subscribers.length] && block.timestamp<cfg.epochs[e].claimEnd,SetupContext());
        EpochClaim storage q=claims[e];
        (q.encoded,q.digest)=IBroker(broker).claimData(_epochContext(e),msg.sender,cfg.publisherCount,cfg.epochs[e].m,value);
        q.challengeEnd=uint64(block.timestamp)+cfg.epochs[e].challengeDuration;q.state=1;
    }
}
