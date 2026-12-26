// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
enum ZkCoProcessorType {
    Unknown,
    RiscZero,
    Succinct,
    Pico
}
struct VerifierJournal {
    VerificationResult result;
    uint8 trustedCertsPrefixLen;
    uint64 timestamp;
    bytes32[] certs;
    bytes userData;
    bytes nonce;
    bytes publicKey;
    Pcr[] pcrs;
    string moduleId;
}
struct Bytes48 {
    bytes32 first;
    bytes16 second;
}
struct Pcr {
    uint64 index;
    Bytes48 value;
}
enum VerificationResult {
    Success,
    RootCertNotTrusted,
    IntermediateCertsNotTrusted,
    InvalidTimestamp
}

interface INitroEnclaveVerifier {function verifyWithProgramId(bytes calldata journal,ZkCoProcessorType coprocessor,bytes32 programId,bytes calldata proof) external returns(VerifierJournal memory);}


interface INitroRegistrationVerifier is INitroEnclaveVerifier {
    function maxTimeDiff() external view returns(uint64);
    function rootCert() external view returns(bytes32);
    function isVerifierIdSupported(ZkCoProcessorType,bytes32) external view returns(bool);
}
