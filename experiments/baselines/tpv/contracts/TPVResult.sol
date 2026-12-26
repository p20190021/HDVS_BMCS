// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
interface IEnclaveIdentity {function serviceIdentity(address) external view returns(bytes memory,address,uint64,uint8);}

/// Primary-result authentication only: no claims, independent re-evaluation or settlement.
contract TPVResult {
    bytes32 public constant DOMAIN=keccak256("HDVS-COMPARISON-TPV-PRIMARY-V1");
    address public immutable relay;
    address public immutable signer;
    uint64 public immutable version;
    bytes32 public immutable configuration;
    uint256 public immutable publishers;
    uint256 public immutable rows;
    uint256 public nextEpoch;
    mapping(uint256=>bytes32) public frozen;
    mapping(uint256=>bytes) public results;
    mapping(uint256=>bytes) public invalidity;
    constructor(address registry,address sp,bytes32 config,uint256 np,uint256 m) {
        (,address who,uint64 v,uint8 mode)=IEnclaveIdentity(registry).serviceIdentity(sp);
        require(who!=address(0) && v>0 && mode>0 && np>0 && m>0,"authorized identity");
        relay=sp;signer=who;version=v;configuration=config;publishers=np;rows=m;
    }
    function freezeEpoch(uint256 e,bytes32 cohort) external {
        require(msg.sender==relay && e==nextEpoch && frozen[e]==bytes32(0) && cohort!=bytes32(0),"freeze once");
        frozen[e]=keccak256(abi.encode(configuration,e,cohort));
    }
    function recordResult(uint256 e,bytes calldata output,bytes calldata flags,bytes calldata signature) external {
        require(msg.sender==relay && e==nextEpoch && frozen[e]!=bytes32(0),"frozen next epoch");
        require(output.length==2*publishers*rows && flags.length==publishers && signature.length==65,"complete output");
        bool defect;
        for(uint256 i;i<flags.length;i++) {require(uint8(flags[i])<=1,"flag");if(flags[i]!=0x00)defect=true;}
        for(uint256 i;i<output.length;i+=2) {
            uint256 cell=uint256(uint8(output[i]))*256+uint8(output[i+1]);uint256 accepted=cell>>14;uint256 score=cell&16383;
            require(accepted<=1 && score<=10000 && (accepted!=0 || score==0) && (!defect || cell==0),"output representation");
        }
        bytes32 digest=keccak256(abi.encode(DOMAIN,block.chainid,address(this),version,e,frozen[e],keccak256(output),keccak256(flags)));
        bytes32 rr;bytes32 ss;uint8 vv;
        assembly {rr:=calldataload(signature.offset) ss:=calldataload(add(signature.offset,32)) vv:=byte(0,calldataload(add(signature.offset,64)))}
        require(uint256(ss)>0 && uint256(ss)<=0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0 && (vv==27 || vv==28),"signature encoding");
        require(ecrecover(digest,vv,rr,ss)==signer,"authorized signature");
        results[e]=output;invalidity[e]=flags;nextEpoch++;
    }
}
