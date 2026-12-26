# AWS Nitro Enclave → ZK Proof → On-Chain Verification

> **macOS users**: Run `./scripts/build-macos.sh` from the repository root first.

This module demonstrates the complete flow:
1. Generate attestation from an AWS Nitro Enclave
2. Create a ZK proof of attestation validity
3. Verify the proof on-chain (Base Sepolia)

## Quick Start (Using Sample Data)

Test the workflow with included sample attestation and proof:

```bash
# From zkp-tutorial root directory

# 1. Inspect the sample attestation document
./bin/nitro-attest-cli debug doc --report modules/01-aws-nitro/attestation_1.report

# 2. Verify sample proof on-chain (Base Sepolia) - works immediately!
./bin/nitro-attest-cli proof verify-on-chain \
  --proof modules/01-aws-nitro/sample_proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org

# Expected output shows attestation data:
# - result: InvalidTimestamp (expected - old attestation from Aug 2024)
# - userData: "Automata MPC Demo"
# - moduleId: "i-07fd4cc4df935eab0-enc01915a74e6ed4aa6"
# - PCR[3], PCR[4] values
```

### Generate Your Own Proofs

```bash
# Dev mode (fast, fake proof - can't verify on-chain)
DEV_MODE=true SKIP_TIME_VALIDITY_CHECK=true \
  ./bin/nitro-attest-cli prove \
    --sp1 \
    --report modules/01-aws-nitro/attestation_1.report \
    --out proof.json

# Real proof (requires Succinct network credits ~0.1)
export SP1_PRIVATE_KEY=<your-succinct-private-key>
SKIP_TIME_VALIDITY_CHECK=true \
  ./bin/nitro-attest-cli prove \
    --sp1 \
    --report modules/01-aws-nitro/attestation_1.report \
    --out proof.json

# Verify your proof on-chain
./bin/nitro-attest-cli proof verify-on-chain \
  --proof proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org
```

## Full E2E Flow

### Prerequisites

