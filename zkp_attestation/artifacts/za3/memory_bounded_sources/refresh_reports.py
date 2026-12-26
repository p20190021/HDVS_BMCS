"""Refresh ZA3 reports from retained evidence; never launches execution."""
from pathlib import Path
import json, datetime, re
R=Path(__file__).resolve().parents[2]; A=R/'artifacts/za3';O=R/'results/za3';L=R/'logs/za3';D=R/'docs'
def load(p,default=None):
    if not p.exists():return default
    return json.loads(p.read_text(encoding='utf8'))
def write(name,text):(D/name).write_text(text.strip()+'\n',encoding='utf8')
def jsave(name,value):(O/name).write_text(json.dumps(value,indent=2),encoding='utf8')
def pretty(x):return 'unavailable / not completed' if x is None else str(x)
def gib(x):return 'unavailable' if x is None else f'{int(x)/1024**3:.3f} GiB'
initial=load(O/'attempts/initial/resource_results.json',{})
params=load(A/'production_parameters.json',{})
check=load(A/'check/metadata.json',{})
meta=load(A/'prove_memory_bounded/metadata.json',{})
summary=load(L/'prove_memory_bounded.summary.json')
verified=load(O/'verification_results.json',{})
security=load(O/'security_test_results.json',{})
pres=load(O/'preservation_check.json',{})
proof=bool(meta.get('proof_generated') and meta.get('sdk_verified'))
onchain=bool(verified.get('sp1_verified') and verified.get('nitro_result')==0 and verified.get('final_positive_control'))
status='PASS' if proof and onchain and pres.get('pass') else ('BLOCKED' if summary and summary['exit_code']!=0 else 'IN_PROGRESS')
rows=[]
if (L/'prove_memory_bounded.resources.jsonl').exists():
    for line in (L/'prove_memory_bounded.resources.jsonl').read_text().splitlines():
        try:rows.append(json.loads(line))
        except json.JSONDecodeError:pass
