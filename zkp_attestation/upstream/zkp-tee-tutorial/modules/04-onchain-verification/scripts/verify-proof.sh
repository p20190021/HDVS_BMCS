#!/bin/bash
set -e

# Verify TEE attestation proof on-chain
# Usage: ./verify-proof.sh <proof.json> <contract-address>

if [ $# -lt 2 ]; then
    echo "Usage: $0 <proof.json> <contract-address>"
    exit 1
fi

PROOF_FILE=$1
CONTRACT_ADDRESS=$2

# Check required env vars
if [ -z "$BASE_SEPOLIA_RPC_URL" ]; then
    export BASE_SEPOLIA_RPC_URL="https://sepolia.base.org"
fi

if [ -z "$PRIVATE_KEY" ]; then
    echo "Error: PRIVATE_KEY environment variable not set"
    exit 1
fi

# Extract values from proof file
JOURNAL=$(jq -r '.raw_proof.journal' "$PROOF_FILE")
PROOF=$(jq -r '.onchain_proof' "$PROOF_FILE")

if [ "$JOURNAL" = "null" ] || [ "$PROOF" = "null" ]; then
    echo "Error: Invalid proof file format"
    exit 1
fi

echo "Verifying proof on Base Sepolia..."
echo "Contract: $CONTRACT_ADDRESS"
echo "Journal: ${JOURNAL:0:20}..."
echo "Proof: ${PROOF:0:20}..."

# Send transaction
TX_HASH=$(cast send "$CONTRACT_ADDRESS" \
    "verifyAttestation(bytes,bytes)" \
    "$JOURNAL" "$PROOF" \
    --rpc-url "$BASE_SEPOLIA_RPC_URL" \
    --private-key "$PRIVATE_KEY" \
    --json | jq -r '.transactionHash')

echo "Transaction submitted: $TX_HASH"
echo "Waiting for confirmation..."

# Wait for receipt
cast receipt "$TX_HASH" --rpc-url "$BASE_SEPOLIA_RPC_URL"

echo "Proof verified successfully!"
