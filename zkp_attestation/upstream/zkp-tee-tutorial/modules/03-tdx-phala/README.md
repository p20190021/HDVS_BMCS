# TDX on Phala Cloud

> **macOS users**: Run `./scripts/build-macos.sh` from the repository root first.

Generate Intel TDX attestation quotes on Phala Cloud CVMs (Confidential Virtual Machines).

## Current Status

| Step | Status | Notes |
|------|--------|-------|
| Attestation generation | Working | Quote generated successfully |
| Collateral fetch | Working | All collaterals present on-chain |
| ZK proof generation | **FAILS** | TCB level not in on-chain database |
| On-chain verification | N/A | Blocked by proof generation |

**Root cause**: Phala's platform FMSPC (`90c06f000000`) has collaterals on-chain, but the specific TCB level from the PCK certificate isn't in Automata's TCB info database.

---

## Test the Current State

```bash
# From zkp-tutorial root directory

# 1. Check collateral availability (passes)
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path modules/03-tdx-phala/phala_quote.hex \
  qpl check

# 2. Attempt to generate proof (FAILS)
source .env
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path modules/03-tdx-phala/phala_quote.hex \
  zkvm sp1 prove \
  --sp1-private-key $SP1_PRIVATE_KEY \
  --proof-system groth16 \
  --output-path proof.json

# Error: "unsupported TCB in pck extension"
```

---

## Full E2E Flow (Attestation Generation)

This part works. The issue is on Automata's side (missing TCB levels).

### Prerequisites

- Phala Cloud account
- Docker

### Key Differences from GCP

| Feature | GCP TDX | Phala TDX |
|---------|---------|-----------|
| RTMR3 Extension | Blocked | Supported via dstack API |
| Event Logging | Not available | Full event log support |
| Deployment | Manual VM | Docker container |

### Build

```bash
cd attestation-app
cargo build --release
```

### Run Locally (for testing)

```bash
# Generate attestation (on TDX hardware only)
./target/release/tdx-phala-attestation > attestation.bin

# With RTMR3 extension (Phala only)
./target/release/tdx-phala-attestation --extend-rtmr "app-init" --payload "v1.0.0"
```

### Deploy to Phala Cloud

```bash
# Build and push Docker image
docker build -t your-registry/tee-zkp:latest .
docker push your-registry/tee-zkp:latest

# Deploy via Phala Cloud dashboard using docker-compose.yml
```

**docker-compose.yml:**
```yaml
services:
  tdx-attestation:
    image: your-registry/tee-zkp:latest
    container_name: tdx-attestation
    privileged: true
    ports:
      - "8080:8080"
    volumes:
      - /var/run/dstack.sock:/var/run/dstack.sock
```

### HTTP Endpoints (when running as server)

```bash
# Get attestation
curl http://<cvm-endpoint>:8080/attestation > attestation.bin

# Get attestation with custom report data
curl "http://<cvm-endpoint>:8080/attestation?report_data=0x..." > attestation.bin
```

### Convert to Hex for CLI

```bash
xxd -p attestation.bin | tr -d '\n' > quote.hex
```

---

## RTMR3 Extension

Phala Cloud supports extending RTMR3 for runtime measurements:

```rust
// Extend RTMR3 with event and payload
tdx_attest::extend_rtmr3("app-started", b"v1.0.0")?;
```

Events are logged to `/run/cc-eventlog/eventlog` for replay verification.

---

## Troubleshooting

### "unsupported TCB in pck extension" Error

```
thread '<unnamed>' panicked at program/src/main.rs:41:7:
called `Result::unwrap()` on an `Err` value: unsupported TCB in pck extension
```

**What's happening:**
1. Collaterals ARE fetched from the network (QPL check passes)
2. During SP1 zkVM execution, the circuit checks TCB levels
3. Phala's platform TCB level isn't in Automata's on-chain TCB info database
4. The circuit rejects the quote

**Solutions:**
1. Request Automata to add Phala's TCB levels to their on-chain database
2. Wait for Automata to update their PCCS with newer Intel TCB data
3. Use a different TDX platform with registered TCB levels

### ZK Proof Generation Fails with QE Identity Validation Error

```
assertion failed: validate_enclave_identityv2(&qeidentityv2, &signing_cert, current_time)
```

This occurs when the on-chain QE identity collaterals are stale.

**Solutions:**
1. Contact Automata to update on-chain PCCS data
2. Use a fresh PCCS with updated collaterals

---

## Sample Files

| File | Description |
|------|-------------|
| `phala_quote.hex` | Real TDX quote from Phala Cloud CVM |
| `attestation-app/` | Rust app for generating attestations |

---

## Next Steps

To make Phala TDX work end-to-end:
1. File issue with Automata: Request TCB levels for FMSPC `90c06f000000`
2. Or wait for Automata's PCCS to sync with latest Intel data
