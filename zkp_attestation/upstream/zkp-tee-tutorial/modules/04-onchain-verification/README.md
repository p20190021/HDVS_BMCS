# On-Chain Verification

Deploy and use the TEEVerifier contract on Base Sepolia for verifying TEE attestation ZK proofs.

## Prerequisites

- Foundry installed (`forge`, `cast`)
- Base Sepolia ETH for gas
- Private key with funds

## Setup

```bash
cd contracts

# Install forge-std
forge install foundry-rs/forge-std --no-commit
```

## Deploy

```bash
# Set environment variables
export PRIVATE_KEY=<your-private-key>
export BASE_SEPOLIA_RPC_URL=https://sepolia.base.org
export PROGRAM_VKEY=<sp1-program-vkey>  # From proof generation

# Deploy
forge script script/Deploy.s.sol --rpc-url $BASE_SEPOLIA_RPC_URL --broadcast --private-key $PRIVATE_KEY
```

## Verify Proof On-Chain

```bash
# Using the verify-proof script
cd ../scripts
./verify-proof.sh <proof.json> <contract-address>
```

Or manually with cast:

```bash
# Extract values from proof.json
JOURNAL=$(jq -r '.raw_proof.journal' proof.json)
PROOF=$(jq -r '.onchain_proof' proof.json)

# Call verifyAttestation
cast send $CONTRACT_ADDRESS \
    "verifyAttestation(bytes,bytes)" \
    $JOURNAL $PROOF \
    --rpc-url $BASE_SEPOLIA_RPC_URL \
    --private-key $PRIVATE_KEY
```

## Contract Addresses

| Network | SP1 Verifier Gateway (Groth16) |
|---------|-------------------------------|
| Base Sepolia | `0x397A5f7f3dBd538f23DE225B51f532c34448dA9B` |

## Contract Interface

```solidity
// Verify attestation proof
function verifyAttestation(bytes calldata publicValues, bytes calldata proofBytes) external returns (bool);

// Check if quote was verified
function isQuoteVerified(bytes32 quoteHash) external view returns (bool);
```
