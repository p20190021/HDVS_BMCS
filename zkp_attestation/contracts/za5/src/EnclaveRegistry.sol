// SPDX-License-Identifier: MIT
pragma solidity 0.8.27;
import {INitroEnclaveVerifier,VerifierJournal,VerificationResult,ZkCoProcessorType} from "automata/INitroEnclaveVerifier.sol";
import {HistoricalKeyCodec} from "./HistoricalKeyCodec.sol";

/// Immutable historical recorder. No operational or production signer authority.
contract EnclaveRegistry {
    error InvalidConfiguration();
    error AlreadyRegistered();
    error VerifierCodeChanged();
    error AttestationNotSuccessful(VerificationResult result);
    error UnexpectedHistoricalJournal();
    error ReturnedJournalMismatch();
    uint8 public constant MODE = 1; // HISTORICAL_ATTESTATION_RECORD
    bytes32 public constant SERVICE_ID = keccak256("HDVS-BMCS-V4E:ZA5:HISTORICAL");
    INitroEnclaveVerifier public immutable nitroVerifier;
    bytes32 public immutable verifierCodeHash;
    bytes32 public immutable programId;
    bytes32 public immutable expectedJournalHash;
    bool public recorded;
    struct Registration {
        address signer;
        uint64 attestedAtMs;
        uint64 registeredAt;
        bytes32 keyHash;
        bytes32 journalHash;
    }
    Registration public registration;
    event HistoricalIdentityRegistered(
        bytes32 indexed serviceId,address indexed signer,bytes32 indexed keyHash,
        bytes32 journalHash,uint64 attestedAtMs,uint64 registeredAt,bytes authenticatedKey
    );

    constructor(INitroEnclaveVerifier verifier,bytes32 guestId,bytes32 journalHash) {
        if (address(verifier).code.length == 0 || guestId == 0 || journalHash == 0) revert InvalidConfiguration();
        nitroVerifier=verifier;verifierCodeHash=address(verifier).codehash;
        programId=guestId;expectedJournalHash=journalHash;
    }

    function registerHistorical(bytes calldata journal,bytes calldata proof) external returns (address signer) {
        if (recorded) revert AlreadyRegistered();
        if (address(nitroVerifier).codehash != verifierCodeHash) revert VerifierCodeChanged();
        // Permanent replay flag also prevents reentrancy. Any failure rolls it back,
        // together with the verifier's certificate-cache writes, in the same tx.
        recorded=true;
        VerifierJournal memory verified=nitroVerifier.verifyWithProgramId(journal,ZkCoProcessorType.Succinct,programId,proof);
        if (verified.result != VerificationResult.Success) revert AttestationNotSuccessful(verified.result);
        // Deliberately after actual verification: key/proof mutations reach crypto.
        bytes32 journalHash=keccak256(journal);
        if (journalHash != expectedJournalHash) revert UnexpectedHistoricalJournal();
        if (keccak256(abi.encode(verified)) != journalHash) revert ReturnedJournalMismatch();
        signer=HistoricalKeyCodec.decode(verified.publicKey);
        bytes32 keyHash=keccak256(verified.publicKey);
        registration=Registration(signer,verified.timestamp,uint64(block.timestamp),keyHash,journalHash);
        emit HistoricalIdentityRegistered(SERVICE_ID,signer,keyHash,journalHash,verified.timestamp,uint64(block.timestamp),verified.publicKey);
    }

    function isHistoricalIdentity(address signer) external view returns (bool) {
        return recorded && registration.signer == signer && signer != address(0);
    }
    function isAuthorizedSigner(address) external pure returns (bool) {return false;}
    function isHardwareAuthorizedSigner(address) external pure returns (bool) {return false;}
}
