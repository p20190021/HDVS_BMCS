# TDX on Google Cloud

> **macOS users**: Run `./scripts/build-macos.sh` from the repository root first.

Generate Intel TDX attestation quotes on Google Cloud Platform and verify them on-chain.

## Current Status

| Step | Status | Notes |
|------|--------|-------|
| VM provisioning | ✅ Working | c3-standard VMs with TDX |
| Attestation generation | ✅ Working | Quote generated successfully |
| Collateral fetch | ✅ Working | All collaterals present on-chain |
| ZK proof generation | ✅ Working | SP1 Groth16 proof generated |
| On-chain verification | ✅ Working | TCB Status: UpToDate |

---

## Quick Start

```bash
# From zkp-tutorial root directory

# 1. Check collateral availability
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path modules/02-tdx-gcp/gcp_quote.hex \
  qpl check

# 2. Generate ZK proof (uses sample quote)
source .env
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path modules/02-tdx-gcp/gcp_quote.hex \
  zkvm sp1 prove \
  --sp1-private-key $SP1_PRIVATE_KEY \
  --proof-system groth16 \
  --output-path gcp_proof.json

# 3. Verify on-chain
./bin/automata-dcap \
  --network automata_testnet \
  verify zk \
  --artifact gcp_proof.json
```

---

## Full E2E Flow (Generate Your Own)

### Prerequisites

- GCP account with billing enabled
- gcloud CLI installed and configured
- Succinct Network account (for SP1 proving)

### Step 1: Create TDX VM

```bash
gcloud compute instances create tdx-attestation-vm \
    --machine-type=c3-standard-4 \
    --zone=us-central1-a \
    --image-family=ubuntu-2404-lts-amd64 \
    --image-project=ubuntu-os-cloud \
    --confidential-compute-type=TDX \
    --maintenance-policy=TERMINATE
```

Supported zones: `us-central1-{a,b,c}`, `europe-west4-{a,b}`, `asia-southeast1-{a,b,c}`

### Step 2: SSH and Verify TDX

```bash
gcloud compute ssh tdx-attestation-vm --zone=us-central1-a
```

On the VM:
```bash
# Verify TDX is enabled
dmesg | grep -i tdx
# Should show: "tdx: Guest detected"

# Check configfs-tsm interface
ls /sys/kernel/config/tsm/report/
# Should show: entry0 (or entry0, entry1, etc.)
```

### Step 3: Generate Attestation

**Option A: Python Script (No Dependencies)**

Copy the attestation script to the VM:
```bash
# On your local machine (from zkp-tutorial root)
gcloud compute scp modules/02-tdx-gcp/scripts/get_attestation.py tdx-attestation-vm:~ --zone=us-central1-a

# On the VM
sudo python3 get_attestation.py > quote.hex
```

**Option B: Rust Application**

```bash
# Install Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source ~/.cargo/env

# Copy and build the attestation app
cd attestation-app
cargo build --release

# Generate attestation
./target/release/tdx-gcp-attestation > quote.bin
xxd -p quote.bin | tr -d '\n' > quote.hex
```

### Step 4: Copy Quote Locally

```bash
gcloud compute scp tdx-attestation-vm:~/quote.hex ./gcp_quote.hex --zone=us-central1-a
```

### Step 5: Generate ZK Proof

```bash
source .env
./bin/automata-dcap \
  --network automata_testnet \
  --quote-path gcp_quote.hex \
  zkvm sp1 prove \
  --sp1-private-key $SP1_PRIVATE_KEY \
  --proof-system groth16 \
  --output-path gcp_proof.json
```

### Step 6: Verify On-Chain

```bash
./bin/automata-dcap \
  --network automata_testnet \
  verify zk \
  --artifact gcp_proof.json
```

### Step 7: Clean Up

```bash
gcloud compute instances delete tdx-attestation-vm --zone=us-central1-a
```

---

## Sample Files

| File | Description |
|------|-------------|
| `gcp_quote.hex` | Real TDX quote from GCP c3-standard-4 VM |
| `gcp_proof.json` | Verified SP1 Groth16 proof |
| `scripts/get_attestation.py` | Python script for attestation generation |
| `attestation-app/` | Rust app using Automata's TDX SDK |

---

## Technical Details

### Quote Format

GCP generates TDX Quote v4 with the following characteristics:
- **FMSPC**: `00806f050000` (Intel platform identifier)
- **Quote Size**: ~8000 bytes
- **TCB Status**: UpToDate (0x00)

### configfs-tsm Interface

Ubuntu 24.04 (kernel 6.14+) uses the configfs-tsm interface for TDX:
```
/sys/kernel/config/tsm/report/entry0/
├── inblob      # Write 64-byte report data here
├── generation  # Read to trigger quote generation
├── outblob     # Read the generated quote
└── provider    # Shows "tdx_guest"
```

---

## Limitations

- **RTMR Extension**: Not available on GCP (blocked by kernel)
- **Event Logging**: Not available (no runtime measurement support)
- For runtime measurements, consider using vTPM + IMA instead

---

## Troubleshooting

### Quote Generation Fails

```bash
# Verify TDX device exists
ls -la /sys/kernel/config/tsm/report/

# Check kernel messages
dmesg | tail -20
```

### "QE Identity Validation" Error

If ZK proof generation fails with QE identity validation errors, the on-chain collaterals may be stale. Contact Automata to update the PCCS.

### "No Module Named fcntl"

The Python script requires Linux. It won't work on Windows/macOS.
