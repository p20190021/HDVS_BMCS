# HDVS-BMCS research artifact

HDVS-BMCS combines shared encrypted sensing evidence, group key establishment, subscriber similarity validation, independently computed challenges and task-end accountability. This repository contains the evaluated application, MOCV/TPV comparisons, executable tests, frozen configurations and seeds, and the processing pipeline for the archived experiments.

**Status: PASS_WITH_CONDITIONS.** Archived reproduction and representative execution are verified. No complete ten-trial campaign was rerun for release preparation. No new source-code licence is selected; existing SPDX identifiers and third-party notices are preserved. No additional rights over original code are granted by this repository.

## Install and reproduce archived results

Figure processing requires Python 3.12.7 and the pinned dependencies; it needs no blockchain, IPFS daemon or enclave. Windows PowerShell, from this folder:

```powershell
py -3.12 -m venv .venv-figures
.venv-figures/Scripts/Activate.ps1
python -m pip install -r requirements.txt
python reproduce.py fetch --repo OWNER/HDVS_BMCS
python reproduce.py figures
python reproduce.py verify
```

Replace `OWNER/HDVS_BMCS` with the public repository name. Alternatively, download the three assets below and run `python reproduce.py fetch --asset-dir DIRECTORY`. `HDVS_GITHUB_REPOSITORY=OWNER/HDVS_BMCS` supplies an optional default. No source or data-path edits are needed. Downloads use ordinary HTTPS and existing proxy settings; exact sizes and SHA-256 digests in `data/assets.json` are checked before installation.

| Public release asset | Purpose | Installed path |
|---|---|---|
| `HDVS_BMCS_evidence.zip` | Archived experiments, warmups, failures, retries and source snapshots | `data/original/evidence.zip` |
| `HDVS_BMCS_fresh_checks.zip` | Preceding independent fresh checks, separate from archived statistics | `data/verification_fresh_checks.zip` |
| `HDVS_BMCS_public_checks.zip` | Four public-copy execution checks and their resolved failures | `data/public_checks.zip` |
| `SHA256SUMS` | Checksums of the three public archives | Release attachment |

Archives are release attachments, not git files. `fetch` automatically finds locally supplied archives under `release_assets/`. The complete ZIP is optional: the previous verified snapshot remains local, duplicates source plus these archives, and is excluded from the planned public release. Maintainers can refresh it explicitly with `python scripts/build_public_release.py --bundle`; the default command only updates manifests/checksums. Neither command publishes anything. `LOCAL_SHA256SUMS` covers the optional local ZIP and must not be uploaded.

`figures` restores checksummed records and regenerates 28 figure-input datasets, nine PDF/PNG figure pairs, and CSV/LaTeX tables. `verify` checks evidence objects and released source snapshots, numeric/classification equality, table values and PNG pixels against `data/reference/publication/`. Those references supply comparison values and column schemas, not substitutes for raw measurements. Reports and restored files are disposable caches. Remove `outputs/evidence_integrity.json` to repeat every object check, or `outputs/restoration.json` to force restoration.

On Linux use `python3.12 -m venv .venv-figures` and `source .venv-figures/bin/activate`. Windows execution was tested; full Linux application execution was not. Processing takes minutes and temporarily expands approximately 2.4 GiB. Fonts/platforms can change pixels: supplied renderings used Times New Roman, while the unchanged script selects Liberation Serif before Times New Roman/STIXGeneral. Font files are not redistributed; PDF timestamps can differ.

## Four research questions and folder organization

Existing internal paths are preserved because the runners, archived identities and source manifests depend on them. The common frozen catalogue is `results/manifests/phase4_7/campaign_catalog.json`; restored attempt records share `results/formal/phase4_7-v0.9/` and carry their RQ identity.

| RQ | Scope | Principal source/processing locations | Outputs |
|---|---|---|---|
| RQ1 | Numerical correctness and financial accountability | `experiments/readiness/`; independent Fraction oracle in `RQ1 experiments/scripts/reference.py` | E1/E2, numerical and financial CSVs |
| RQ2 | GDH, evidence/authentication overhead and setup recovery | `experiments/readiness/diagnostics.py`; recovery/attestation extraction in `reproduction/pipeline.py` | E3/E3d, setup, recovery and attestation tables |
| RQ3 | Primary validation efficiency and adjudication overhead | `scripts/extract_raw_rq3.py`; `results/formal/RQ3/figures/`; matched-gas fixture under `results/formal/RQ3/functionality_matched_gas_supplement/` | E4/E5 and feasibility/fee tables |
| RQ4 | Subscriber/data-utilization and epoch scalability | `scripts/extract_raw_rq4.py`; `results/formal/RQ4/figures/` | E6/E6a/E7 and operation/subscriber/epoch tables |

