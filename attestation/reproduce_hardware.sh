#!/usr/bin/env bash
# Execute the original pinned guest on preserved genuine Nitro evidence; no simulated prover.
set -euo pipefail
REPO_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
MODE=${1:-verify}
case "$MODE" in verify|check|prove) ;; *) echo 'Usage: bash attestation/reproduce_hardware.sh verify|check|prove [new-output-directory]' >&2; exit 2;; esac
: "${SP1_GROTH16_CIRCUIT_PATH:?Set this to the installed official v6.1.0 production parameter base; see README.md}"
test -d "$SP1_GROTH16_CIRCUIT_PATH/v6.1.0"
OUTPUT=${2:-"$REPO_ROOT/outputs/hardware-$MODE-$(date -u +%Y%m%dT%H%M%SZ)"}
test ! -e "$OUTPUT"
export SP1_PROVER=cpu SP1_CIRCUIT_MODE=release
export CARGO_TARGET_DIR="$REPO_ROOT/tools/native/target"
export GOMAXPROCS=${GOMAXPROCS:-8} RAYON_NUM_THREADS=${RAYON_NUM_THREADS:-8}
# Fail rather than silently accepting a development/mock/skip-verification environment.
for setting in SP1_DEV_MODE DEV_MODE SP1_SKIP_VERIFY SP1_MOCK; do
  if [[ -v "$setting" ]]; then echo "Unset $setting before genuine verification" >&2; exit 2; fi
done
cd "$REPO_ROOT"
sha256sum --check attestation/inputs/SHA256SUMS
if [[ "$MODE" == verify ]]; then
  cargo +1.91.1 build --locked --release --manifest-path zkp_attestation/experiments/za3/wrap-recovery/Cargo.toml
  MIRROR="$OUTPUT/artifacts/za3/wrap_recovered"
  mkdir -p "$MIRROR" "$OUTPUT/artifacts/za1/native"
  cp zkp_attestation/artifacts/za3/wrap_recovered/groth16.native.json "$MIRROR/"
  cp zkp_attestation/artifacts/za1/native/attestation_1.native.prefix1.journal.abi "$OUTPUT/artifacts/za1/native/"
  printf '%s\n' '{"operation":"SDK verification of preserved genuine proof","fresh_proof_generation":false}' > "$OUTPUT/scope.json"
  exec "$CARGO_TARGET_DIR/release/hdvs-za3-wrap-recovery" verify \
    "$SP1_GROTH16_CIRCUIT_PATH/v6.1.0" \
    "$REPO_ROOT/zkp_attestation/artifacts/za3/retained_wrapping_witness.json" \
    "$REPO_ROOT/attestation/inputs/sp1-verifier.elf" "$MIRROR"
fi
cargo +1.91.1 build --locked --release --manifest-path zkp_attestation/experiments/za3/local-prover/Cargo.toml
exec "$CARGO_TARGET_DIR/release/hdvs-za3-local-prover" "$MODE" \
  "$REPO_ROOT/attestation/inputs/sp1-verifier.elf" \
  "$REPO_ROOT/attestation/inputs/attestation.input.abi" \
  "$REPO_ROOT/zkp_attestation/artifacts/za3/wrap_recovered/journal.abi" "$OUTPUT"
