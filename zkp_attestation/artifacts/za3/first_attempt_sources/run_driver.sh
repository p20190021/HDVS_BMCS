#!/usr/bin/env bash
set -euo pipefail
source local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za1/env.sh
export Z3=/local-home/hdvs-bmcs-v4e-zkp-attestation/za3
export TMPDIR="$Z3/tmp"
mkdir -p "$TMPDIR"
export PATH="$Z3/toolchains/go/bin:$PATH"
export GOPATH="$Z3/go-cache" GOCACHE="$Z3/go-build-cache" GOTOOLCHAIN=local GOMAXPROCS=4
export SP1_PROVER=cpu SP1_CIRCUIT_MODE=release
export SP1_GROTH16_CIRCUIT_PATH="$Z3/parameters"
unset SP1_DEV_MODE DEV_MODE SP1_SKIP_VERIFY SP1_MOCK SP1_DUMP NETWORK_PRIVATE_KEY NETWORK_API_KEY SP1_PRIVATE_KEY
export RUST_LOG=info
export TRACE_CHUNK_SLOTS=1
python3 - <<'PY'
import os,hashlib
from pathlib import Path
r=Path(os.environ['ZA_WIN'])
for path,expected in [('artifacts/za1/native/attestation_1.input.prefix1.abi','2e35545ebe87494d6fc8f8bdf9f92913162457b5cf1463bb739a4e49a55325c6'),('artifacts/za1/native/attestation_1.native.prefix1.journal.abi','d6f21bf05343cff1d3ea5f7043bd113d653a59ddda0ba810d258821a5b2ac5f1')]:
 assert hashlib.sha256((r/path).read_bytes()).hexdigest()==expected,path
PY
mode=${1:?check or prove}
test "$mode" = check || test "$mode" = prove
if test "$mode" = prove; then
 test -f "$ZA_WIN/artifacts/za3/check/metadata.json"
 test -f "$ZA_WIN/artifacts/za3/production_parameters.json"
 python3 - <<'PY'
import json,os
from pathlib import Path
r=Path(os.environ['ZA_WIN'])/'artifacts/za3'
c=json.loads((r/'check/metadata.json').read_text());p=json.loads((r/'production_parameters.json').read_text())
assert c['execution_matches_expected'] and c['program_vk']=='0x00643c7149cf335e7ec9d3f3301e69658a7f0ef2bc7546509c257ed8809f28e1'
assert p['production'] and p['circuit_version']=='v6.1.0' and p['groth16_vk_exactly_matches_sdk_embedded']
assert p['archive_bytes']==p['expected_archive_bytes']
PY
fi
python3 "$ZA_WIN/scripts/za3/monitor.py" "$mode" taskset -c 0-3 "$Z3/target/release/hdvs-za3-local-prover" "$mode" \
 "$ZA_ROOT/upstream/automata-v6/crates/sp1-methods/elf/sp1-verifier.elf" \
 "$ZA_WIN/artifacts/za1/native/attestation_1.input.prefix1.abi" \
 "$ZA_WIN/artifacts/za1/native/attestation_1.native.prefix1.journal.abi" \
 "$ZA_WIN/artifacts/za3/$mode"