Generated data, figures and tables appear under `results/publication_final/{Data,Figures,Tables}` and are excluded from git. The compact renderer is `results/publication_final/publication_figures_updated_shortfigures.py`. Individual archived processing commands are `python reproduce.py rq1` through `rq4`, and `python reproduce.py attestation`. Type-7 quantiles, the retained whole-cohort bootstrap policy and exact financial integers are preserved; failed/missing observations are not imputed. No manual spreadsheet editing is required.

## Implementations

| Variant | Retained implementation | Measurement boundary |
|---|---|---|
| HDVS-BMCS | `src/`, `contracts/`, instrumented HDVS adapter | Shared authoritative aggregate, concurrent consumption, mandatory independent epoch verification and authenticated correction. HDVS-M/A distinguish honest/incorrect claims. |
| MOCV | `experiments/baselines/mocv/` plus historical compatible core | Actual on-chain Algorithm 1 with the evaluated individual-reference ABI. |
| TPV-V | `experiments/baselines/tpv/`, `TPVResult.sol`, historical compatible core | Actual enclave-primary validation and compact terminal recorder. |
| TPV-D | `experiments/readiness/tpv*.py`, `TPVDelivery.sol`, QuaEva components | Sequential HPKE/IPFS ingress and recipient-specific encrypted publication, registration and recovery. |
| Matched TPV fixture | RQ3 functionality-matched supplement | Paired authentication/recorder receipts; no Algorithm 1 benchmark. Normalized gas is derived from HDVS claim gas plus an observed increment. |
| Nitro/SP1 | `zkp_attestation/`, `attestation/` | Genuine historical proof/verifier/registration evidence, distinct from sensing-process emulation. |

`archive/implementations/pre_phase4_6C/` is the single required historical compatibility tree, not another default HDVS application. `legacy_entry.py` imports its `src/` for MOCV/TPV-V; its configuration, compiled contracts and original verifier artifacts are resolved relative to that tree. Its version-specific drivers/tests preserve historical fixture context. Replacing these paths with the current aggregate ABI would change the evaluated comparisons. `archive/source_changes/` retains evaluated reference and test-fixture records; the raw per-trial source snapshots remain in the evidence archive. No directories were restructured. `documentation/implementation_versions.json` records the source/version distinctions.

`config/public_profile.json` describes the functional protocol: frozen canonical cohorts, basis-point scores, exact threshold comparisons and final half-up rounding; whole-epoch zero-score fallback for invalid authoritative evidence; independent group secrets and epoch-bound keys; first eligible post-claim challenge; separate INVALID_INPUT/UNRESOLVED outcomes; immutable task-configured tariffs/incentives and task-end settlement/reputation. Incorrect sensing measurements are distinct from invalid evidence. Experimental monetary configurations are not universal policy recommendations.

## Fresh application execution

Use a separate Python 3.13.14 runtime profile because the exact figure NumPy generation has no Python 3.13 wheel:

```powershell
py -3.13 -m venv .venv-runtime
.venv-runtime/Scripts/Activate.ps1
python -m pip install -r configurations/requirements-runtime.txt
npm install
$env:HDVS_FIGURE_PYTHON = (Resolve-Path .venv-figures/Scripts/python.exe).Path
python reproduce.py representative
# Optional complete ten-trial evaluation:
python reproduce.py full
python reproduce.py full --resume
```

Pinned runtime: Brownie 1.21.0, Web3 6.11.0, eth-account 0.13.7, PyCryptodome 3.23.0; Node.js 22.22.2, Ganache 7.9.2, Solidity 0.8.30 and Kubo 0.35.0. Figure pins include NumPy 1.26.4, Matplotlib 3.9.2, OpenPyXL 3.1.5 and Pillow 10.4.0. Exact dependency files are retained. On Linux use Python 3.13 and `bin/python`; native extensions may require build tools.

Put `node_modules/.bin`, `solc` and `ipfs` on PATH, or set `SOLC_BINARY`, `IPFS_BINARY` and optional `GANACHE_COMMAND_JSON` (JSON launcher argument vector). On Linux set `HDVS_FIGURE_PYTHON` to the figure environment's `bin/python`. Existing research environments are not modified.

The runner starts private local services if absent and stops only services it owns. Ganache uses ports 18546/12M block limit, 18547/30M block limit with an application-enforced 16,777,216 transaction cap, and 18548/220M block limit with a 200M transaction allowance. Compiler settings are optimizer 200/viaIR/Shanghai. The extended node uses a 20,000,000-wei local gas price and 64 excluded empty preparation blocks. Kubo API/gateway use 15001/15002 and an offline repository under ignored `tools/`. Existing services are neither reconfigured nor stopped.

