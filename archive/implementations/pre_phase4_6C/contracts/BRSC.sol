// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "./TaskTypes.sol";
import "./AttestationTypes.sol";

library ServicePublicKey {
    error SharedCrypto();
    function signer(bytes memory key) internal pure returns(address result) {
        require(key.length==64,SharedCrypto());
        uint256 x; uint256 y;
        assembly ("memory-safe") {x:=mload(add(key,32)) y:=mload(add(key,64))}
        uint256 p=0xfffffffffffffffffffffffffffffffffffffffffffffffffffffffefffffc2f;
        require(x<p && y<p && mulmod(y,y,p)==addmod(mulmod(mulmod(x,x,p),x,p),7,p),SharedCrypto());
        result=address(uint160(uint256(keccak256(key))));
        require(result!=address(0),SharedCrypto());
    }
}


/// Reusable participant/service registry and authenticated direct task creation.
contract BRSC {
    address public immutable owner;
    bytes32 public immutable approvedCreationHash;
    struct Participant {uint8 roles;uint16 reputation;}
    mapping(address=>Participant) private participants;
    uint256 public taskCount;
    struct Task {address task;address creator;bytes32 taskId;}
    mapping(uint256=>Task) public tasks;
    mapping(address=>uint256) public taskIndex;
    mapping(bytes32=>bool) public usedTaskId;
    bool private creatingTask;
    event Registered(address indexed participant,uint8 roles);
    event TaskCreated(uint256 indexed index,address indexed task,bytes32 taskId);
    constructor(bytes32 creationHash){require(creationHash!=0,SharedCrypto());owner=msg.sender;approvedCreationHash=creationHash;}
    function register(uint8 roleBits) external {
        require(roleBits>0 && roleBits<=3 && participants[msg.sender].roles==0 && !knownEnclaveSigner[msg.sender],SharedCrypto());
        participants[msg.sender]=Participant(roleBits,5000);emit Registered(msg.sender,roleBits);
    }
    function roles(address who) public view returns(uint8){return participants[who].roles;}
    function reputationOf(address who) external view returns(uint16){require(roles(who)!=0,SharedCrypto());return participants[who].reputation;}
    function createTask(bytes calldata creationCode,bytes calldata configBytes,address expectedTask) external returns(address task){
        require(!creatingTask && roles(msg.sender)&2!=0,SharedCrypto());creatingTask=true;
        require(creationCode.length>0 && creationCode.length<=49152 && keccak256(creationCode)==approvedCreationHash,SharedCrypto());
        require(configBytes.length>=96,SharedCrypto());bytes32 taskId;address sp;uint256 offset;uint256 spWord;
        assembly ("memory-safe") {offset:=calldataload(configBytes.offset) taskId:=calldataload(add(configBytes.offset,32)) spWord:=calldataload(add(configBytes.offset,64))}
        require(offset==32 && spWord>>160==0,SharedCrypto());sp=address(uint160(spWord));
        require(taskId!=0 && !usedTaskId[taskId] && registeredSP[sp],SharedCrypto());
        Identity memory identity=currentIdentity[sp];require(identity.signer!=address(0) && enclaveEncryptionKey[sp][identity.version]!=0,SharedCrypto());
        usedTaskId[taskId]=true;
        bytes memory code=creationCode;
        assembly ("memory-safe") {task:=create(0,add(code,32),mload(code))}
        require(task==expectedTask && task.code.length>0 && ITask(task).broker()==address(this),SharedCrypto());
        ITask(task).initialize(msg.sender,configBytes);
        (bytes memory key,address signer,uint64 version,uint8 mode)=ITask(task).enclaveIdentity();
        require(keccak256(key)==keccak256(identity.publicKey) && signer==identity.signer && version==identity.version && mode==identity.mode,SharedCrypto());
        taskCount++;tasks[taskCount]=Task(task,msg.sender,taskId);taskIndex[task]=taskCount;
        creatingTask=false;emit TaskCreated(taskCount,task,taskId);
    }

    struct Identity {bytes publicKey;address signer;uint64 version;uint8 mode;}
    mapping(address=>bool) public registeredSP;
    mapping(address=>Identity) private currentIdentity;
    mapping(address=>mapping(uint64=>Identity)) private identityHistory;
    mapping(address=>bytes32) public registrationNonce;
    mapping(address=>uint64) public registrationAttempt;
    mapping(bytes32=>bool) public consumedRegistrationNonce;
    mapping(address=>bool) public knownEnclaveSigner;
    bool public servicePolicyConfigured;
    bool public serviceSimulationOnly;
    INitroRegistrationVerifier public serviceVerifier;
    bytes32 public serviceVerifierCodeHash;
    bytes32 public serviceProgramId;
    uint64 public permittedAttestationAge;
    Pcr[] private requiredPcrs;
    bool private registering;
    event SPRegistered(address indexed sp);
    event ServicePolicyConfigured(bool simulationOnly,address verifier,bytes32 programId,uint64 permittedAge);
    event RegistrationNonceIssued(address indexed sp,uint64 attempt,bytes32 nonce);
    event ServiceIdentityRegistered(address indexed sp,address indexed signer,uint64 version,uint8 mode,bytes publicKey);




    function registerSP() external {
        require(!registeredSP[msg.sender] && !knownEnclaveSigner[msg.sender],SharedCrypto());
        registeredSP[msg.sender]=true;emit SPRegistered(msg.sender);
    }
    /// One-time deployer configuration; a simulation deployment cannot become production.
    function configureServicePolicy(address verifier,bytes32 guest,uint64 age,Pcr[] calldata policy,bool simulationOnly) external {
        require(msg.sender==owner && !servicePolicyConfigured,SharedCrypto());
        if(simulationOnly) {
            require(verifier==address(0) && guest==0 && age==0 && policy.length==0,SharedCrypto());
        } else {
            require(verifier.code.length>0 && guest!=0 && age>0 && policy.length>0,SharedCrypto());
            INitroRegistrationVerifier v=INitroRegistrationVerifier(verifier);
            require(v.rootCert()!=0 && v.maxTimeDiff()==age && v.isVerifierIdSupported(ZkCoProcessorType.Succinct,guest),SharedCrypto());
            for(uint256 i;i<policy.length;i++) {
                for(uint256 j;j<i;j++)require(policy[i].index!=policy[j].index,SharedCrypto());
                requiredPcrs.push(policy[i]);
            }
        }
        serviceVerifier=INitroRegistrationVerifier(verifier);serviceVerifierCodeHash=verifier.codehash;
        serviceProgramId=guest;permittedAttestationAge=age;serviceSimulationOnly=simulationOnly;servicePolicyConfigured=true;
        emit ServicePolicyConfigured(simulationOnly,verifier,guest,age);
    }
    function requiredPcrPolicy() external view returns(Pcr[] memory){return requiredPcrs;}
    /// Unique authorization identifier, not a secret or a proof-system nonce.
    /// Re-requesting supersedes an unconsumed attempt; only successful registration consumes it.
    function requestRegistrationNonce() external returns(bytes32 nonce) {
        require(registeredSP[msg.sender] && servicePolicyConfigured && !registering,SharedCrypto());
        uint64 attempt=++registrationAttempt[msg.sender];
        nonce=keccak256(abi.encode(block.chainid,address(this),msg.sender,attempt));
        require(nonce!=0 && !consumedRegistrationNonce[nonce],SharedCrypto());
        registrationNonce[msg.sender]=nonce;emit RegistrationNonceIssued(msg.sender,attempt,nonce);
    }
    function serviceIdentity(address sp) external view returns(bytes memory,address,uint64,uint8) {
        Identity storage i=currentIdentity[sp];return(i.publicKey,i.signer,i.version,i.mode);
    }
    function serviceIdentityAt(address sp,uint64 version) external view returns(bytes memory,address,uint64,uint8) {
        Identity storage i=identityHistory[sp][version];return(i.publicKey,i.signer,i.version,i.mode);
    }
    modifier registrationGuard(){require(!registering,SharedCrypto());registering=true;_;registering=false;}
    function _outstanding() private view returns(bytes32 nonce) {
        nonce=registrationNonce[msg.sender];
        require(registeredSP[msg.sender] && nonce!=0 && !consumedRegistrationNonce[nonce],SharedCrypto());
    }
    function _record(bytes memory key,bytes32 nonce,uint8 mode) private returns(address signer) {
        signer=ServicePublicKey.signer(key);
        require(roles(signer)==0 && !registeredSP[signer],SharedCrypto());
        uint64 version=currentIdentity[msg.sender].version+1;
        Identity memory i=Identity(key,signer,version,mode);
        currentIdentity[msg.sender]=i;identityHistory[msg.sender][version]=i;knownEnclaveSigner[signer]=true;
        consumedRegistrationNonce[nonce]=true;delete registrationNonce[msg.sender];
        emit ServiceIdentityRegistered(msg.sender,signer,version,mode,key);
    }
    function registerEnclave(bytes calldata journal,bytes calldata proof) external registrationGuard returns(address) {
        require(servicePolicyConfigured && !serviceSimulationOnly,SharedCrypto());
        bytes32 nonce=_outstanding();
        require(address(serviceVerifier).codehash==serviceVerifierCodeHash && serviceVerifier.maxTimeDiff()==permittedAttestationAge,SharedCrypto());
        // Original Nitro enforces program support, SP1 proof, certificate trust and
        // floor(timestampMs/1000) <= block.timestamp <= timestampSeconds + age.
        VerifierJournal memory j=serviceVerifier.verifyWithProgramId(journal,ZkCoProcessorType.Succinct,serviceProgramId,proof);
        require(j.result==VerificationResult.Success,SharedCrypto());
        require(keccak256(abi.encode(j))==keccak256(journal),SharedCrypto());
        require(j.nonce.length==32 && keccak256(j.nonce)==keccak256(abi.encodePacked(nonce)),SharedCrypto());
        for(uint256 i;i<requiredPcrs.length;i++) {
            bool found;
            for(uint256 k;k<j.pcrs.length;k++)if(j.pcrs[k].index==requiredPcrs[i].index) {
                require(!found && j.pcrs[k].value.first==requiredPcrs[i].value.first && j.pcrs[k].value.second==requiredPcrs[i].value.second,SharedCrypto());found=true;
            }
            require(found,SharedCrypto());
        }
        return _record(j.publicKey,nonce,1);
    }
    mapping(address=>mapping(uint64=>bytes32)) public enclaveEncryptionKey;
    function registerEnclaveEncryptionKey(bytes32 key,bytes calldata signature) external {
        Identity storage i=currentIdentity[msg.sender];
        require(registeredSP[msg.sender] && i.signer!=address(0) && key!=0 && enclaveEncryptionKey[msg.sender][i.version]==0,SharedCrypto());
        bytes32 digest=keccak256(abi.encode("ENCLAVE-ENCRYPTION-KEY",block.chainid,address(this),msg.sender,i.version,key));
        require(signatureSigner(digest,signature)==i.signer,SharedCrypto());
        enclaveEncryptionKey[msg.sender][i.version]=key;
    }
    function keyResultSigner(bytes calldata context,uint8 outcome,bytes calldata signature) external view returns(address){
        return signatureSigner(keccak256(abi.encode("KG-RESULT",block.chainid,address(this),context,outcome)),signature);
    }
    function simulatedRegistrationDigest(address sp,bytes memory key,bytes32 nonce) public view returns(bytes32) {
        bytes32 domain=keccak256(abi.encode(keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),keccak256("HDVS-BMCS-SimulatedIdentity"),keccak256("1"),block.chainid,address(this)));
        bytes32 body=keccak256(abi.encode(keccak256("SimulatedServiceIdentity(address sp,bytes32 keyHash,bytes32 nonce)"),sp,keccak256(key),nonce));
        return keccak256(abi.encodePacked(hex"1901",domain,body));
    }
    function registerSimulatedIdentity(bytes calldata key,bytes calldata possession) external registrationGuard returns(address) {
        require(servicePolicyConfigured && serviceSimulationOnly,SharedCrypto());
        bytes32 nonce=_outstanding();address signer=ServicePublicKey.signer(key);
        require(signatureSigner(simulatedRegistrationDigest(msg.sender,key,nonce),possession)==signer,SharedCrypto());
        return _record(key,nonce,2);
    }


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
    function resultData(bytes calldata context,address signer,uint256 count,uint256 m,uint64 version,bytes32 claim,bytes calldata body,bytes calldata signature) external pure returns(uint8 outcome,bytes memory encoded,uint8[] memory flags,TaskTypes.Defect[] memory defects){
        string memory label;bytes memory c;uint64 v;bytes32 digest;TaskTypes.Output memory value;
        (label,c,v,digest,outcome,value.acceptance,value.scores,value.flags,defects)=abi.decode(body,(string,bytes,uint64,bytes32,uint8,uint8[][],uint16[][],uint8[],TaskTypes.Defect[]));
        require(keccak256(bytes(label))==keccak256("RESULT") && keccak256(c)==keccak256(context) && v==version && digest==claim && outcome<=1,SharedCrypto());
        require(keccak256(body)==keccak256(abi.encode(label,c,v,digest,outcome,value.acceptance,value.scores,value.flags,defects)),SharedCrypto());
        require(signer!=address(0) && signatureSigner(keccak256(body),signature)==signer,SharedCrypto());
        bool flagged=_checkOutput(count,m,value,outcome==1);
        if(outcome==0)require(!flagged && defects.length==0,SharedCrypto());
        flags=value.flags;encoded=_pack(value);
    }
    /// Internal lossless format: uint32 count, count flag bytes, publisher-major uint16 cells.
    /// Cell bit14 is acceptance; low14 bits hold the exact U10000 score.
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
    function hasInvalidity(bytes calldata packed) external pure returns(bool){
        uint256 count=uint32(bytes4(packed[:4]));
        for(uint256 i;i<count;i++)if(packed[4+i]!=0)return true;return false;
    }
    function verifyReport(bytes calldata context,address publisher,bytes32 cid,bytes32 transformed,bytes32 ciphertext,bytes calldata signature) external pure {
        bytes32 digest=keccak256(abi.encode("REPORT",context,publisher,abi.encodePacked(bytes4(0x01551220),cid),transformed,ciphertext));
        require(publisher!=address(0) && signatureSigner(digest,signature)==publisher,SharedCrypto());
    }

    mapping(address=>mapping(address=>uint8)) public reputationApplied;
    function updateReputation(address who,uint256 penalty,uint16 increment) external {
        require(taskIndex[msg.sender]!=0 && roles(who)!=0 && reputationApplied[msg.sender][who]==0 && (penalty==0||increment==0),SharedCrypto());
        reputationApplied[msg.sender][who]=1;uint256 old=participants[who].reputation;
        participants[who].reputation=penalty!=0?uint16(penalty>=old?0:old-penalty):uint16(old+increment>10000?10000:old+increment);
    }
    function rewardAmounts(bytes calldata encoded,uint256 unit,uint256 ns,uint256 maximum,bool incorrect) external pure returns(uint256[] memory payouts,uint256 total,uint256 extra){
        uint256 count=uint32(bytes4(encoded[:4]));
        uint256 m=(encoded.length-4-count)/(2*count);uint256 k=4+count;
        payouts=new uint256[](count);
        for(uint256 i;i<count;i++)for(uint256 row;row<m;row++){
            uint16 cell=(uint16(uint8(encoded[k]))<<8)|uint16(uint8(encoded[k+1]));k+=2;
            uint256 amount=uint256(cell>>14)*(cell&16383)*unit;
            require(amount%10000==0,SharedCrypto());payouts[i]+=amount/10000;
        }
        for(uint256 i;i<payouts.length;i++){uint256 ordinary=payouts[i];total+=ordinary;uint256 added=incorrect?maximum-ordinary:0;extra+=added;payouts[i]=ns*ordinary+added;}
    }
    function validateConfiguration(bytes calldata data,address creator_) external pure returns(uint256 publisherSecurity,uint256 subscriberSecurity,uint256 sensingBudget,uint256 verificationReserve){
        TaskTypes.Config memory c=abi.decode(data,(TaskTypes.Config));
        require(keccak256(data)==keccak256(abi.encode(c)),SharedCrypto());
        require(c.taskId!=0 && c.sensingRequirements.length>0 && c.publisherCount>=2 && c.epochs.length>0 && c.minimumReputation<=10000,SharedCrypto());
        require(c.serviceProvider!=address(0) && c.membershipEnd<c.setupEnd,SharedCrypto());
        require(creator_!=c.serviceProvider,SharedCrypto());
        require(c.setupChallengeDuration>0 && c.setupChallengeDuration<c.setupEnd-c.membershipEnd,SharedCrypto());
        uint64 previous;
        for(uint256 e;e<c.epochs.length;e++){
            TaskTypes.EpochConfig memory p=c.epochs[e];
            require(p.id>0 && p.m>0 && p.n>0 && p.n<=65535 && p.scale<=9 && p.smt<=10000 && p.mtv<=10000,SharedCrypto());
            require(c.setupEnd<p.collectionStart && p.collectionStart<p.freezeTime && p.freezeTime<p.claimEnd && p.challengeDuration>0 && (e==0||previous<=p.collectionStart),SharedCrypto());
            uint64 end=p.claimEnd+p.challengeDuration;require(end>p.claimEnd,SharedCrypto());previous=p.freezeTime;
            for(uint256 j;j<e;j++)require(c.epochs[j].id!=p.id,SharedCrypto());
        }
        TaskTypes.Economics memory m=c.economics;
        require(m.cps>0 && m.verification>0 && m.regeneration>0 && m.keyVerification>0 && m.challenge>0 && m.incentive>0,SharedCrypto());
        require(c.publisherCount<=m.affectedBound,SharedCrypto());
        require(m.alphaDenominator>0 && m.alphaNumerator>m.alphaDenominator && 0<m.delta && m.delta<m.deltaV && m.deltaV<m.deltaKG && m.deltaKG<=10000,SharedCrypto());
        publisherSecurity=uint256(m.affectedBound)*m.regeneration+m.keyVerification+m.challenge+m.incentive;
        uint256 scaled=publisherSecurity*m.alphaNumerator;require(scaled%m.alphaDenominator==0,SharedCrypto());subscriberSecurity=scaled/m.alphaDenominator;
        uint256 cells;for(uint256 e;e<c.epochs.length;e++){
            require(uint256(c.epochs[e].n)*m.cps%10000==0,SharedCrypto());cells+=uint256(c.epochs[e].m)*c.epochs[e].n;
        }
        sensingBudget=c.publisherCount*m.cps*cells;verificationReserve=c.epochs.length*m.verification;
    }
    /// Mathematical ordering of a supplied pool using current registered reputations.
    /// TSSC alone supplies its admitted pool and commits the selected membership.
    function rankPublishers(address[] calldata pool,uint16 minimum) external view returns(address[] memory ranked){
        ranked=new address[](pool.length);uint256 count;
        for(uint256 i;i<pool.length;i++){
            address who=pool[i];uint16 score=participants[who].reputation;
            if(participants[who].roles&1==0 || score<minimum)continue;
            uint256 j=count;
            while(j>0 && participants[ranked[j-1]].reputation<score){ranked[j]=ranked[j-1];j--;}
            ranked[j]=who;count++;
        }
        assembly ("memory-safe") {mstore(ranked,count)}
    }
}
