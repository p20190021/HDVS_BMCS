// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {ISP1Verifier} from "./interfaces/ISP1Verifier.sol";

/// @title TEEVerifier
/// @notice Unified verifier for TEE attestations (AWS Nitro + Intel TDX) using SP1 ZK proofs
/// @dev Uses Succinct SP1 Verifier Gateway on Base Sepolia
contract TEEVerifier {
    /// @notice SP1 Verifier Gateway address on Base Sepolia (Groth16)
    address public immutable SP1_VERIFIER;

    /// @notice Program verification key for DCAP attestation verification
    bytes32 public programVKey;

    /// @notice Contract owner
    address public owner;

    /// @notice Emitted when an attestation is verified
    event AttestationVerified(
        bytes32 indexed quoteHash,
        address indexed verifier,
        uint8 teeType,
        uint256 timestamp
    );

    /// @notice Mapping of verified quote hashes
    mapping(bytes32 => bool) public verifiedQuotes;

    /// @notice TEE type constants
    uint8 public constant TEE_TYPE_NITRO = 1;
    uint8 public constant TEE_TYPE_TDX = 2;

    modifier onlyOwner() {
        require(msg.sender == owner, "Not owner");
        _;
    }

    constructor(address _sp1Verifier, bytes32 _programVKey) {
        SP1_VERIFIER = _sp1Verifier;
        programVKey = _programVKey;
        owner = msg.sender;
    }

    /// @notice Update the program verification key
    /// @param _programVKey New verification key
    function setProgramVKey(bytes32 _programVKey) external onlyOwner {
        programVKey = _programVKey;
    }

    /// @notice Verify a TEE attestation ZK proof
    /// @param publicValues The public values from the proof (journal)
    /// @param proofBytes The Groth16 proof bytes
    /// @return success Whether verification succeeded
    function verifyAttestation(
        bytes calldata publicValues,
        bytes calldata proofBytes
    ) external returns (bool success) {
        // Verify the SP1 proof
        ISP1Verifier(SP1_VERIFIER).verifyProof(
            programVKey,
            publicValues,
            proofBytes
        );

        // Extract TEE type and quote hash from public values
        // Format depends on the SP1 program - adjust as needed
        require(publicValues.length >= 33, "Invalid public values");

        // First byte: verification success (1 = success)
        require(publicValues[0] == 0x01, "Attestation verification failed in zkVM");

        // Next 32 bytes: quote hash
        bytes32 quoteHash;
        assembly {
            quoteHash := calldataload(add(publicValues.offset, 1))
        }

        // Determine TEE type from public values if available (byte 33)
        uint8 teeType = publicValues.length > 33 ? uint8(publicValues[33]) : TEE_TYPE_TDX;

        // Mark quote as verified
        verifiedQuotes[quoteHash] = true;

        emit AttestationVerified(quoteHash, msg.sender, teeType, block.timestamp);

        return true;
    }

    /// @notice Check if a quote has been verified
    /// @param quoteHash Hash of the quote to check
    /// @return Whether the quote has been verified
    function isQuoteVerified(bytes32 quoteHash) external view returns (bool) {
        return verifiedQuotes[quoteHash];
    }
}