`representative` verifies selected recovery, financial, setup/evidence, misconduct, scalability and comparison configurations, reusing successful fresh records. For a smaller check use `python reproduce.py representative --case RQ2.2-evidence-c0-HDVS-i0`; repeat `--case` for other supported representative IDs. It compares actual receipt gas, transaction/calldata counts, validation, financial/reputation and accountability outcomes. Timing equality is not required. Records/CSV/plots remain under `outputs/representative/`, separate from archived statistics.

`full` executes the frozen ten-trial configuration, warmups, expected gas-cap failures, matched supplement and processing in `outputs/fresh-workspace/`. `--resume` preserves attempts and completed logical trials and rejects source/configuration mismatches. Historical hardware/batching references are explicitly reused, not relabelled as fresh observations. `python reproduce.py rq3 --execute` executes one RQ with prerequisites; `smoke` is a broader developmental check. The supported campaign entry point is `reproduce.py`; the optional source freeze is `python -m experiments.readiness.freeze`. Full execution takes hours to days and requires multiple GB of working disk and RAM for concurrent actors.

## Inventory, provenance and verification

- `documentation/test_inventory.json` and its summary retain all 2,256 formal attempt identities, the separate setup-fault identity, 1,414 preceding fresh attempts, four public-copy attempts, supporting records, executable tests and 28 hardware functional subcases: 4,339 entries in total. Configurations, seeds, source versions, expected/recorded outcomes and record locations are identified. An explicitly unavailable catalogue case, `RQ1.3-evidence-c6-HDVS-i0`, has no executed record and is not called a pass.
- The archived evidence has 20,716 logical paths. Selected measured successes are RQ1 1,417; RQ2 120; RQ3 373; RQ4 250. All 20 failed attempts, including failed warmups/retries, remain retained. Five constrained RQ3 failures and ten one-epoch MOCV RQ4 failures are not successful samples. Actual per-attempt configurations take precedence over nominal labels.
- `data/original/index.json`, `data/verification_fresh_index.json` and `data/public_checks_index.json` resolve SHA-256-addressed archive objects. Inspect retained fresh data with `python scripts/extract_fresh_checks.py`, or `--collection public`, into separate ignored output directories.
- `documentation/public_verification.json` is the consolidated verification summary, including source isolation and the clean extracted-bundle check. `public_archived_verification.json` supplies detailed dataset/figure/table comparisons; `correctness_and_failures.json` retains detailed failure records. The two fresh-verification folders retain distinct preceding/public check results, CSV comparisons and gas explanations. Native SDK verification, immutable proof-byte checks, source preservation, implementation versions and redaction/source-change provenance serve separate purposes.

The clean bundle independently regenerated all 28 datasets, nine pixel-identical PNGs and five numerically matching original tables while both working source trees were inaccessible and generated outputs initially absent. Four tables were byte-identical; a setup-table footnote distinguishes recovery from a separate honest-setup example. The audit checked 5,160 numerical publisher rows, three financial audits with zero conservation error, and 40 accepted claims/independent verifications including 30 incorrect claims. Preceding fresh verification covered 11 configurations/203 selector rows; public-copy verification covered four configurations/56 rows. Counts, calldata sizes, applicable validation and accountability outcomes agree, with zero unexplained gas delta after intrinsic-byte and decoded signature-path accounting. Receipt values were not adjusted. The earlier broad fresh attempt's 1,401 successes and launcher failure remain retained; the full campaign was not restarted.

The evidence is an explicit safe release copy: internal documents and personal paths were removed or neutralized; measurements, receipts, public signatures/proofs, addresses and seeds were preserved. `documentation/redaction_ledger.json` maps original/released hashes and source snapshots. Sanitization does not retroactively authenticate a changed historical transcript. The pinned guest ELF retains documented generic Rust/guest build metadata because changing its bytes changes its proof-bound identity; it contains no personal user path. `content_audit.json` records the recursive source/archive audit. Original implementation, experiments and the previously verified reproducibility folder remain unchanged. The six restored historical hardware drivers have separate original/released source provenance. No private keys, live nonce journals, caches or installed dependencies are release payload.

## Qualifications

