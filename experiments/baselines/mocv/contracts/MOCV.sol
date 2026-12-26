// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "../../shared/Algorithm1.sol";

/// Full comparison task, not a component of HDVS-BMCS. Public transformed inputs.
contract MOCV {
    address public immutable creator;
    uint32 public immutable epochs;
    uint32 public immutable rows;
    uint32 public immutable columns;
    uint32 public immutable sigma;
    uint16 public immutable smt;
    uint16 public immutable mtv;
    uint256 public immutable costPerValue;
    uint256 public immutable publisherCount;
    address[] public candidates;
    mapping(address=>bool) public candidate;
    address[] public publishers;
    address[] public subscribers;
    mapping(address=>bool) public registered;
    mapping(address=>bool) public subscriber;
    mapping(address=>uint256) public publisherIndex;
    mapping(address=>uint256) public deposit;
    mapping(uint256=>mapping(address=>bytes32)) public dataHash;
    mapping(uint256=>mapping(address=>bytes32)) public recoveryHash;
    mapping(uint256=>mapping(address=>bytes)) public reportReference;
    mapping(uint256=>mapping(address=>bytes[])) private releaseReferences;
    mapping(uint256=>uint256) public submitted;
    mapping(uint256=>bytes) public results;
    uint256 public nextEpoch;
    bool public active;
    bool public settled;
    mapping(address=>uint256) public credit;

    constructor(address[] memory roster,uint32 ne,uint32 m,uint32 n,uint32 sig,uint16 st,uint16 vt,uint256 price,uint32 needed) {
        require(needed>0 && roster.length>=needed && roster.length<=65535 && ne>0 && m>0 && n>0 && st<=10000 && vt<=10000 && price>0,"configuration");
        creator=msg.sender;epochs=ne;rows=m;columns=n;sigma=sig;smt=st;mtv=vt;costPerValue=price;publisherCount=needed;
        for(uint256 i;i<roster.length;i++) {require(roster[i]!=address(0) && !candidate[roster[i]],"roster");candidate[roster[i]]=true;candidates.push(roster[i]);}
    }
    function registerPublisher() external {require(!active && candidate[msg.sender] && !registered[msg.sender],"publisher");registered[msg.sender]=true;}
    function subscribe() external payable {
        require(!active && !subscriber[msg.sender] && !candidate[msg.sender],"subscriber");
        require(msg.value==uint256(epochs)*rows*columns*publisherCount*costPerValue,"budget");
        subscriber[msg.sender]=true;subscribers.push(msg.sender);deposit[msg.sender]=msg.value;
    }
    function activate() external {
        require(msg.sender==creator && !active && subscribers.length>0,"formation");
        for(uint256 i;i<candidates.length;i++) require(registered[candidates[i]],"registration");
        // Fixed precommitted priority order, not a new reputation framework.
        for(uint256 i;i<publisherCount;i++) {publishers.push(candidates[i]);publisherIndex[candidates[i]]=i+1;}active=true;
    }
    function submitEvidence(uint256 e,bytes calldata ref,bytes32 numericHash,bytes32 reconstructionHash) external {
        require(active && !settled && e==nextEpoch && e<epochs && publisherIndex[msg.sender]>0,"submission");
        require(ref.length==36 && numericHash!=bytes32(0) && reconstructionHash!=bytes32(0) && dataHash[e][msg.sender]==bytes32(0),"evidence");
        reportReference[e][msg.sender]=ref;dataHash[e][msg.sender]=numericHash;recoveryHash[e][msg.sender]=reconstructionHash;submitted[e]++;
    }
    function validateEpoch(uint256 e,int256[][] calldata matrices) external {
        require(active && !settled && e==nextEpoch && submitted[e]==publishers.length && matrices.length==publishers.length,"frozen cohort");
        for(uint256 i;i<publishers.length;i++) require(keccak256(abi.encode(matrices[i]))==dataHash[e][publishers[i]],"committed input");
        results[e]=Algorithm1.evaluate(matrices,rows,columns,sigma,smt,mtv);nextEpoch++;
    }
    function releaseReconstruction(uint256 e,bytes[] calldata refs) external {
        require(publisherIndex[msg.sender]>0 && results[e].length>0 && releaseReferences[e][msg.sender].length==0 && refs.length==subscribers.length,"validated release");
        for(uint256 i;i<refs.length;i++) {require(refs[i].length==36,"CID");releaseReferences[e][msg.sender].push(refs[i]);}
    }
    function reconstruction(uint256 e,address publisher,uint256 recipient) external view returns(bytes memory) {
        require(recipient<subscribers.length && msg.sender==subscribers[recipient] && results[e].length>0,"authorized validated access");
        return releaseReferences[e][publisher][recipient];
    }
    function settle() external {
        require(active && nextEpoch==epochs && !settled,"terminal once");
        for(uint256 e;e<epochs;e++) for(uint256 i;i<publishers.length;i++)
            require(releaseReferences[e][publishers[i]].length==subscribers.length,"delivery obligation");
        settled=true;uint256 total;
        for(uint256 i;i<publishers.length;i++) {
            uint256 reward;
            for(uint256 e;e<epochs;e++) {
                bytes memory out=results[e];
                for(uint256 x;x<rows;x++) {uint256 pos=2*(i*rows+x);uint256 s=(uint256(uint8(out[pos]))*256+uint8(out[pos+1]))&16383;reward+=uint256(columns)*costPerValue*s/10000;}
            }
            total+=reward;credit[publishers[i]]+=reward*subscribers.length;
        }
        for(uint256 j;j<subscribers.length;j++) {credit[subscribers[j]]+=deposit[subscribers[j]]-total;deposit[subscribers[j]]=0;}
    }
    function withdraw() external {uint256 amount=credit[msg.sender];require(amount>0,"credit");credit[msg.sender]=0;(bool ok,)=msg.sender.call{value:amount}("");require(ok,"transfer");}
}