- AWS account with EC2 access
- Enclave-enabled EC2 instance type (c5.xlarge, m5.xlarge, etc.)
- [Succinct network](https://network.succinct.xyz/) account with credits (~0.1 credits per proof)

### Step 1: Launch Nitro Enclave EC2 Instance

```bash
# Create security group allowing SSH
aws ec2 create-security-group \
  --group-name nitro-sg \
  --description "Nitro Enclave SG"

aws ec2 authorize-security-group-ingress \
  --group-name nitro-sg \
  --protocol tcp --port 22 --cidr 0.0.0.0/0

# Launch enclave-enabled instance
aws ec2 run-instances \
  --image-id ami-0c9c942bd7bf113a2 \
  --instance-type c5.xlarge \
  --key-name your-key \
  --security-groups nitro-sg \
  --enclave-options Enabled=true \
  --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":30}}]'
```

### Step 2: Configure Enclave Environment

SSH into the instance:

```bash
ssh -i ~/.ssh/your-key.pem ec2-user@<instance-ip>

# Install nitro-cli and Docker
sudo amazon-linux-extras install aws-nitro-enclaves-cli -y
sudo yum install aws-nitro-enclaves-cli-devel docker -y
sudo systemctl start docker
sudo systemctl enable docker
sudo usermod -aG docker ec2-user

# Configure enclave allocator
sudo tee /etc/nitro_enclaves/allocator.yaml << 'EOF'
memory_mib: 512
cpu_count: 2
EOF

sudo systemctl start nitro-enclaves-allocator
sudo systemctl enable nitro-enclaves-allocator

# Logout and back in for docker group
exit
```

### Step 3: Build and Run Enclave

```bash
ssh -i ~/.ssh/your-key.pem ec2-user@<instance-ip>

# Clone attestation SDK
git clone https://github.com/aws/aws-nitro-enclaves-sdk-c.git
cd aws-nitro-enclaves-sdk-c

# Build a simple attestation enclave
# (See AWS docs for custom enclave builds)

# Build EIF
nitro-cli build-enclave \
  --docker-uri your-enclave:latest \
  --output-file enclave.eif

# Run enclave
nitro-cli run-enclave \
  --eif-path enclave.eif \
  --memory 512 \
  --cpu-count 2

# Get attestation from your enclave application
# Output: attestation.bin
```

### Step 4: Generate ZK Proof

Copy attestation file to your local machine and generate proof:

```bash
# Set Succinct network key
export SP1_PRIVATE_KEY=<your-succinct-private-key>

# Generate proof (takes ~30 seconds on Succinct network)
./bin/nitro-attest-cli prove \
  --sp1 \
  --report attestation.bin \
  --out proof.json
```

### Step 5: Verify On-Chain

```bash
# Verify proof on Base Sepolia (read-only call)
./bin/nitro-attest-cli proof verify-on-chain \
  --proof proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org
```

## Contract Addresses

| Network | Chain ID | NitroEnclaveVerifier |
|---------|----------|---------------------|
| Base Sepolia | 84532 | `0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B` |
| Holesky | 17000 | `0xF3B35f928B6848785c287A601ceDe5f4b522420C` |
| Sepolia | 11155111 | `0xF3B35f928B6848785c287A601ceDe5f4b522420C` |

## SP1 Program IDs (v5.0.0)

| ID | Value |
|----|-------|
| Verifier ID | `0x006dc1bd019cd45e49212a0a19dcf34a97ec241683242d515bf80a669c749695` |
| Verifier Proof ID | `0x80dee0369217356743412524a934cf1db420613f45b5900ccd14f0379596741c` |
| Aggregator ID | `0x007641a95f7245e8202dc22926215253c4849eb1e2774618d82c38cd9fd8feae` |

## Attestation Document Structure

AWS Nitro attestation documents are CBOR-encoded COSE_Sign1 structures:

| PCR | Description |
|-----|-------------|
| PCR0 | Hash of enclave image |
| PCR1 | Hash of kernel + bootstrap |
| PCR2 | Hash of application |
| PCR3 | Hash of IAM role |
| PCR4 | Hash of instance ID |
| PCR8 | Hash of signing certificate |

## Debugging

```bash
# Inspect attestation document
./bin/nitro-attest-cli debug doc --report attestation.bin

# Example output:
# Doc:
#     Module ID: i-07fd4cc4df935eab0-enc01915a74e6ed4aa6
#     Timestamp: Aug 16 09:11:49 2024 +00:00
#     PCR[3]: 0xb0c424e9f3727f78f370d4332f3e6e2...
#     PCR[4]: 0xdcd9866c46ee2878f5fd80f955c12a8c...
```

## Environment Variables

| Variable | Description |
|----------|-------------|
| `SP1_PRIVATE_KEY` | Succinct network private key (required for real proofs) |
| `DEV_MODE=true` | Generate fake proofs for testing |
| `SKIP_TIME_VALIDITY_CHECK=true` | Skip certificate expiration check |
| `VERIFIER` | Override verifier contract address |
| `RPC_URL` | Override RPC endpoint |

## Troubleshooting

### "Report signed X seconds ago"
The attestation certificate chain has expired. Use `SKIP_TIME_VALIDITY_CHECK=true` for old samples, or generate a fresh attestation.

### "Program ID mismatch"
The proof was generated with different program versions than on-chain config. Check the SP1 Program IDs table matches your CLI version.

### "insufficient balance"
Your Succinct network account needs credits. Purchase at https://network.succinct.xyz/

## References

- [AWS Nitro Enclaves User Guide](https://docs.aws.amazon.com/enclaves/latest/user/)
- [aws-nitro-enclave-attestation SDK](https://github.com/automata-network/aws-nitro-enclave-attestation)
- [Succinct Network](https://network.succinct.xyz/)
