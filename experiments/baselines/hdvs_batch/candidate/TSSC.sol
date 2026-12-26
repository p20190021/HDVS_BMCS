// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "./TaskTypes.sol";


/// Direct task: prefunded membership, accountable setup, evidence, validation and settlement.
contract TSSC {
    error SetupContext();

    struct Funds {uint256 sensing;uint256 security;uint256 reserve;uint256 service;uint256 credit;uint32 wrong;uint8 role;bool unfulfilled;}
    mapping(address=>Funds) public funds;
    address[] private funded;
    uint256 private publisherSecurity;uint256 private subscriberSecurity;uint256 private sensingBudget;uint256 private verificationReserve;
    uint256 public terminalEpochs;
    uint8 public settlementState; // 0 pending, 1 successful completion, 2 prescribed premature termination.
    event MoneyRecorded(uint8 kind,address indexed who,uint256 amount);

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
    address[] private _publishers;
    mapping(address=>uint256) private _subscriberIndex;
    mapping(address=>mapping(bytes32=>bool)) private usedDHPublic;
    mapping(uint64=>mapping(address=>bytes)) public attemptDHPublic;
    bool public gdhGroupsRecorded;
    bytes private _groupInformationReference;
    bytes32[] private _masterKeyCommitments;
    uint64 public setupChallengeEnd;
    bool public setupRejected;
    bool public setupDisputePending;
    // A nonzero caller permanently records an invalidated attempt; outcome 0 is unresolved.
    struct KeyChallenge {
        address caller;address challenger;address gc;uint32 group;
        bytes32 masterHash;bytes informationReference;bytes encryptedExponent;uint8 outcome;address guilty;
    }
    mapping(uint64=>KeyChallenge) private challenges;
    mapping(address=>bool) public excluded;
    uint8 public terminationReason; // 1 insufficient publishers, 2 no subscriber, 3 deadline.
    event SetupChallenged(uint64 indexed attempt,uint32 group,address caller,address challenger);
    event SetupResolved(uint64 indexed attempt,uint8 outcome,address guilty);
    event SetupRestarted(uint64 indexed attempt,address gc);
    event SetupTerminated(uint64 indexed attempt,uint8 reason);
    constructor(){broker=msg.sender;}
    modifier setupOpen(){require(!keyActive && !setupRejected && terminationReason==0,SetupContext());_;}
    function initialize(address creator_,bytes calldata data) external {
        require(msg.sender==broker && !initialized,SetupContext());initialized=true;
        (publisherSecurity,subscriberSecurity,sensingBudget,verificationReserve)=IBroker(broker).validateConfiguration(data,creator_);
        configuration=abi.decode(data,(TaskTypes.Config));creator=creator_;TaskTypes.Config storage c=_config();
        bytes memory publicKey;uint8 mode;
        (publicKey,_enclaveSigner,_enclaveVersion,mode)=IBroker(broker).serviceIdentity(c.serviceProvider);
        require(block.timestamp<c.membershipEnd,SetupContext());setupAttempt=1;

    }
    function enclaveIdentity() external view returns(bytes memory,address,uint64,uint8){
        TaskTypes.Config storage cfg=_config();return IBroker(broker).serviceIdentityAt(cfg.serviceProvider,_enclaveVersion);}
    function assignedValidator(uint256 e) external view returns(address){
        TaskTypes.Config storage cfg=_config();require(e<cfg.epochs.length,SetupContext());require(subscribers.length>0,SetupContext());return subscribers[e%subscribers.length];}
    function _registerDHPublic(address who,bytes calldata value) internal {
        TaskTypes.Config storage cfg=_config();
        require(!gdhGroupsRecorded && block.timestamp<cfg.setupEnd && attemptDHPublic[setupAttempt][who].length==0,SetupContext());
        bytes32 digest=keccak256(value);require(!usedDHPublic[who][digest],SetupContext());
        require(value.length==384,SetupContext());usedDHPublic[who][digest]=true;attemptDHPublic[setupAttempt][who]=value;
    }

    function _config() private view returns(TaskTypes.Config storage){return configuration;}
    function config() external view returns(bytes memory){return abi.encode(configuration);}
    function subscriberRoster() external view returns(address[] memory){return subscribers;}
    
    
    
    function _admitSubscriber(address who) private {
        TaskTypes.Config storage cfg=_config();Funds storage f=funds[who];
        require(f.role==0 && !excluded[who] && who!=cfg.serviceProvider && who!=_enclaveSigner && IBroker(broker).roles(who)&2!=0 && subscribers.length+cfg.publisherCount<=uint256(cfg.economics.affectedBound)+1,SetupContext());
        uint256 fee=cfg.economics.serviceFee;
        require(msg.value==sensingBudget+subscriberSecurity+verificationReserve+fee,SetupContext());
        f.sensing=sensingBudget;f.security=subscriberSecurity;f.reserve=verificationReserve;f.service=fee;f.role=2;funded.push(who);
        subscribers.push(who);_subscriberIndex[who]=subscribers.length;
    }
    function _admitPublisher() private {
        require(msg.value==publisherSecurity && funds[msg.sender].role==0,SetupContext());
        funds[msg.sender].security=publisherSecurity;funds[msg.sender].role=1;funded.push(msg.sender);
    }
    function subscribeWithDH(uint64 attempt,bytes calldata value) external payable setupOpen {
        TaskTypes.Config storage cfg=_config();
        require(attempt==setupAttempt && block.timestamp<cfg.setupEnd && !excluded[msg.sender],SetupContext());
        if(setupAttempt==1){require(block.timestamp<cfg.membershipEnd && !selected && (subscribers.length!=0 || msg.sender==creator),SetupContext());_admitSubscriber(msg.sender);}
        else require(_subscriberIndex[msg.sender]!=0 && msg.value==0,SetupContext());
        _registerDHPublic(msg.sender,value);
    }
    function reservePublisherWithDH(uint64 attempt,bytes calldata value) external payable setupOpen {
        TaskTypes.Config storage cfg=_config();
        require(attempt==setupAttempt && !excluded[msg.sender],SetupContext());
        if(setupAttempt>1){
            require(_isSelected(msg.sender) && msg.value==0,SetupContext());
            _registerDHPublic(msg.sender,value);return;
        }
        require(block.timestamp<cfg.membershipEnd && _subscriberIndex[msg.sender]==0 && msg.sender!=cfg.serviceProvider && msg.sender!=_enclaveSigner && IBroker(broker).roles(msg.sender)&1!=0,SetupContext());
        uint16 score=IBroker(broker).reputationOf(msg.sender);
        require(score>=cfg.minimumReputation,SetupContext());
        _admitPublisher();_registerDHPublic(msg.sender,value);
        _publishers.push(msg.sender);
    }
    function _isSelected(address who) private view returns(bool){
        if(!selected)return false;uint256 n=_config().publisherCount;
        for(uint256 j;j<n && j<_publishers.length;j++)if(_publishers[j]==who)return true;return false;
    }
    function _rankPublishers() private {
        TaskTypes.Config storage cfg=_config();
        _publishers=IBroker(broker).rankPublishers(_publishers,cfg.minimumReputation);
        if(_publishers.length<cfg.publisherCount){_terminate(1);return;}
        selected=true;
    }
    function selectPublishers() external setupOpen {
        TaskTypes.Config storage cfg=_config();
        require(!selected && subscribers.length>0 && block.timestamp>=cfg.membershipEnd && block.timestamp<cfg.setupEnd,SetupContext());
        _rankPublishers();
    }

    function registerEnclaveDH(bytes calldata value,bytes calldata signature) external setupOpen {
        TaskTypes.Config storage cfg=_config();
        require(msg.sender==cfg.serviceProvider && !gdhGroupsRecorded,SetupContext());
        require(IBroker(broker).signatureSigner(keccak256(abi.encode(address(this),setupAttempt,value)),signature)==_enclaveSigner,SetupContext());
        _registerDHPublic(_enclaveSigner,value);
    }
    function publisherRoster() external view returns(address[] memory result){uint256 n=_config().publisherCount;if(n>_publishers.length)n=_publishers.length;result=new address[](n);for(uint256 j;j<n;j++)result[j]=_publishers[j];}
    function commitGroupInformation(bytes calldata reference_,bytes32[] calldata hashes) external setupOpen {
        TaskTypes.Config storage cfg=_config();
        require(msg.sender==currentGC() && selected && !gdhGroupsRecorded && _groupInformationReference.length==0 ,SetupContext());
        for(uint256 j;j<subscribers.length;j++)require(attemptDHPublic[setupAttempt][subscribers[j]].length==384,SetupContext());
        for(uint256 j;j<cfg.publisherCount;j++)require(attemptDHPublic[setupAttempt][_publishers[j]].length==384,SetupContext());
        require(attemptDHPublic[setupAttempt][_enclaveSigner].length==384,SetupContext());gdhGroupsRecorded=true;
        require(reference_.length==36 && bytes4(reference_[:4])==0x01551220,SetupContext());
        require(hashes.length==cfg.publisherCount+1,SetupContext());
        uint64 end=uint64(block.timestamp)+cfg.setupChallengeDuration;require(end<cfg.setupEnd,SetupContext());
        for(uint256 i;i<hashes.length;i++){require(hashes[i]!=0,SetupContext());_masterKeyCommitments.push(hashes[i]);}
        _groupInformationReference=reference_;setupChallengeEnd=end;
    }
    function setupCommitment() external view returns(bytes memory,bytes32[] memory){return(_groupInformationReference,_masterKeyCommitments);}
    function activateSetup() external {
        TaskTypes.Config storage cfg=_config();
        require(msg.sender==cfg.serviceProvider && !keyActive && terminationReason==0 && gdhGroupsRecorded && block.timestamp>=setupChallengeEnd && block.timestamp<cfg.setupEnd && !setupRejected && !setupDisputePending && _publishers.length>=cfg.publisherCount,SetupContext());
        keyActive=true;
    }
    
    
    
    
    


    function currentGC() public view returns(address){return subscribers.length==0?address(0):subscribers[0];}
    function keyChallenge(uint64 attempt) external view returns(KeyChallenge memory){return challenges[attempt];}
    /// Ciphertext and complete setup invalidation are recorded atomically.
    function keyGenerationChallenge(uint64 attempt,uint32 group,bytes calldata encryptedExponent) external {
        require(!keyActive && !setupRejected && terminationReason==0,SetupContext());
        TaskTypes.Config storage cfg=_config();
        require(attempt==setupAttempt && gdhGroupsRecorded && block.timestamp<setupChallengeEnd,SetupContext());
        address who=msg.sender;
        if(who==cfg.serviceProvider){require(encryptedExponent.length==0,SetupContext());who=_enclaveSigner;}
        else require(encryptedExponent.length==432,SetupContext());
        address gc=currentGC();
        require(who!=gc,SetupContext());
        require(_subscriberIndex[who]!=0 || (group==0?_isSelected(who):(who==_publishers[group-1]||who==_enclaveSigner)),SetupContext());
        KeyChallenge storage d=challenges[attempt];
        d.caller=msg.sender;d.challenger=who;d.gc=gc;d.group=group;
        d.masterHash=_masterKeyCommitments[group];d.informationReference=_groupInformationReference;
        d.encryptedExponent=encryptedExponent;setupRejected=true;setupDisputePending=true;
        emit SetupChallenged(attempt,group,msg.sender,who);
    }
    /// Record the rejected cohort obligations before exclusion or replacement.
    function _recordGDHAccountability(uint64 attempt,address guilty,uint8 outcome) internal {
        TaskTypes.Config storage cfg=_config();
        Funds storage source=funds[guilty];uint256 slashed=source.security;
        require(slashed>0 && source.role!=0 && !excluded[guilty] && settlementState==0,SetupContext());
        TaskTypes.Economics storage money=cfg.economics;KeyChallenge storage d=challenges[attempt];
        uint256 challenge=outcome==2?money.challenge+(d.caller==cfg.serviceProvider?0:money.incentive):0;
        uint256 count=subscribers.length+cfg.publisherCount-1;
        require(count>0 && count<=money.affectedBound,SetupContext());
        uint256 rest=slashed-money.keyVerification-challenge;require(rest%count==0,SetupContext());
        source.security=0;funds[cfg.serviceProvider].credit+=money.keyVerification;
        funds[d.caller].credit+=challenge;
        uint256 share=rest/count;
        // Researcher decision: prior selected/admitted cohort only; no replacement, SP or enclave.
        for(uint256 i;i<subscribers.length;i++)if(subscribers[i]!=guilty)funds[subscribers[i]].credit+=share;
        for(uint256 i;i<cfg.publisherCount;i++)if(_publishers[i]!=guilty)funds[_publishers[i]].credit+=share;
        IBroker(broker).updateReputation(guilty,money.deltaKG,0);
        emit MoneyRecorded(1,guilty,slashed);
    }
    function keyResolver(uint8 outcome,bytes calldata signature) external {
        TaskTypes.Config storage cfg=_config();uint64 attempt=setupAttempt;KeyChallenge storage d=challenges[attempt];uint32 group=d.group;
        require(msg.sender==cfg.serviceProvider && setupDisputePending,SetupContext());
        require(block.timestamp<cfg.setupEnd,SetupContext());
        require(outcome==2 || (outcome==1 && d.caller!=msg.sender),SetupContext());
        bytes memory context=abi.encode(address(this),attempt,group,_enclaveVersion,d.challenger,d.gc,keccak256(attemptDHPublic[attempt][d.challenger]),keccak256(attemptDHPublic[attempt][d.gc]),keccak256(d.informationReference),d.masterHash,keccak256(d.encryptedExponent));
        require(IBroker(broker).keyResultSigner(context,outcome,signature)==_enclaveSigner,SetupContext());
        d.outcome=outcome;d.guilty=outcome==2?d.gc:d.challenger;
        _recordGDHAccountability(attempt,d.guilty,d.outcome);
        _exclude(d.guilty);
        setupDisputePending=false;emit SetupResolved(attempt,d.outcome,d.guilty);
        if(terminationReason==0){
            ++setupAttempt;setupRejected=false;gdhGroupsRecorded=false;
            delete _groupInformationReference;delete _masterKeyCommitments;setupChallengeEnd=0;
            emit SetupRestarted(setupAttempt,currentGC());
        }
    }
    function _exclude(address who) private {
        TaskTypes.Config storage cfg=_config();
        excluded[who]=true; // The sole caller first validates !excluded in _recordGDHAccountability.
        uint256 index=_subscriberIndex[who];
        if(index!=0){
            for(uint256 j=index-1;j+1<subscribers.length;j++){subscribers[j]=subscribers[j+1];_subscriberIndex[subscribers[j]]=j+1;}
            subscribers.pop();delete _subscriberIndex[who];
            if(subscribers.length==0)_terminate(2);
        }else{
            for(uint256 j;j<_publishers.length;j++)if(_publishers[j]==who){
                for(uint256 k=j;k+1<_publishers.length;k++)_publishers[k]=_publishers[k+1];
                _publishers.pop();break;
            }
            uint256 next=cfg.publisherCount-1;
            while(next<_publishers.length && IBroker(broker).reputationOf(_publishers[next])<cfg.minimumReputation)next++;
            if(next==_publishers.length)_terminate(1);
            else (_publishers[cfg.publisherCount-1],_publishers[next])=(_publishers[next],_publishers[cfg.publisherCount-1]);
        }
    }
    function _terminate(uint8 reason) private {
        terminationReason=reason;emit SetupTerminated(setupAttempt,reason);
    }
    function terminateSetup() external {
        TaskTypes.Config storage cfg=_config();
        require(terminationReason==0 && !keyActive,SetupContext());
        if(subscribers.length==0 && block.timestamp>=cfg.membershipEnd)_terminate(2);
        else if(block.timestamp>=cfg.setupEnd)_terminate(3);
        else{
            require(!selected && block.timestamp>=cfg.membershipEnd && _publishers.length<cfg.publisherCount,SetupContext());
            _terminate(1);
        }
    }

    mapping(uint256=>bytes32) public aggregateCID;
    struct Report {bytes32 transformed;bytes32 ciphertext;bytes signature;}
    struct Submission {address publisher;Report report;}
    mapping(uint256=>mapping(address=>Report)) private reports;
    mapping(uint256=>uint32) public submissionCount;
    function evidenceRecord(uint256 e,address publisher) external view returns(Report memory){return reports[e][publisher];}
    function submitBatchData(uint64 attempt,uint256 e,bytes32 aggregate,Submission[] calldata batch) external {
        TaskTypes.Config storage cfg=_config();
        require(keyActive && terminationReason==0 && msg.sender==cfg.serviceProvider && attempt==setupAttempt && e<cfg.epochs.length,SetupContext());
        bytes32 registered=aggregateCID[e];
        require(aggregate!=0 && batch.length>0 && (registered==0 || registered==aggregate),SetupContext());
        if(registered==0)aggregateCID[e]=aggregate;
        TaskTypes.EpochConfig storage p=cfg.epochs[e];
        require(block.timestamp>=p.collectionStart && block.timestamp<p.freezeTime,SetupContext());
        for(uint256 j;j<batch.length;j++){
            Submission calldata s=batch[j];Report calldata v=s.report;
            require(_isSelected(s.publisher) && v.transformed!=0 && v.ciphertext!=0 && reports[e][s.publisher].ciphertext==0,SetupContext());
            IBroker(broker).verifyReport(_epochContext(e),s.publisher,v.transformed,v.ciphertext,v.signature);
            reports[e][s.publisher]=v;++submissionCount[e];
        }
    }
    function evidenceState(uint256 e) public view returns(uint8){
        TaskTypes.Config storage cfg=_config();require(e<cfg.epochs.length,SetupContext());
        return !keyActive || block.timestamp<cfg.epochs[e].freezeTime?0:(submissionCount[e]==cfg.publisherCount?1:2);
    }

    struct EpochClaim {bytes encoded;bytes32 digest;uint64 challengeEnd;uint8 state;bool incorrect;bytes authoritative;}
    mapping(uint256=>EpochClaim) private claims;
    function _epochContext(uint256 e) private view returns(bytes memory){
        TaskTypes.Config storage cfg=_config();
        TaskTypes.EpochConfig memory p=cfg.epochs[e];
        return abi.encode(address(this),setupAttempt,p.id,p.m,p.n,keccak256("HDVS-BMCS-V4E-ALGORITHM1-U10000-HALFUP-V1"));
    }
    function epochClaim(uint256 e) external view returns(EpochClaim memory){return claims[e];}
    function uploadResult(uint64 attempt,uint256 e,bytes calldata value) external {
        TaskTypes.Config storage cfg=_config();
        require(keyActive && terminationReason==0 && attempt==setupAttempt && e<cfg.epochs.length && evidenceState(e)==1 && claims[e].state==0,SetupContext());
        require(msg.sender==subscribers[e%subscribers.length] && block.timestamp<cfg.epochs[e].claimEnd,SetupContext());
        EpochClaim storage q=claims[e];
        (q.encoded,q.digest)=IBroker(broker).claimData(_epochContext(e),msg.sender,cfg.publisherCount,cfg.epochs[e].m,value);
        q.challengeEnd=uint64(block.timestamp)+cfg.epochs[e].challengeDuration;q.state=1;
    }
    function adjudicate(uint64 attempt,uint256 e,bytes calldata body,bytes calldata signature) external {
        TaskTypes.Config storage cfg=_config();
        require(msg.sender==cfg.serviceProvider && keyActive && terminationReason==0 && attempt==setupAttempt && e<cfg.epochs.length,SetupContext());
        EpochClaim storage q=claims[e];
        require(q.state==1 && block.timestamp<q.challengeEnd,SetupContext());
        (uint8 outcome,bytes memory encoded,uint8[] memory flags,TaskTypes.Defect[] memory defects)=IBroker(broker).resultData(_epochContext(e),_enclaveSigner,cfg.publisherCount,cfg.epochs[e].m,_enclaveVersion,q.digest,body,signature);
        if(outcome==0){
            require(keccak256(encoded)!=keccak256(q.encoded),SetupContext());
            q.authoritative=encoded;q.incorrect=true;q.state=3;
        }else{
            uint256 next;
            for(uint256 i;i<cfg.publisherCount;i++)if(flags[i]!=0){
                require(next<defects.length && defects[next].slot==i,SetupContext());
                Report storage record=reports[e][_publishers[i]];
                require(defects[next].cid==aggregateCID[e] && defects[next].ciphertext==record.ciphertext,SetupContext());next++;
            }
            require(next==defects.length,SetupContext());
            q.authoritative=encoded;
            q.state=4; // Authenticated defects, no automatic subscriber misconduct.
        }
        _accountEpoch(e);
    }
    function finalizeEpoch(uint256 e) external {
        TaskTypes.Config storage cfg=_config();
        require(keyActive && terminationReason==0 && e<cfg.epochs.length,SetupContext());EpochClaim storage q=claims[e];
        if(evidenceState(e)==2){require(q.state==0,SetupContext());q.state=6;}
        else if(q.state==0){require(evidenceState(e)==1 && block.timestamp>=cfg.epochs[e].claimEnd,SetupContext());q.state=5;}
        else{
            require(q.state==1 && block.timestamp>=q.challengeEnd,SetupContext());
            require(!IBroker(broker).hasInvalidity(q.encoded),SetupContext());q.state=2;
        }
        _accountEpoch(e);
    }

    function requiredAdvance(bool subscriber_) external view returns(uint256){
        return subscriber_?sensingBudget+subscriberSecurity+verificationReserve+_config().economics.serviceFee:publisherSecurity;
    }
    function _accountEpoch(uint256 e) private {
        TaskTypes.Config storage cfg=_config();
        EpochClaim storage q=claims[e];uint256 N=cfg.publisherCount;uint256 NS=subscribers.length;
        address validator=subscribers[e%NS];
        if(q.state==5)funds[validator].unfulfilled=true;
        if(q.state==6){
            for(uint256 i;i<N;i++)if(reports[e][_publishers[i]].ciphertext==0)funds[_publishers[i]].unfulfilled=true;
        }else if(q.state==4){
            bytes memory packed=q.authoritative;
            for(uint256 i;i<N;i++)if(packed[4+i]!=0)funds[_publishers[i]].unfulfilled=true;
        }else if(q.state!=5){
            uint256 unit=uint256(cfg.epochs[e].n)*cfg.economics.cps;
            (uint256[] memory payouts,uint256 total,uint256 extra)=IBroker(broker).rewardAmounts(q.authoritative.length==0?q.encoded:q.authoritative,unit,NS,uint256(cfg.epochs[e].m)*unit,q.incorrect);
            for(uint256 i;i<N;i++)funds[_publishers[i]].credit+=payouts[i];
            funds[validator].sensing-=extra;
            for(uint256 j;j<NS;j++)funds[subscribers[j]].sensing-=total;
            if(q.incorrect){funds[validator].wrong++;funds[validator].reserve-=cfg.economics.verification;funds[cfg.serviceProvider].credit+=cfg.economics.verification;}
        }
        terminalEpochs++;
    }
    function payment() external {
        TaskTypes.Config storage cfg=_config();
        require(settlementState==0 && (terminationReason!=0 || (keyActive && terminalEpochs==cfg.epochs.length)),SetupContext());
        settlementState=terminationReason==0?1:2;
        for(uint256 i;i<funded.length;i++){
            address who=funded[i];Funds storage f=funds[who];
            f.credit+=f.sensing+f.security+f.reserve;
            if(settlementState==1)funds[cfg.serviceProvider].credit+=f.service;else f.credit+=f.service;
            f.sensing=0;f.security=0;f.reserve=0;f.service=0;
            if(!excluded[who])IBroker(broker).updateReputation(who,uint256(f.wrong)*cfg.economics.deltaV,f.wrong==0 && settlementState==1 && !f.unfulfilled && (f.role==2||_isSelected(who))?cfg.economics.delta:0);
        }
    }
    function withdraw() external {
        require(settlementState!=0,SetupContext());uint256 amount=funds[msg.sender].credit;require(amount>0,SetupContext());
        funds[msg.sender].credit=0;(bool ok,)=payable(msg.sender).call{value:amount}("");require(ok,SetupContext());
        emit MoneyRecorded(2,msg.sender,amount);
    }
}
