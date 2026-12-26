# CLI Tools

Pre-built binaries for ZK proof generation using SP1 zkVM.

## Pre-built Binaries

| Platform | Directory | Status |
|----------|-----------|--------|
| **Linux x86_64** | `bin/linux-x86_64/` | Included |
| **macOS (Intel)** | `bin/darwin-x86_64/` | Build from source |
| **macOS (Apple Silicon)** | `bin/darwin-arm64/` | Build from source |

### Linux x86_64 (Included)

Pre-built binaries are included for Linux x86_64:

```bash
# From repository root
./bin/linux-x86_64/automata-dcap --help
./bin/linux-x86_64/nitro-attest-cli --help
```

### macOS (Build from Source)

macOS users need to build from source. This takes ~5-10 minutes:

```bash
# Install Rust if needed
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh

# Build and install binaries
./scripts/build-macos.sh

# Or manually (see Build from Source section below)
```

---

## Build from Source

### Prerequisites

- Rust toolchain (1.75+)
- Git

### automata-dcap (Intel TDX)

```bash
# Clone repository
git clone --recurse-submodules https://github.com/automata-network/automata-dcap-attestation.git
cd automata-dcap-attestation/rust-crates

# Build with SP1 support only (smaller binary, faster build)
cargo build --release --package automata-dcap-cli --no-default-features --features sp1

# Copy to zkp-tutorial bin directory
# For macOS Intel:
mkdir -p /path/to/zkp-tutorial/bin/darwin-x86_64
cp target/release/automata-dcap /path/to/zkp-tutorial/bin/darwin-x86_64/

# For macOS Apple Silicon:
mkdir -p /path/to/zkp-tutorial/bin/darwin-arm64
cp target/release/automata-dcap /path/to/zkp-tutorial/bin/darwin-arm64/
```

### nitro-attest-cli (AWS Nitro)

```bash
# Clone repository
git clone https://github.com/automata-network/aws-nitro-enclave-attestation.git
cd aws-nitro-enclave-attestation

# Build with SP1 support only
cargo build --release --package nitro-attest-cli --no-default-features --features sp1

# Copy to zkp-tutorial bin directory (same as above)
cp target/release/nitro-attest-cli /path/to/zkp-tutorial/bin/darwin-x86_64/
# or for Apple Silicon:
cp target/release/nitro-attest-cli /path/to/zkp-tutorial/bin/darwin-arm64/
```

---

## Tool Reference

### automata-dcap

Generate and verify SP1 ZK proofs for Intel TDX DCAP attestation.

**Repository**: https://github.com/automata-network/automata-dcap-attestation

```bash
# Check collateral availability
automata-dcap --network automata_testnet --quote-path quote.hex qpl check

# Generate SP1 Groth16 proof
automata-dcap \
  --network automata_testnet \
  --quote-path quote.hex \
  zkvm sp1 prove \
  --sp1-private-key $SP1_PRIVATE_KEY \
  --proof-system groth16 \
  --output-path proof.json

# Verify ZK proof on-chain
automata-dcap --network automata_testnet verify zk --artifact proof.json
```

**Environment Variables:**
```bash
export SP1_PRIVATE_KEY=<your-succinct-key>
```

### nitro-attest-cli

Generate and verify SP1 ZK proofs for AWS Nitro Enclave attestations.

**Repository**: https://github.com/automata-network/aws-nitro-enclave-attestation

```bash
# Inspect attestation document
nitro-attest-cli debug doc --report attestation.report

# Generate SP1 proof
nitro-attest-cli prove --sp1 --report attestation.report --out proof.json

# Verify on-chain (Base Sepolia)
nitro-attest-cli proof verify-on-chain \
  --proof proof.json \
  --contract 0x08e49F31Ab11b17f3a5BaA36e6744E9B532bC87B \
  --rpc-url https://sepolia.base.org
```

**Environment Variables:**
```bash
export SP1_PRIVATE_KEY=<your-succinct-key>
# For old attestations:
export SKIP_TIME_VALIDITY_CHECK=true
```
