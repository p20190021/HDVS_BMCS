# HDVS-BMCS

HDVS-BMCS is a sensing-data validation and accountability framework combining encrypted publisher reports, group key establishment, subscriber similarity validation, independently computed challenges, and task-end settlement. This repository provides the evaluated implementation, MOCV and TPV comparison architectures, experimental records, configurations, tests, and reproduction scripts.

**Repository:** [p20190021/HDVS_BMCS](https://github.com/p20190021/HDVS_BMCS) | **Release:** [v1.0.0](https://github.com/p20190021/HDVS_BMCS/releases/tag/v1.0.0)

- **Archived-record reproduction** regenerates datasets, figures and tables without running experiments.
- **Fresh execution** runs representative configurations or the complete ten-trial evaluation. New observations remain separate from archived statistics.

## Requirements

| Component | Versions and configuration |
|---|---|
| Archived processing | Python 3.12.7; NumPy 1.26.4, Matplotlib 3.9.2, OpenPyXL 3.1.5, Pillow 10.4.0; exact pins in `requirements.txt` |
| Application execution | Python 3.13.14; Brownie 1.21.0, Web3 6.11.0, eth-account 0.13.7, PyCryptodome 3.23.0; exact pins in `configurations/requirements-runtime.txt` |
| Local infrastructure | Node.js 22.22.2, Ganache 7.9.2, Solidity 0.8.30, Kubo 0.35.0 |
| Application compiler | Optimizer enabled, 200 runs, viaIR, Shanghai EVM target |

The exact processing and execution profiles use separate environments because NumPy 1.26.4 has no Python 3.13 wheel. Archived processing requires neither blockchain/IPFS services nor enclave hardware. Windows execution is verified; the complete Linux application campaign has not been execution-tested. Linux installation may require native build tools.

## Reproduce from archived records

Obtain release `v1.0.0`:

```bash
git clone --branch v1.0.0 https://github.com/p20190021/HDVS_BMCS.git
cd HDVS_BMCS
```

Create the processing environment on Windows PowerShell:

```powershell
py -3.12 -m venv .venv-figures
.venv-figures/Scripts/Activate.ps1
python -m pip install -r requirements.txt
```

On Linux, use `python3.12 -m venv .venv-figures`, activate it with `source .venv-figures/bin/activate`, and install the same requirements.

```bash
python reproduce.py fetch --repo p20190021/HDVS_BMCS
python reproduce.py figures
python reproduce.py verify
```

`fetch` obtains the three archives from release `v1.0.0` and verifies their sizes and SHA-256 digests against `data/assets.json`. For offline use, download the release assets into one directory and run `python reproduce.py fetch --asset-dir DIRECTORY`. Archives under `release_assets/` are found automatically. Set `HDVS_GITHUB_REPOSITORY=p20190021/HDVS_BMCS` to use this repository as the download default. No source or data-path edits are required.

`figures` reconstructs processed CSVs from raw records and generates the PDF/PNG figures and CSV/LaTeX tables. `verify` checks evidence objects, released source snapshots, numerical/classification results, table values and figure pixels against the supplied references. Individual research questions can be processed with `python reproduce.py rq1` through `rq4`.

Generated outputs appear under `results/publication_final/{Data,Figures,Tables}`; verification reports appear under `outputs/`. Processing takes minutes and temporarily expands approximately 2.4 GiB. The renderer is `results/publication_final/publication_figures_updated_shortfigures.py`.

## Repository structure and research questions

| Location | Contents |
|---|---|
| `src/`, `contracts/` | HDVS-BMCS actors, cryptography, validation and contracts |
| `experiments/` | Workloads, instrumentation and comparison implementations |
| `reproduction/`, `reproduce.py` | Data restoration, processing and execution entry points |
| `config/`, `configurations/` | Protocol/execution profiles and dependencies |
| `results/manifests/phase4_7/campaign_catalog.json` | Frozen workloads, seeds, measured trials and warmups |
| `data/` | Archive indexes, checksums and comparison references |
| `tests/`, `documentation/` | Tests, inventories, verification records and provenance |
| `attestation/`, `zkp_attestation/` | Nitro/SP1 inputs, proof/verifier artifacts and native tooling |

Restored attempt records share `results/formal/phase4_7-v0.9/` and identify their research question. Existing paths are part of the executable configuration and source provenance.

| RQ | Scope | Principal processing locations | Outputs |
|---|---|---|---|
| RQ1 | Numerical correctness and financial accountability | `experiments/readiness/`; independent Fraction oracle in `RQ1 experiments/scripts/reference.py` | E1/E2 and numerical/financial CSVs |
| RQ2 | GDH, evidence/authentication overhead and setup recovery | `experiments/readiness/diagnostics.py`; `reproduction/pipeline.py` | E3/E3d and setup/recovery/attestation tables |
| RQ3 | Primary validation efficiency and adjudication overhead | `scripts/extract_raw_rq3.py`; `results/formal/RQ3/figures/`; functionality-matched supplement | E4/E5 and feasibility/fee tables |
| RQ4 | Subscriber/data-utilization and epoch scalability | `scripts/extract_raw_rq4.py`; `results/formal/RQ4/figures/` | E6/E6a/E7 and operation/subscriber/epoch tables |

## Comparison architectures

| Architecture | Implementation and measurement boundary |
|---|---|
| HDVS-BMCS | Shared authoritative aggregate, concurrent subscriber consumption, mandatory independent epoch verification and authenticated correction. HDVS-M/A distinguish honest and incorrect claims. |
| MOCV | `experiments/baselines/mocv/`: actual on-chain Algorithm 1 using the evaluated individual-reference ABI. |
| TPV-V | `experiments/baselines/tpv/` and `TPVResult.sol`: enclave-primary validation with a compact terminal recorder. |
| TPV-D | `experiments/readiness/tpv*.py`, `TPVDelivery.sol` and QuaEva components: sequential HPKE/IPFS ingress and recipient-specific encrypted publication, registration and recovery. |
| Matched TPV fixture | `results/formal/RQ3/functionality_matched_gas_supplement/`: paired authentication/recorder measurements without Algorithm 1 execution. Normalized TPV gas is derived from HDVS claim gas plus an observed increment. |

MOCV and TPV-V use the compatible core, configuration and compiled artifacts under `archive/implementations/pre_phase4_6C/`. Substituting the current aggregate ABI would change these comparisons. See `documentation/implementation_versions.json` for source/version distinctions.

`config/public_profile.json` defines the functional protocol: frozen canonical cohorts, basis-point scores, exact threshold comparisons, final half-up rounding, independent group secrets and epoch-bound keys, challenge adjudication, and task-configured settlement/reputation rules. Invalid authoritative evidence triggers the whole-epoch zero-score fallback; it is distinct from incorrect sensing measurements. INVALID_INPUT and UNRESOLVED outcomes are accounted for separately.

## Fresh experimental execution

Create the application environment on Windows PowerShell:

```powershell
py -3.13 -m venv .venv-runtime
.venv-runtime/Scripts/Activate.ps1
python -m pip install -r configurations/requirements-runtime.txt
npm install
$env:HDVS_FIGURE_PYTHON = (Resolve-Path .venv-figures/Scripts/python.exe).Path
```

On Linux, use `python3.13`, activate `.venv-runtime/bin/activate`, and set `HDVS_FIGURE_PYTHON` to the processing environment's `bin/python`.

Install the infrastructure versions listed above. Put `node_modules/.bin`, `solc` and `ipfs` on PATH, or set `SOLC_BINARY`, `IPFS_BINARY` and optional `GANACHE_COMMAND_JSON` (a JSON launcher argument vector).

```bash
# Representative configurations and comparison architectures
python reproduce.py representative

# Smaller selection: one HDVS evidence configuration plus comparison checks
python reproduce.py representative --case RQ2.2-evidence-c0-HDVS-i0

# Complete ten-trial evaluation, including warmups and expected gas-cap failures
python reproduce.py full

# Resume an interrupted complete evaluation
python reproduce.py full --resume
```

`representative` compares actual receipt gas, transaction/calldata counts, validation, financial/reputation and accountability outcomes with archived configurations. It reuses successful fresh records and writes records, CSVs and plots under `outputs/representative/`. Timing equality is not required.

`full` executes the frozen configuration, matched supplement and processing under `outputs/fresh-workspace/`. Resuming preserves all attempts and rejects source/configuration mismatches. Historical hardware/batching references are identified as reused rather than fresh observations. `python reproduce.py rq3 --execute` executes one RQ with prerequisites. Full execution takes hours to days and requires multiple GB of working disk and sufficient RAM for concurrent actors.

The runner starts local services when absent and stops only services it owns. Ganache profiles use ports 18546/18547/18548 with block limits of 12M/30M/220M gas. Application-enforced transaction limits are 16,777,216 gas for the reference profile and 200M for extended characterization. The extended node uses a 20,000,000-wei local gas price and 64 excluded empty preparation blocks. Kubo API/gateway use ports 15001/15002 and an offline local repository. Existing services are neither reconfigured nor stopped.

## Datasets and verification records

Release `v1.0.0` supplies:

| Asset | Dataset |
|---|---|
| `HDVS_BMCS_evidence.zip` | Archived experiments, warmups, failed attempts, retries and source snapshots |
| `HDVS_BMCS_fresh_checks.zip` | Independent execution-check records, separate from archived statistics |
| `HDVS_BMCS_public_checks.zip` | Additional implementation verification records, also excluded from archived statistics |
| `SHA256SUMS` | Checksums of the three archives |

The indexes are `data/original/index.json`, `data/verification_fresh_index.json` and `data/public_checks_index.json`. Inspect saved execution checks with `python scripts/extract_fresh_checks.py` or `--collection public`; extracted records occupy separate output directories.

| Record | Purpose |
|---|---|
| `documentation/test_inventory.json` and `test_inventory_summary.json` | Cases, configurations, seeds, source versions, expected/recorded outcomes and record locations |
| `documentation/public_verification.json` | Consolidated reproduction and execution verification |
| `documentation/public_archived_verification.json` | Detailed dataset, figure and table comparisons |
| `documentation/correctness_and_failures.json` | Correctness checks and retained failure records |
| `documentation/fresh_verification/`, `public_fresh_verification/` | Execution-check results, CSV comparisons and gas explanations |
| `documentation/native_sdk_verification.json` | Retained-proof SDK verification |
| `documentation/redaction_ledger.json`, `implementation_versions.json` | Source-snapshot transformations and implementation provenance |

Measurements and public receipt/proof bytes are preserved; source-snapshot and metadata transformations are documented in the provenance records. Reference CSVs provide comparison values and column schemas, not numerical replacements for missing raw observations. Type-7 quantiles, the whole-cohort bootstrap policy and exact financial integers are retained. Failed or missing observations are not imputed. Actual per-attempt configurations take precedence over nominal labels. The inventory explicitly identifies the unavailable case `RQ1.3-evidence-c6-HDVS-i0`.

## Assumptions and measurement qualifications

- Similarity validation assumes majority honesty. Synthetic sensing inputs do not establish physical measurement truth. The evaluated subscriber path omits individual commitment rechecks, and the assurance interface creates additional publisher-specific signatures; timings are not adjusted for unmeasured refinements.
- The functional GDH profile carries an unproved security qualification. Functional tests do not establish a new cryptographic security claim. Durable nonce uniqueness does not support journal rollback/cloning or recovery by importing another participant's keys.
- The sensing adjudicator uses separate-process, in-memory emulation with simulated identities. It provides neither hardware-enforced confidentiality nor genuine application attestation. Lost enclave keys can produce UNRESOLVED outcomes.
- Single local Kubo/Ganache measurements do not establish Internet, distributed-storage or public-chain performance. Shanghai application cap enforcement is not native Fusaka/EIP-7825. TPV-V, TPV-D and derived normalized TPV gas have different measurement boundaries.
- Setup-recovery and GC-fault timing traces are distinct experiments. The recovery fixture uses its actual two-publisher/two-subscriber roster, overriding the nominal catalogue label. The signing diagnostic records 16.1355 ms; the displayed 16.135 ms differs from nearest-three-decimal rounding, 16.136 ms.
- Fee illustrations use declared hypothetical prices and rounded million-gas headers, not market observations or additional measured gas. Exact medians and assumptions are recorded in `documentation/fee_sensitivity.json` and `configurations/fee_sensitivity.json`.
- Pixel equality depends on fonts and rendering libraries. Supplied figures used Times New Roman; the renderer selects Liberation Serif before Times New Roman/STIXGeneral. Font files are not included, and PDF timestamps may differ.

## Nitro/SP1 verification

The genuine attestation experiment uses Automata commit `65c4a4233029ea3bbe16110a80731fcfd47cf300`, SP1 SDK/production circuits 6.1.0, Rust/Cargo 1.91.1, Go 1.24.0, Foundry 1.5.0 and Solidity 0.8.27. These requirements are separate from the application profile. Cargo locks, guest ELF, signed Nitro input, root certificate, verifier artifacts, proof and journal are pinned by checksums. SP1 v5 compatibility records are distinct from v6 results.

Install the native Linux prerequisites and official production parameters described in `zkp_attestation/artifacts/za3/production_parameters.json`. The parameter archive alone is approximately 6.2 GB and is not included.

```bash
export SP1_GROTH16_CIRCUIT_PATH="$PWD/tools/native/parameters"
bash attestation/reproduce_hardware.sh verify
bash attestation/reproduce_hardware.sh check
# Resource-intensive native CPU proof generation
bash attestation/reproduce_hardware.sh prove
```

`verify` SDK-verifies the preserved genuine proof. `check` executes the pinned guest on preserved input and checks its journal. `prove` additionally generates a real native proof. All modes use new output directories and reject mock/development verification. `python reproduce.py attestation` checks archived registration receipts only; it does not generate a proof.

Fresh attestation issuance requires Nitro Enclaves-capable EC2 Linux infrastructure and NSM evidence preparation. On-chain functional drivers under `zkp_attestation/scripts/za2`, `za3` and `za5` require a disposable Foundry/Anvil chain with ID 31338, port 18547, genesis timestamp 1723799509, and the runner's specified hardfork/profile. Use a fresh scratch copy with empty outputs; these drivers refuse to overwrite retained experiments. Application services use a different profile.

Retained-proof verification is not fresh proof generation or current-application attestation. Bounded 32-GiB wrapping attempts failed; a separately provisioned wrapping recovery succeeded. No continuous end-to-end proving timer or fresh-proof-in-32-GiB claim is established. Registration amortization is derived from a single historical receipt. Full Linux application execution and fresh genuine proof generation are not established by the archived verification records.

## Licensing

Consult the SPDX identifiers and third-party licence notices accompanying the source. No additional licence grant is specified for project code.