peak=max((r['tree_rss_sum_bytes'] for r in rows),default=0)
elapsed=summary['elapsed_seconds'] if summary else (rows[-1]['elapsed_seconds'] if rows else None)
resources={'attempt':'memory_bounded_recovery','terminal':summary is not None,'summary':summary,'last_observed_elapsed_seconds':elapsed,'peak_sampled_tree_rss_sum_bytes':peak,'minimum_sampled_host_available_bytes':min((r['host']['available_physical'] for r in rows),default=None),'minimum_sampled_wsl_available_bytes':min((r['wsl_available_bytes'] for r in rows),default=None),'maximum_sampled_swap_used_bytes':max((r['swap_used_bytes'] for r in rows),default=None),'note':'Interim observations until terminal=true. Kernel cgroup peak includes charged file cache; RSS sum may double-count shared mappings. Host/WSL observations include other system activity.'}
jsave('recovery_resource_results.json',resources)
jsave('summary.json',{'status':status,'updated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'initial_attempt':'32 GiB cgroup OOM; retained under attempts/initial and logs/za3/prove.*','recovery_terminal':summary is not None,'recovery_exit_code':summary['exit_code'] if summary else None,'proof_generated':proof,'sdk_verified':meta.get('sdk_verified',False),'onchain_verified':onchain,'preservation_pass':pres.get('pass'),'current_artifact_directory':'artifacts/za3/prove_memory_bounded','next_operation':'Monitor active recovery; no duplicate job' if summary is None else ('Continue original v6 on-chain verification if SDK verified' if proof and not onchain else 'Consolidate terminal outcome and preservation')})
outcome=('Genuine Groth16 proof generated and SDK-verified.' if proof else ('Recovery process terminated without an SDK-verified EVM proof.' if summary else 'Changed memory-bounded recovery is running. No completed proof is claimed.'))
boundary='The historical sample does not authenticate our Algorithm 1 deployment, fresh hardware state, Ethereum key interoperability or private-key custody. The new ZA4 architecture decision is documentation only; ZA3 keeps the original guest and two-contract verifier route.'
write('ZA3_EXECUTION_REPORT.md',f'''# ZA3 execution report

**{status}.** {outcome} Read ZA3_PROGRESS_CHECKPOINT.md for active process/session information and the exact next operation. Accepted ZA2 remains PASS.

## Recovered state and continued execution

The private native ZA3 environment is `/local-home/hdvs-bmcs-v4e-zkp-attestation/za3`. The original ZA1 environment and accepted ZA0–ZA2 artifacts are retained. Initial preservation checked 220 HDVS baseline files and 243 retained files; resume_integrity.json reconfirmed them after the resume instruction.

Source/feature review, private Go installation, module acquisition, native linkage, production parameter acquisition and CPU execution checks completed. The original candidate was not mistaken for a new proof. The first genuine proving request reached the private 32 GiB cgroup cap and was killed (exit -9, one cgroup OOM kill); no completed or recoverable intermediate proof was found. Its raw logs and derived results remain intact.

Under the resume authorization, a changed host profile reuses the exact linked driver, original ELF/input and production parameters. Supported trace/shard/allocation controls are recorded in artifacts/za3/recovery_configuration.json. The total cap remains 32 GiB with unchanged headroom gates. CPU affinity began at four logical CPUs and later expanded to eight within the approved range, without restart; recovery_cpu_affinity_change.json records the epoch. Rayon/Go remain four. Full parameter streaming hashes were rechecked without downloading or extracting again. Native SDK execution within this profile again produced the exact expected journal and program identity before requesting proving.

## Native environment and production compatibility

Private Go 1.24.0; existing Rust/Cargo 1.91.1, GCC 13.3.0, Clang/libclang 18.1.3; SP1 SDK exactly 6.1.0 with native-gnark and blocking, default features disabled. The SDK network feature is absent from the retained feature tree. The unchanged Go module replaces nominal Gnark v0.14.0 with p4u commit cd7874155e26; gnark-crypto is pinned to 022ec58e8c19. Go module verification passed.

The debug-tag review covers real Groth16 Prove/Verify and the real prover's commitment-placeholder override; it does not assume all debug branches are harmless merely from their name. See ZA3_NATIVE_REVIEW.md and source logs. No mock, development setup, verification bypass, external prover, Docker, GPU installation or shared resource reconfiguration was used.

The official circuit v6.1.0 archive is {params.get('archive_bytes')} bytes, extracted member total {params.get('extracted_member_bytes')} bytes. Archive SHA-256: `{params.get('archive_sha256')}`. No published SHA-256 was located; provenance and independently computed hashes are explicit. The extracted Groth16 VK exactly matches SDK-embedded bytes and selector 4388a21c.

## Driver and results

Driver source: experiments/za3/local-prover; original ELF SHA-256 `{check.get('elf_sha256')}`; program VK `{check.get('program_vk')}`. Exact input encoding is the retained VerifierInput ABI supplied through SP1Stdin.write_vec. Guest signature/certificate checks and historical policy remain unchanged.

Recovery monitored elapsed: {pretty(elapsed)} seconds; sampled RSS peak so far: {gib(peak)}. These are final only when the terminal summary exists. Completed proving time: {pretty(meta.get('proving_seconds_combined'))}; SDK verification: {pretty(meta.get('sdk_verified'))}. SDK/SP1/Nitro results remain distinct. Gas and security reports label missing experiments explicitly.

## Recorded corrections and limitations

The initial host manifest omitted the SDK blocking feature; the corrected build succeeded, and failure logs remain. A Windows atomic-replace sharing error stopped the first download despite ample memory; immutable host snapshots fixed it, and HTTP Range/If-Range resumed the retained archive. The execution-check binary exited 0; its shell later reported a stray token after its script was edited while running. That incident is retained, and active launchers are now left unchanged. Cross-platform Linux Git diagnostics showed CRLF differences in Windows checkouts; native Windows Git status checks are clean, rather than treating those diagnostics as source modifications.

{boundary}
''')
write('ZA3_PROVING_RESULTS.md',f'''# ZA3 proving results

**{status}.** {outcome}

| Measurement | First attempt | Changed recovery |
|---|---:|---:|
| Monitored command elapsed, seconds | 149.520916 | {pretty(elapsed)} |
| Guest setup, seconds | 74.333413485 | {pretty(meta.get('setup_seconds'))} |
| Execution-only, seconds | 3.983447017 | {pretty(meta.get('execution_seconds'))} |
| Completed combined proof generation, seconds | unavailable: killed | {pretty(meta.get('proving_seconds_combined'))} |
| SDK proof verification, seconds | not executed | {pretty(meta.get('sdk_verification_seconds'))} |
| Sampled RSS peak | {gib(initial.get('peak_sampled_tree_rss_sum_bytes'))} | {gib(peak)} |
| Kernel cgroup peak | 32 GiB; OOM kill | {gib(int(summary['memory.max_usage_in_bytes'])) if summary and 'memory.max_usage_in_bytes' in summary else 'pending terminal summary'} |
| Maximum sampled swap | 0 | {pretty(resources['maximum_sampled_swap_used_bytes'])} bytes |
| EVM proof bytes | no proof | {pretty(meta.get('proof_bytes'))} |
| Execution journal bytes | 1,152 | {pretty(meta.get('journal_bytes'))} |

No successful generation time or stage result is inferred from execution-only timing. The first command's remaining approximately 71.20 seconds after setup/execution includes monitoring/IO overhead and ended in failure; it is not a successful generation time. Separate core/compression/wrapping durations are unavailable unless explicit stage boundaries in the actual logs support them. Asynchronous stage durations must not be added blindly.

The first attempt sampled the observed process group; the kernel cgroup covered inherited descendants. Recovery monitoring additionally enumerates cgroup members and recursive descendants. RSS can count shared pages twice; kernel charge can include file cache. Host/WSL memory is a system observation, not exclusive attribution to the proof job. Raw CPU counters, memory/headroom, swap, disk and elapsed samples are retained. The resumed parameter integrity scan ran at low priority during initialization/early proving, so this is not an isolated performance benchmark.

Current minimum sampled host available: {gib(resources['minimum_sampled_host_available_bytes'])}; WSL available: {gib(resources['minimum_sampled_wsl_available_bytes'])}. Gates remain 32 GiB total, 8 GiB WSL / 20 GiB host headroom, 100 GiB disk and one proof job. CPU affinity changed from four to eight logical CPUs within the approved range; Rayon/Go remain four. Record that epoch rather than describing a fixed-CPU benchmark. Native dependency/parameter installation timing is separate from proving.

Original journal SHA-256 is `{check.get('journal_sha256')}`. Its decoded key is 139 bytes. Execution equality is established; v6 ZKP authentication is claimed only if the generated proof passes genuine verification.
''')
txs=load(O/'transaction_results.json',[])
gases={x['label']:x for x in txs}
gas_rows=[('SP1 deployment',1377903,'deploy_SP1Verifier'),('Nitro deployment',2895291,'deploy_NitroEnclaveVerifier'),('AWS root initialization',46159,'configure_root'),('Succinct configuration',248714,'configure_Succinct2'),('SP1 verification',236364,'original_sp1'),('Nitro cold cache',361854,'nitro_cold'),('Nitro populated cache',282254,'nitro_warm')]
table='\n'.join(f"| {label} | {old:,} | {gases[key]['gas_used'] if key in gases else 'not measured'} |" for label,old,key in gas_rows)
write('ZA3_GAS_RESULTS.md',f'''# ZA3 gas results and ZA2 comparison

ZA3 transactions recorded: **{len(txs)}**. Missing values below mean not measured, never zero or an estimate. Deployment is gated on a genuinely generated and SDK-verified v6 proof.

| Operation | Accepted ZA2 v5 receipt gas | ZA3 v6 receipt gas |
|---|---:|---:|
{table}

ZA2 used SDK 5.2.3 / circuit v5.0.0 with an existing upstream 260-byte proof, 1,152-byte journal and 139-byte key. Its local generation time/RAM are unavailable. ZA3 uses SDK/circuit 6.1.0, original v6 guest identity and locally generated proof only if available. Actual exported ZA3 proof size: {pretty(meta.get('proof_bytes'))}; execution journal: 1,152 bytes. Do not assume v5/v6 proof encodings have equal sizes.

When executed, the chain procedure uses original retained v6 artifacts, source pin 65c4a4233029ea3bbe16110a80731fcfd47cf300, Prague, solc 0.8.27/optimizer 200, chain 31338, port 18547 and historical initial timestamp 1723799509. It compares runtime bytecode and selector/version, sets Succinct enum 2, original root and v6 program IDs, checks empty/populated persistent certificate state, and records exact receipts/calldata/traces.

Receipt gas is total transaction gas. Root call-trace gas is not assumed to be isolated execution gas, and no fixed overhead is subtracted. Cache persistence is distinct from ordinary transaction access warming. Any measured v5/v6 differences must account for proof format, public inputs, calldata and state; they cannot all be attributed to version alone. The future ZA4 compact-output architecture is not implemented or benchmarked here.
''')
cases=security if isinstance(security,list) else security.get('cases',[])
table='\n'.join(f"| {x['name']} | {x['target']} | {x['error']} | {x['gas_used']} |" for x in cases) or '| not executed | — | requires verified new v6 proof | — |'
write('ZA3_SECURITY_RESULTS.md',f'''# ZA3 limited public-key binding confirmation

Original newly generated v6 proof verified locally: **{proof}**. On-chain positive/final controls: **{onchain}**. Negative transactions recorded: **{len(cases)}**.

| Mutation | Target | Actual outcome | Receipt gas |
|---|---|---|---:|
{table}

Tests require a successful original v6 positive control. The prepared chain script changes one key bit or replaces the key with an independent same-length controlled public-key representation, retaining the original proof and VK and all unrelated decoded fields. It validates canonical ABI and saves field comparisons, offsets, hashes, raw calls, receipts and traces. It requires source-defined ProofInvalid rather than counting ABI, selector, policy or gas failures. A final untouched positive control is required.

Accepted ZA2 v5 tests remain independent historical evidence; they are not relabeled as tests of a newly generated v6 proof. No additional proofs are generated for mutations. {boundary}
''')
write('ZA3_REPRODUCTION_GUIDE.md',r'''# ZA3 reproduction and recovery guide

Use the retained source, lockfiles and private installation. Do not rerun installers or overwrite accepted output directories merely to reproduce an accepted operation. Commands describe the actual environment at its recorded paths; a clean reproduction requires a fresh isolated workspace/distro at these paths, or consistently adapted root constants and fresh output paths. The existing checkpoint is authoritative for resuming this run.

## Retained implementation and dependencies

Automata 65c4a4233029ea3bbe16110a80731fcfd47cf300; original committed guest ELF; SDK 6.1.0; Rust/Cargo 1.91.1; private Go 1.24.0; GCC/Clang/libclang already installed. Cargo.toml enables native-gnark and blocking with SDK defaults disabled. Retained Cargo.lock, Go module/checksum metadata, feature tree and native archive/binary hashes identify the actual build. No network prover or alternative backend is selected.

Initial scripts, each through `wsl -d C3BTCZKP -- bash local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za3/<name>`: inspect_native.sh, source_details.sh, prepare_native.sh, review_debug.sh, compatibility_details.sh, build_driver.sh. The actual corrected build used `build_driver.sh driver_build_corrected`; reproduction now adds --locked. Do not reinstall Go or rebuild when the retained binary/hash is valid.

The official parameter download is implemented in parameters.py, invoked through monitor.py. The actual first download stopped after a watcher failure; the completed invocation used label parameters_resumed and HTTP Range/If-Range. The complete archive, interrupted prefix and extracted production files remain native-side. check_parameters.sh compares the extracted VK to SDK embedded bytes. validate_retained_parameters.py rechecks full hashes without downloading. SP1_GROTH16_CIRCUIT_PATH is the private `za3/parameters` base, resolved by SDK to its v6.1.0 subdirectory. Never select development artifacts.

## Actual execution and changed recovery

From the Windows project root:

```powershell
.venv\Scripts\python.exe -B zkp_attestation\scripts\za3\host_watch.py
```

Keep one watcher in its own session; reuse it if fresh immutable host_samples exist. Original execution commands were run_driver.sh check and run_driver.sh prove. The first prove hit the private 32 GiB cap. Preserve its outputs; do not repeat its unchanged configuration.

The resume-authorized changed profile uses the existing binary:

```powershell
wsl -d C3BTCZKP -- bash local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za3/run_memory_bounded.sh
```

This launcher refuses existing recovery output/configuration. It sets source-supported smaller trace/shard/allocation controls, retains the same guest, key, input, CPU/native backend and release parameters, and rechecks exact journal/VK before proving. It initially runs on logical CPUs 0–3 with four Rayon/Go workers. The actual resumed job later used set_cpu_affinity_eight.py to expand only its private group's thread affinity to CPUs 0–7, within the approved range, without restart; the timestamp is recorded in recovery_cpu_affinity_change.json. Monitor.py enforces a private inherited cgroup cap and sampled headroom, including descendants/native FFI. Do not edit an active shell launcher, enlarge approved resource ceilings, start a duplicate job or assume proving can resume from arbitrary temporary files.

## Only after a genuine proof passes SDK verification

The following commands are prepared; consult reports/checkpoint for whether they actually executed:

```powershell
wsl -d C3BTCZKP -- bash local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za3/start_anvil.sh
.venv\Scripts\python.exe -B zkp_attestation\scripts\za3\verify_chain.py --authorized-za3 --proof-dir prove_memory_bounded
wsl -d C3BTCZKP -- bash local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za3/stop_anvil.sh
```

Start Anvil in its own session, only after checking port availability and proof metadata. The chain script deploys exact original v6 contracts, performs positive verification, cold/populated cache measurements, two key mutations against both paths and final positive controls. Negative journals are separate artifacts; no extra proof is generated. Stop only the recorded dedicated node. Finalize reports and preservation after stopping active work; preservation_final.py compares accepted HDVS/ZA2 hashes and creates the ZA3 artifact manifest. Keep the checkpoint current after every substantial completed operation. No ZA4 architecture work is executed by this guide.
''')
print(json.dumps({'status':status,'proof_generated_and_sdk_verified':proof,'onchain_verified':onchain,'recovery_terminal':summary is not None,'observed_elapsed_seconds':elapsed,'peak_sampled_rss_bytes':peak},indent=2))
checkpoint=D/'ZA3_PROGRESS_CHECKPOINT.md'
if checkpoint.exists():
    next_step=('Monitor the existing PID 362 / session 80524; do not launch a duplicate.' if summary is None else ('Check exported proof/hash and continue original v6 on-chain verification.' if proof and not onchain else ('Finalize preservation/reports and stop after ZA3; no automatic ZA4.' if proof and onchain else 'Inspect terminal reason and retained intermediates; do not repeat the failed profile unchanged.')))
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    heartbeat=f'''<!-- ZA3 LIVE CHECKPOINT -->
## Latest machine-observed checkpoint

Updated UTC: {stamp}. Phase status: **{status}**. Recovery terminal summary present: **{summary is not None}**. Latest monitored elapsed: {pretty(elapsed)} seconds; sampled RSS peak so far: {gib(peak)}. Genuine proof exported and SDK-verified: **{proof}**; original v6 on-chain/final controls complete: **{onchain}**.

Current outputs: artifacts/za3/prove_memory_bounded; resource/progress logs: logs/za3/prove_memory_bounded.*; actual profile/CPU epoch: recovery_configuration.json and recovery_cpu_affinity_change.json. The original failure and its derived results remain under logs/za3/prove.* and results/za3/attempts/initial. All successful dependency/parameter preparation is reused.

**Exact next operation:** {next_step}
<!-- END ZA3 LIVE CHECKPOINT -->'''
    text=checkpoint.read_text(encoding='utf8')
    if '<!-- ZA3 LIVE CHECKPOINT -->' in text:
        text=re.sub(r'<!-- ZA3 LIVE CHECKPOINT -->.*?<!-- END ZA3 LIVE CHECKPOINT -->',lambda _:heartbeat,text,count=1,flags=re.S)
    else:
        title,rest=text.split('\n',1);text=title+'\n\n'+heartbeat+'\n'+rest
    checkpoint.write_text(text,encoding='utf8')
