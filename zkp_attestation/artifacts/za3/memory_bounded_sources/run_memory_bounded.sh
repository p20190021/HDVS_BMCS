#!/usr/bin/env bash
set -euo pipefail
source local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za1/env.sh
export Z3=/local-home/hdvs-bmcs-v4e-zkp-attestation/za3
export TMPDIR="$Z3/tmp-memory-bounded"
mkdir -p "$TMPDIR"
export PATH="$Z3/toolchains/go/bin:$PATH"
export GOPATH="$Z3/go-cache" GOCACHE="$Z3/go-build-cache" GOTOOLCHAIN=local GOMAXPROCS=4
export SP1_PROVER=cpu SP1_CIRCUIT_MODE=release SP1_GROTH16_CIRCUIT_PATH="$Z3/parameters"
unset SP1_DEV_MODE DEV_MODE SP1_SKIP_VERIFY SP1_MOCK SP1_DUMP NETWORK_PRIVATE_KEY NETWORK_API_KEY SP1_PRIVATE_KEY WITHOUT_VK_VERIFICATION
# Source-supported host controls only; original ELF/relation/VK/parameters are unchanged.
export TRACE_CHUNK_SLOTS=1 MINIMAL_TRACE_CHUNK_THRESHOLD=8388608
export SHARD_SIZE=262144 ELEMENT_THRESHOLD=33554432 HEIGHT_THRESHOLD=1048576
export MEMORY_LIMIT=8589934592
export RUST_LOG=info,sp1_prover::worker=debug
python3 - <<'PY'
import os,json,hashlib,datetime
from pathlib import Path
w=Path(os.environ['ZA_WIN']);a=w/'artifacts/za3';z=Path(os.environ['Z3'])
config=a/'recovery_configuration.json';assert not config.exists(),'Refuse to repeat recovery unchanged'
assert not (a/'prove_memory_bounded').exists()
p=json.loads((a/'production_parameters.json').read_text());c=json.loads((a/'check/metadata.json').read_text())
assert p['groth16_vk_exactly_matches_sdk_embedded'] and p['production'] and p['circuit_version']=='v6.1.0'
assert c['execution_matches_expected'] and c['program_vk']=='0x00643c7149cf335e7ec9d3f3301e69658a7f0ef2bc7546509c257ed8809f28e1'
for path,expected in [(z/'target/release/hdvs-za3-local-prover','c7c846e93f4eec7c27787cdc3514b8935158b73c1d85f66e19bfa1653657c34f'),(w/'artifacts/za1/native/attestation_1.input.prefix1.abi','2e35545ebe87494d6fc8f8bdf9f92913162457b5cf1463bb739a4e49a55325c6'),(w/'artifacts/za1/native/attestation_1.native.prefix1.journal.abi','d6f21bf05343cff1d3ea5f7043bd113d653a59ddda0ba810d258821a5b2ac5f1')]:
 assert hashlib.sha256(path.read_bytes()).hexdigest()==expected,path
config.write_text(json.dumps({'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'Resume authorization; first configuration hit private 32 GiB cgroup OOM. Changed host shard/trace/allocation controls, same binary and guest relation.','environment':{k:os.environ[k] for k in ['TRACE_CHUNK_SLOTS','MINIMAL_TRACE_CHUNK_THRESHOLD','SHARD_SIZE','ELEMENT_THRESHOLD','HEIGHT_THRESHOLD','MEMORY_LIMIT','SP1_PROVER','SP1_CIRCUIT_MODE','RAYON_NUM_THREADS','GOMAXPROCS','RUST_LOG']},'memory_budget_bytes':32*1024**3,'fit_claim':False,'binary_reused_without_rebuild':True},indent=2))
PY
python3 "$ZA_WIN/scripts/za3/monitor.py" prove_memory_bounded taskset -c 0-3 "$Z3/target/release/hdvs-za3-local-prover" prove \
 "$ZA_ROOT/upstream/automata-v6/crates/sp1-methods/elf/sp1-verifier.elf" \
 "$ZA_WIN/artifacts/za1/native/attestation_1.input.prefix1.abi" \
 "$ZA_WIN/artifacts/za1/native/attestation_1.native.prefix1.journal.abi" \
 "$ZA_WIN/artifacts/za3/prove_memory_bounded"
