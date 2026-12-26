// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title ISP1Verifier
/// @notice Interface for the SP1 Verifier Gateway
interface ISP1Verifier {
    /// @notice Verifies a SP1 proof
    /// @param programVKey The verification key for the program
    /// @param publicValues The public values (journal) from the proof
    /// @param proofBytes The proof bytes
    function verifyProof(
        bytes32 programVKey,
        bytes calldata publicValues,
        bytes calldata proofBytes
    ) external view;
}
