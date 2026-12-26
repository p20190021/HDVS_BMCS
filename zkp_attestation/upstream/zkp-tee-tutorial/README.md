# ZKP Tutorial: TEE Attestation to On-Chain Verification

Transform Trusted Execution Environment (TEE) attestations into zero-knowledge proofs that can be verified on-chain. This tutorial covers AWS Nitro Enclaves and Intel TDX.

## What You'll Learn

1. **TEE Attestation**: How AWS Nitro and Intel TDX generate cryptographic proofs of secure execution
2. **ZK Proof Generation**: Converting attestations into succinct proofs using SP1 zkVM
3. **On-Chain Verification**: Verifying proofs on Ethereum L2s without exposing raw attestation data

## Supported Platforms

| TEE Type | Quote Format | CLI Tool | Verifier Network |
|----------|-------------|----------|------------------|
| **AWS Nitro** | CBOR attestation doc | `nitro-attest-cli` | Base Sepolia |
| **Intel TDX** | DCAP Quote v4 | `automata-dcap` | Automata Testnet |

## Prerequisites

- [Succinct Network](https://network.succinct.xyz/) account (for ZK proof generation)
- ~0.1 credits per proof (~$0.10)

```bash
# Clone and setup
git clone <this-repo>
cd zkp-tutorial
cp .env.example .env
# Edit .env with your SP1_PRIVATE_KEY
```

### OS Support

| Platform | Status | Notes |
|----------|--------|-------|
| **Linux x86_64** | Pre-built binaries included | Ready to use |
| **macOS (Intel/Apple Silicon)** | Build from source | Run `./scripts/build-macos.sh` |
| **Windows** | Use WSL2 | Linux binaries work in WSL |

**macOS users**: Build the CLI tools before running the tutorial:
```bash
./scripts/build-macos.sh  # Takes ~5-10 minutes
```

---

## Quick Start: AWS Nitro

Test with included sample attestation (no AWS account needed):

```bash
# 1. Inspect the sample attestation document
./bin/nitro-attest-cli debug doc --report modules/01-aws-nitro/attestation_1.report

# 2. Generate a proof (dev mode - instant, but can't verify on-chain)
DEV_MODE=true SKIP_TIME_VALIDITY_CHECK=true \
  ./bin/nitro-attest-cli prove \
    --sp1 \
    --report modules/01-aws-nitro/attestation_1.report \
    --out proof.json

# 3. Verify sample proof on-chain (Base Sepolia)
./bin/nitro-attest-cli proof verify-on-chain \
  --proof modules/01-aws-nitro/sample_proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org
```

**Generate a real proof** (requires Succinct credits):

```bash
source .env
SKIP_TIME_VALIDITY_CHECK=true \
  ./bin/nitro-attest-cli prove \
    --sp1 \
    --report modules/01-aws-nitro/attestation_1.report \
    --out my_proof.json

# Verify on-chain
./bin/nitro-attest-cli proof verify-on-chain \
  --proof my_proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org
```

See [modules/01-aws-nitro/](modules/01-aws-nitro/) for the complete E2E guide including launching your own enclave.

---

## Quick Start: Intel TDX

Test with the included GCP TDX quote (verified working):

```bash
# 1. Check collateral availability
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path modules/02-tdx-gcp/gcp_quote.hex \
  qpl check

# 2. Generate SP1 Groth16 proof
source .env
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path modules/02-tdx-gcp/gcp_quote.hex \
  zkvm sp1 prove \
  --sp1-private-key $SP1_PRIVATE_KEY \
  --proof-system groth16 \
  --output-path proof.json

# 3. Verify proof on-chain (Automata Testnet)
./bin/automata-dcap \
  --network automata_testnet \
  verify zk \
  --artifact proof.json
```

**Verified output includes:**
- Quote version and TCB status
- MR_TD (Trust Domain measurement)
- RTMRs (Runtime measurements)
- Intel Security Advisories

See [modules/02-tdx-gcp/](modules/02-tdx-gcp/) for the complete E2E guide including VM setup.

---

## Architecture

```
                    TEE ATTESTATION → ZK PROOF → ON-CHAIN VERIFICATION

┌─────────────────────┐     ┌─────────────────────┐     ┌─────────────────────┐
│   TEE Environment   │     │   Succinct Network  │     │   Blockchain        │
│                     │     │                     │     │                     │
│  ┌───────────────┐  │     │  ┌───────────────┐  │     │  ┌───────────────┐  │
│  │ AWS Nitro     │  │────>│  │ SP1 zkVM      │  │────>│  │ Verifier      │  │
│  │ Enclave       │  │     │  │               │  │     │  │ Contract      │  │
│  └───────────────┘  │     │  │ Proves:       │  │     │  │               │  │
│         or          │     │  │ - Signature   │  │     │  │ Outputs:      │  │
│  ┌───────────────┐  │     │  │ - Cert chain  │  │     │  │ - PCRs/MRs    │  │
│  │ Intel TDX     │  │     │  │ - Freshness   │  │     │  │ - TCB status  │  │
│  │ VM            │  │     │  └───────────────┘  │     │  │ - User data   │  │
│  └───────────────┘  │     │                     │     │  └───────────────┘  │
│                     │     │                     │     │                     │
│  attestation.bin    │     │     proof.json      │     │     Verified!       │
└─────────────────────┘     └─────────────────────┘     └─────────────────────┘
```

---

## Modules

| Module | Description | Status |
|--------|-------------|--------|
| [01-aws-nitro](modules/01-aws-nitro/) | AWS Nitro Enclave attestation | Ready |
| [02-tdx-gcp](modules/02-tdx-gcp/) | Intel TDX on Google Cloud | Ready |
| [03-tdx-phala](modules/03-tdx-phala/) | Intel TDX on Phala Cloud | Partial* |
| [04-onchain-verification](modules/04-onchain-verification/) | Verifier smart contracts | Ready |

*Phala attestation generation works, but ZK proof generation fails because their platform's TCB level isn't in Automata's on-chain PCCS. See [troubleshooting](modules/03-tdx-phala/README.md#troubleshooting).

---

## CLI Reference

### AWS Nitro (`nitro-attest-cli`)

```bash
# Inspect attestation document
./bin/nitro-attest-cli debug doc --report attestation.bin

# Generate proof (dev mode - fast but fake)
DEV_MODE=true ./bin/nitro-attest-cli prove --sp1 --report attestation.bin --out proof.json

# Generate real proof (requires Succinct credits)
./bin/nitro-attest-cli prove --sp1 --report attestation.bin --out proof.json

# Verify on-chain (Base Sepolia)
./bin/nitro-attest-cli proof verify-on-chain \
  --proof proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org
```

### Intel TDX (`automata-dcap`)

```bash
# Check collateral availability
./bin/automata-dcap --network automata_testnet --quote-path quote.hex qpl check

# Generate SP1 Groth16 proof
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path quote.hex \
  zkvm sp1 prove \
  --sp1-private-key $SP1_PRIVATE_KEY \
  --proof-system groth16 \
  --output-path proof.json

# Verify proof on-chain
./bin/automata-dcap --network automata_testnet verify zk --artifact proof.json
```

---

## Deployed Contracts

### AWS Nitro Verifier

| Network | Contract Address | Chain ID |
|---------|------------------|----------|
| **Base Sepolia** | `0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B` | 84532 |
| Holesky | `0xF3B35f928B6848785c287A601ceDe5f4b522420C` | 17000 |
| Sepolia | `0xF3B35f928B6848785c287A601ceDe5f4b522420C` | 11155111 |

### Intel TDX DCAP Verifier

| Network | Version | Description |
|---------|---------|-------------|
| **Automata Testnet** | v1.1 | Full DCAP verification with SP1/RISC0/Pico |

Contract addresses: [automata-dcap-attestation](https://github.com/automata-network/automata-dcap-attestation)

---

## Environment Variables

| Variable | Description |
|----------|-------------|
| `SP1_PRIVATE_KEY` | Succinct network private key (required for real proofs) |
| `DEV_MODE=true` | Generate fake proofs for testing (can't verify on-chain) |
| `SKIP_TIME_VALIDITY_CHECK=true` | Skip certificate expiration check (for old samples) |
| `RPC_URL` | Override RPC endpoint |
| `VERIFIER` | Override verifier contract address |

---

## Troubleshooting

### "insufficient balance" (Succinct)
Your Succinct network account needs credits. Purchase at https://network.succinct.xyz/

### "unsupported TCB in pck extension" (TDX)
The platform's TCB level isn't registered in on-chain PCCS. This is a platform-specific issue. GCP TDX works; Phala TDX currently fails. Check collateral:
```bash
./bin/automata-dcap --network automata_testnet --quote-path quote.hex qpl check
```

### "Report signed X seconds ago" (Nitro)
Attestation certificate expired. Use `SKIP_TIME_VALIDITY_CHECK=true` for old samples.

### Hex decode error on proof verification (TDX)
Remove `0x` prefix from `program_id` in proof.json:
```bash
sed -i 's/"program_id": "0x/"program_id": "/g' proof.json
```

---

## How It Works

### 1. TEE Attestation
- **AWS Nitro**: Enclave generates CBOR-encoded COSE_Sign1 document with PCR measurements
- **Intel TDX**: TD generates DCAP Quote v4 with MR_TD and RTMR measurements

### 2. ZK Proof Generation
The SP1 zkVM circuit verifies:
- Cryptographic signature validity
- Certificate chain (root CA → PCK)
- TCB status against Intel's database
- Freshness (optional timestamp check)

### 3. On-Chain Verification
Smart contract verifies the Groth16/Plonk proof and extracts:
- Platform measurements (PCRs for Nitro, MR_TD/RTMRs for TDX)
- TCB security status
- User-provided report data
- Advisory IDs (security patches applied)

---

## References

### AWS Nitro
- [AWS Nitro Enclaves User Guide](https://docs.aws.amazon.com/enclaves/latest/user/)
- [aws-nitro-enclave-attestation](https://github.com/automata-network/aws-nitro-enclave-attestation)

### Intel TDX
- [Intel TDX Overview](https://www.intel.com/content/www/us/en/developer/tools/trust-domain-extensions/overview.html)
- [automata-dcap-attestation](https://github.com/automata-network/automata-dcap-attestation)
- [Phala Cloud Documentation](https://docs.phala.network/)

### ZK Infrastructure
- [Succinct Network](https://network.succinct.xyz/)
- [SP1 Documentation](https://docs.succinct.xyz/)

---

## License

MIT