- Similarity assumes majority honesty and synthetic sensing inputs; it does not prove physical truth. The measured subscriber path omits individual commitment rechecks, and the assurance interface creates additional publisher-specific signatures. No timing is adjusted for unmeasured refinements.
- The GDH profile retains its unproved security qualification. Functional tests establish no new security claim. Durable nonce uniqueness does not support journal rollback/cloning or recovery by importing another participant's keys.
- The sensing adjudicator is separate-process, in-memory emulation with simulated identities, not hardware-enforced confidentiality or genuine application attestation. Lost keys may yield UNRESOLVED outcomes.
- Single local Kubo/Ganache measurements do not establish distributed-storage, Internet or public-chain performance. Shanghai application cap enforcement is not native Fusaka/EIP-7825. Normalized TPV gas is derived, not a measured complete TPV execution.
- The recovery fixture's actual 2-publisher/2-subscriber configuration overrides the old nominal catalogue label. Its rejected/dispute/fresh gas totals are 3,693,899 / 940,579 / 2,115,660; fresh setup adds no deposits. Separate GC-fault timing is not pooled with recovery: raw signing time is 16.1355 ms; the reported 16.135 differs from nearest-three-decimal 16.136.
- Fee illustrations use declared hypothetical prices and rounded million-gas headers. At 30 gwei/EUR3000 per ETH, 13.428M gas yields EUR1,209 versus EUR1,208 from exact 13,427,582 gas. Raw medians and assumptions are retained.
- The full Linux application campaign and fresh genuine hardware proof generation were not repeated. The one unavailable catalogue case and hardware/resource qualifications remain explicit.

## Genuine Nitro/SP1 operations

The historical experiment uses Automata commit `65c4a4233029ea3bbe16110a80731fcfd47cf300`, SP1 SDK/production circuits 6.1.0, Rust/Cargo 1.91.1, Go 1.24.0, Foundry 1.5.0 and Solidity 0.8.27 (separate from application Solidity 0.8.30). Cargo locks, guest ELF, signed Nitro input, official root certificate, verifier artifacts, proof and journal are retained with checksums. Historical v5 compatibility results remain distinct from v6.

Install pinned native Linux prerequisites and official production parameters described in `zkp_attestation/artifacts/za3/production_parameters.json`; the parameter archive alone is about 6.2 GB and is not bundled.

```bash
export SP1_GROTH16_CIRCUIT_PATH="$PWD/tools/native/parameters"
bash attestation/reproduce_hardware.sh verify
bash attestation/reproduce_hardware.sh check
# Expensive real native CPU proof; separately provision sufficient resources:
bash attestation/reproduce_hardware.sh prove
```

`verify` SDK-verifies the preserved genuine proof; `check` executes the pinned guest on preserved input and checks the journal; `prove` additionally uses the real native prover. Outputs are new directories, and mock/development verification is rejected. Fresh evidence issuance requires Nitro Enclaves-capable EC2 Linux infrastructure and NSM preparation. Historical on-chain drivers under `zkp_attestation/scripts/za2`, `za3` and `za5` require a disposable Foundry/Anvil chain with ID 31338, port 18547 and genesis timestamp 1723799509, plus the runner's recorded hardfork/profile. Use a fresh scratch copy with empty outputs; they refuse to overwrite retained experiments. Application services have a different profile.

Actual retained-proof SDK re-verification passed in 0.376141903 s; the historical 0.381631934 s remains unchanged. This is not new proof generation or current-application attestation. Original bounded 32-GiB wrapping attempts failed and a separate wrapping recovery succeeded; no continuous end-to-end proving timer or fresh-proof-in-32-GiB claim is established. Proof/journal sizes are 356/1152 bytes. The 591,842-gas historical registration is one receipt; K=1/5/10/20 amortization is derived.

## Upload only after approval

Nothing has been uploaded. After approval, run the following PowerShell commands from this folder; replace `OWNER`. Git and authenticated GitHub CLI are required. No licence flag is selected.

```powershell
python scripts/build_public_release.py
git init -b main
git add .
git status --short
git commit -m "Release HDVS-BMCS reproducible research artifact"
gh repo create OWNER/HDVS_BMCS --public --source . --remote origin --push
git tag v1.0.0
git push origin v1.0.0
gh release create v1.0.0 release_assets/HDVS_BMCS_evidence.zip release_assets/HDVS_BMCS_fresh_checks.zip release_assets/HDVS_BMCS_public_checks.zip release_assets/SHA256SUMS --verify-tag --title "HDVS-BMCS v1.0.0" --notes "Verified research artifact; see README for reproduction commands and qualifications."
```

If an empty remote already exists, replace `gh repo create` with `git remote add origin https://github.com/OWNER/HDVS_BMCS.git` and `git push -u origin main`. Review `git status`: no `release_assets/`, `local_only/`, restored data, environments or caches should be staged. Do not upload the optional complete ZIP, `LOCAL_SHA256SUMS` or `release_summary.json`. `documentation/public_source_manifest.json` lists the intended source files; `repository_size.json` records sizes. Existing third-party documentation/notices are retained alongside this single project README.
