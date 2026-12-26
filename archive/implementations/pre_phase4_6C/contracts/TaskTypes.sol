// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
/// Canonical immutable task terms and shared typed interfaces.
library TaskTypes {
    struct Economics {
        uint256 cps;uint256 verification;uint256 regeneration;uint256 keyVerification;uint256 challenge;uint256 incentive;
        uint32 affectedBound;uint32 alphaNumerator;uint32 alphaDenominator;
        uint16 delta;uint16 deltaV;uint16 deltaKG;uint256 serviceFee;
    }

    struct Output {uint8[][] acceptance;uint16[][] scores;uint8[] flags;}
    struct Defect {uint32 slot;bytes32 cid;bytes32 ciphertext;}

    struct EpochConfig {uint64 id;uint64 collectionStart;uint64 freezeTime;uint64 claimEnd;uint64 challengeDuration;uint32 m;uint32 n;uint8 scale;uint32 sigma;uint16 smt;uint16 mtv;}
    struct Config {bytes32 taskId;address serviceProvider;uint32 publisherCount;uint16 minimumReputation;uint64 membershipEnd;uint64 setupEnd;uint64 setupChallengeDuration;Economics economics;bytes sensingRequirements;EpochConfig[] epochs;}
}
interface IBroker {
    function serviceIdentityAt(address,uint64) external view returns(bytes memory,address,uint64,uint8);
    function updateReputation(address,uint256,uint16) external;
    function validateConfiguration(bytes calldata,address) external pure returns(uint256,uint256,uint256,uint256);
    function rewardAmounts(bytes calldata,uint256,uint256,uint256,bool) external pure returns(uint256[] memory,uint256,uint256);

    function verifyReport(bytes calldata,address,bytes32,bytes32,bytes32,bytes calldata) external pure;
    function signatureSigner(bytes32,bytes calldata) external pure returns(address);
    function claimData(bytes calldata,address,uint256,uint256,bytes calldata) external pure returns(bytes memory,bytes32);
    function resultData(bytes calldata,address,uint256,uint256,uint64,bytes32,bytes calldata,bytes calldata) external pure returns(uint8,bytes memory,uint8[] memory,TaskTypes.Defect[] memory);
    function hasInvalidity(bytes calldata) external pure returns(bool);

    function enclaveEncryptionKey(address,uint64) external view returns(bytes32);
    function keyResultSigner(bytes calldata,uint8,bytes calldata) external view returns(address);

    function roles(address) external view returns(uint8);
    function reputationOf(address) external view returns(uint16);
    function rankPublishers(address[] calldata,uint16) external view returns(address[] memory);
    function serviceIdentity(address) external view returns(bytes memory,address,uint64,uint8);
}
interface ITask {

    function broker() external view returns(address);
    function initialize(address,bytes calldata) external;
    function enclaveIdentity() external view returns(bytes memory,address,uint64,uint8);
}
