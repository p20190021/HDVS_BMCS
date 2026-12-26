// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "../AttestationTypes.sol";

/// Development fixture ONLY. Does not verify a proof or certificate signature.
contract RegistrationVerifierFixture is INitroRegistrationVerifier {
    uint64 public constant maxTimeDiff=120;
    bytes32 public constant rootCert=keccak256("TEST_ONLY_ROOT");
    bytes32 public constant guest=keccak256("TEST_ONLY_PROGRAM");
    function isVerifierIdSupported(ZkCoProcessorType c,bytes32 g) external pure returns(bool){return c==ZkCoProcessorType.Succinct && g==guest;}
    function verifyWithProgramId(bytes calldata journal,ZkCoProcessorType c,bytes32 g,bytes calldata proof) external view returns(VerifierJournal memory j) {
        require(c==ZkCoProcessorType.Succinct && g==guest && keccak256(proof)==keccak256("TEST_ONLY_VALID_PROOF"),"fixture proof/program");
        j=abi.decode(journal,(VerifierJournal));
        if(j.certs.length==0 || j.certs[0]!=rootCert)j.result=VerificationResult.RootCertNotTrusted;
        uint64 seconds_=j.timestamp/1000;
        if(seconds_>block.timestamp || block.timestamp>uint256(seconds_)+maxTimeDiff)j.result=VerificationResult.InvalidTimestamp;
    }
}
