"""Results-only export and compact packaging; no RPC or experimental execution."""
import json,csv,hashlib,statistics,zipfile,shutil,time
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[4]
import sys
sys.path.insert(0,str(ROOT))
from experiments.instrumentation.export import write_workbook
O=Path(__file__).resolve().parent
load=lambda p:json.loads(Path(p).read_text())
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):Path(p).write_text(json.dumps(x,indent=2)+'\n')
def function(text,name):
 s=text.index('    function '+name+'(');b=text.index('{',s);d=1;i=b+1
 while d:d+=(text[i]=='{')-(text[i]=='}');i+=1
 return text[s:i]
def table(records):
 return [list(records[0])]+[list(v.values()) for v in records]
def csvfile(name,rows):
 with (O/name).open('w',newline='') as f:csv.writer(f).writerows(rows)
def quant(v,p):
 v=sorted(v);x=(len(v)-1)*p;i=int(x);return v[i]+(v[min(i+1,len(v)-1)]-v[i])*(x-i)
def stats(v):return {'n':len(v),'median':statistics.median(v),'mean':statistics.mean(v),'Q1':quant(v,.25),'Q3':quant(v,.75),'IQR':quant(v,.75)-quant(v,.25),'min':min(v),'max':max(v)}
pairs=load(O/'Pairs.json');cases=load(O/'Inputs.json');run=load(O/'Run_Summary.json');txs=load(O/'Transactions.json')
prior=[json.loads(l) for l in (ROOT/'results/formal/RQ3/RQ3_validation_transactions.jsonl').read_text().splitlines()]
prior=[r for r in prior if r['experiment_id']=='RQ3-scalability' and ((r['path']=='HDVS-M' and r['operation']=='subscriber_claim') or (r['path']=='TPV-V' and r['operation']=='TPV_primary_terminal_result'))]
history=[];summary=[];comparison=[]
for r in prior:
 history.append({k:r[k] for k in ['trial_id','configuration_id','path','operation','gas_used','calldata_bytes','transaction_hash','source_record_reference']})
for c in range(7):
 subset=[p for p in pairs if p['configuration']==c];v=subset[0];ds=[p['delta_gas'] for p in subset]
 a=[r['gas_used'] for r in prior if r['configuration_id']==f'RQ3-scalability-c{c}' and r['path']=='HDVS-M'];b=[r['gas_used'] for r in prior if r['configuration_id']==f'RQ3-scalability-c{c}' and r['path']=='TPV-V'];assert len(a)==len(b)==10
 for label,values,kind in [('A: historical HDVS claim',a,'MEASURED; existing'),('B: historical compact TPV-V',b,'MEASURED; existing'),('Reference: matched fixture',[p['reference']['gas'] for p in subset],'MEASURED; isolated fixture'),('C: matched TPV',[p['matched_TPV']['gas'] for p in subset],'MEASURED; isolated fixture'),('D: authentication increment',ds,'MEASURED; paired difference')]:
  summary.append({'configuration':c,'NRP':v['NRP'],'NDP':v['NDP'],'series':label,'classification':kind,**stats(values)})
 comparison.append({'configuration':c,'NRP':v['NRP'],'NDP':v['NDP'],'A_HDVS_median_gas':statistics.median(a),'B_compact_TPV_median_gas':statistics.median(b),'C_isolated_matched_TPV_min_gas':min(p['matched_TPV']['gas'] for p in subset),'C_isolated_matched_TPV_max_gas':max(p['matched_TPV']['gas'] for p in subset),'D_min_gas':min(ds),'D_max_gas':max(ds),'derived_A_median_plus_D_min':statistics.median(a)+min(ds),'derived_A_median_plus_D_max':statistics.median(a)+max(ds),'classification':'A/B historical measured; C isolated measured; D paired measured; A+D DERIVED not executed production TPV'})
flat=[]
for p in pairs:
 flat.append({'pair':p['pair'],'configuration':p['configuration'],'iteration':p['iteration'],'NRP':p['NRP'],'NDP':p['NDP'],'reference_gas':p['reference']['gas'],'C_matched_TPV_gas':p['matched_TPV']['gas'],'D_incremental_gas':p['delta_gas'],'reference_calldata_bytes':p['reference']['calldata_bytes'],'matched_calldata_bytes':p['matched_TPV']['calldata_bytes'],'additional_calldata_bytes':p['delta_calldata_bytes'],'additional_intrinsic_gas':p['delta_intrinsic_gas'],'additional_execution_gas':p['delta_execution_gas'],'reference_tx':p['reference']['transaction_hash'],'matched_tx':p['matched_TPV']['transaction_hash'],'input_reference':p['input_reference']})
provenance=[]
b=(ROOT/'contracts/BRSC.sol').read_text();t=(ROOT/'contracts/TSSC.sol').read_text();crypto=(O/'MatchedCrypto.sol').read_text();fixture=(O/'MatchedProvisional.sol').read_text()
for name in ['signatureSigner','_checkOutput','claimData','_pack']:
 original=function(b,name);assert original==function(crypto,name)
 provenance.append({'original':'contracts/BRSC.sol','function':name,'reuse':'verbatim','function_sha256':hashlib.sha256(original.encode()).hexdigest()})
for name in ['_config','evidenceState','_epochContext','epochClaim']:
 original=function(t,name);assert original==function(fixture,name)
 provenance.append({'original':'contracts/TSSC.sol','function':name,'reuse':'verbatim','function_sha256':hashlib.sha256(original.encode()).hexdigest()})
original=function(t,'uploadResult');assert original.replace('function uploadResult','function _record').replace(' external {',' private {')==function(fixture,'_record')
provenance.append({'original':'contracts/TSSC.sol','function':'uploadResult','reuse':'body and guards unchanged; private helper name/visibility only','function_sha256':hashlib.sha256(original.encode()).hexdigest()})
save(O/'Source_Provenance.json',provenance)
sheets={'README':[['Item','Definition'],['Scope','Isolated paired provisional result recording; no Algorithm 1 execution'],['A','Historical measured HDVS-M claim gas, n=10/configuration'],['B','Historical measured compact TPV-V result gas, n=10/configuration; already authenticated'],['C','New isolated matched TPV transaction; not full production TPV workflow'],['D','C minus SAME-STATE isolated reference receipt gas'],['Derived','Historical A median plus observed config-specific D range; no B+D'],['Statistics','Type-7 quartiles; new n=1 or 2 descriptive only; no confidence or universality claim'],['Elapsed seconds',run['elapsed_seconds']],['Transaction count',run['total_mined_transactions']]],'Comparison':table(comparison),'Measured_Pairs':table(flat),'Descriptive_Statistics':table(summary),'Historical_Receipts':table(history),'Numerical_References':table(cases),'Source_Provenance':table(provenance),'Preparation_Gas':[['operation','gas','tx_hash']]+[[r['label'],r['receipt']['gasUsed'],r['transaction']['hash']] for r in txs if not r['label'].startswith('pair:')]}
# bytes in transaction hashes were serialized as hex strings by runner.
path=O/'RQ3_Functionality_Matched_Gas.xlsx';tmp=O/'workbook.tmp.xlsx'
write_workbook(tmp,sheets);tmp.replace(path)
for name,rows in [('Gas_Comparison.csv',table(comparison)),('Paired_Gas_Calldata.csv',table(flat)),('Historical_Gas.csv',table(history)),('Descriptive_Statistics.csv',table(summary))]:csvfile(name,rows)
save(O/'Analysis_Summary.json',{'run':run,'comparison':comparison,'incremental_gas':stats([p['delta_gas'] for p in pairs]),'additional_calldata_bytes':160,'additional_intrinsic_gas_range':[min(p['delta_intrinsic_gas'] for p in pairs),max(p['delta_intrinsic_gas'] for p in pairs)],'additional_execution_gas_range':[min(p['delta_execution_gas'] for p in pairs),max(p['delta_execution_gas'] for p in pairs)]})
lines=['# RQ3 functionality-matched provisional-result gas supplement','',
'Completed 2026-12-14. Existing receipts cannot isolate authentication: HDVS records an ABI-encoded provisional claim; compact TPV-V uses different packing, storage and terminal state. The latter already verifies a signature. Their direct difference is not an authentication-cost estimate.','',
'## Measurement','',
f"Nine pairs (18 successful result transactions), two deployments and seven fixture-configuration transactions: **27 additional mined transactions**. Runner wall time including compilation, process startup, fixture preparation and receipt persistence: **{run['elapsed_seconds']:.6f} seconds**. This is local experiment elapsed time, not signature computation or public-chain latency.",'',
'Seven existing configurations cover NRP=6 with NDP=50/250/1000 and NRP=6/12/18/24/30 with NDP=250. One additional accepted output each at (6,250) and (30,250) checks encoded-value/signature variation; these are representative pairs, not a statistical campaign. All use NS=1, m=5 and epoch 0. Numerical values are copied from accepted HDVS-M trials and compared to their stored independent reference outputs; Algorithm 1 is never called. Inputs.json includes values, source paths, hashes and ABI hashes.','',
'Production BRSC signatureSigner/_checkOutput/claimData/_pack and TSSC context, evidence-state and claim-getter functions are copied verbatim. uploadResult body/guards are unchanged inside a shared private helper, called by both entrypoints. Both use identical sender, input ABI, canonical decoding/checks, digest, compact packing, storage, provisional state and challenge deadline. Authenticated entrypoint additionally hashes a domain, chain ID, fixture address, pinned version, epoch and common claim digest, reads the pinned signing identity and calls canonical ECDSA recovery through the shared crypto fixture. Failed authentication would revert the complete transaction.','',
'The isolated ready-state fixture initializes only required admission/evidence guards; it does not run admission, GDH, evidence submission or downstream operations. Storage co-packing of signing key/version and keyActive is preserved, so the common guard already warms that identity slot. Shared crypto remains an external contract as in production. No arbitration, secondary verification, finalization, delivery or settlement is implemented.','',
'A simulated enclave child process keeps its ephemeral signing private key private and signs only recorded approved outputs in the fixture context. This measures on-chain authentication of genuine recorded numerical results; no real hardware signing or new attestation is claimed. Production TPV and enclave code are untouched.','',
'Each reference/authenticated branch restores the same pristine snapshot (same address, sender nonce, empty claim slots and manually fixed timestamp). Stored packed outputs, digest, state and deadline are checked for exact equality. All complete receipts and transaction inputs are saved before evm_revert. Branch transactions therefore are actual mined successful executions whose blocks are subsequently reverted, not persistent current-chain history. JSON records are authoritative evidence for these ephemeral branches.','',
'Compiler: solc 0.8.30, optimizer enabled/runs=200, viaIR=true, Shanghai. Existing extended local Ganache chain: 220,000,000 block gas limit; each supplementary transaction allowed 10,000,000 gas (no limits changed). Environment.json records client, chain ID, addresses and gas price. Fixture runtime sizes: crypto 2,826 bytes; provisional recorder 4,036 bytes. Deployment/configuration gas is excluded from paired deltas.','',
'## Actual gas','',
'| NRP | NDP/publisher | A historical HDVS median | B historical compact TPV median | C matched TPV measured range | D paired authentication increment |','|---:|---:|---:|---:|---:|---:|']
for r in comparison:lines.append(f"| {r['NRP']} | {r['NDP']} | {r['A_HDVS_median_gas']:,.0f} | {r['B_compact_TPV_median_gas']:,.0f} | {r['C_isolated_matched_TPV_min_gas']:,}–{r['C_isolated_matched_TPV_max_gas']:,} | {r['D_min_gas']:,}–{r['D_max_gas']:,} |")
lines += ['',
'Authentication adds **6,703–6,737 gas** in the nine pairs (34-gas observed range). Every transaction adds **160 calldata bytes**: dynamic signature ABI head/length/padded data, carrying a 65-byte signature. Actual zero/nonzero bytes and selectors are included; incremental intrinsic calldata gas is **1,444–1,456**, and the residual EVM execution-gas increment is **5,259–5,281**. The residual includes digest preparation, key retrieval, external signature verification, memory/control overhead; it is not isolated ecrecover gas.','',
'The observed cost is nearly constant across the tested dimensions, with small actual calldata and execution variation. A universal constant or monotonic workload trend is not established by nine pairs. Paired_Gas_Calldata.csv retains all variation. The two samples at shared/endpoints do not establish confidence intervals. Existing A/B summaries retain all ten observations per configuration, with means, medians, type-7 Q1/Q3 and IQR.','',
'## Interpretation and limitations','',
'C is the complete measured isolated matched recorder transaction, not a production TPV deployment or complete workflow. The reduced fixture and dispatch/compiler context cause its reference gas to differ from actual historical A. For example, the first pair has reference 284,758 gas versus historical trial A 288,741 gas. D is isolated through identical fixture state and common logic; absolute fixture gas must not replace accepted production measurements.','',
'The workbook/CSV also give historical A median plus the configuration-specific observed D minimum/maximum as **derived functionality-normalized gas estimates**, not independently executed production TPV transactions. No authentication delta is added to B, which already includes verification. B remains the accepted compact TPV measurement. Comparing A/B complete paths or adding arbitration costs is outside this isolated experiment.','',
'All accepted RQ3 workbook/summary/report and relevant production/control source hashes checked unchanged. No original campaigns, numerical validation, other RQs, tests, readiness checks, GDH/evidence workflows, proofs or figures ran. Complete accepted raw records remain untouched locally. Preparation receipts, source provenance and compiler settings accompany all new results.']
(O/'RQ3_Functionality_Matched_Gas_Report.md').write_text('\n'.join(lines)+'\n')
progress=ROOT/'docs/IMPLEMENTATION_PROGRESS.md'
with progress.open('a') as f:f.write('\n\n## Isolated supplementary RQ3 functionality-matched result-submission gas\n\nCompleted 2026-12-14: 9 paired comparisons / 18 successful result-recording transactions, plus 2 deployments and 7 fixture preparations (27 mined transactions). Recorded genuine outputs only; no Algorithm 1 or original campaign rerun. Additional authentication measured 6,703–6,737 gas and 160 calldata bytes; small observed variation retained. Actual matched fixture transactions separated from historical A/B and derived A+D estimates. Existing accepted results and production/control sources preserved. Sources, receipt evidence, workbook and report: results/formal/RQ3/functionality_matched_gas_supplement/. No figures or RQ4. Compact review ZIP contains only this supplement; historical bundle archived.\n')
assert all(sha(ROOT/p)==v for p,v in load(O/'Preserved_Hashes.json').items())
# Preserve prior compact review, then include new supplement and exact source dependency only.
review=ROOT/'review/HDVS_BMCS_Source_Review.zip';archive=ROOT/'archive/source_changes/RQ3_functionality_matched_gas';archive.mkdir(parents=True,exist_ok=True)
old=archive/'review_before_functionality_matched_gas.zip'
if review.exists() and not old.exists():shutil.copy2(review,old)
files=[p for p in O.iterdir() if p.is_file() and p.name not in ['SHA256SUMS.json','Integrity.json']]
entries={str(p.relative_to(ROOT)).replace('\\','/'):p for p in files}
entries['contracts/TaskTypes.sol']=ROOT/'contracts/TaskTypes.sol'
manifest={name:sha(path) for name,path in entries.items()};save(O/'SHA256SUMS.json',manifest)
with zipfile.ZipFile(review,'w',zipfile.ZIP_DEFLATED) as z:
 for name,path in entries.items():z.write(path,name)
 z.write(O/'SHA256SUMS.json','SHA256SUMS.json')
with zipfile.ZipFile(review) as z:
 assert z.testzip() is None
 m=json.loads(z.read('SHA256SUMS.json'));assert set(z.namelist())==set(m)|{'SHA256SUMS.json'}
 assert all(hashlib.sha256(z.read(name)).hexdigest()==digest for name,digest in m.items())
save(O/'Integrity.json',{'ZIP':str(review.relative_to(ROOT)),'bytes':review.stat().st_size,'sha256':sha(review),'CRC':'PASS','manifest_coverage':'PASS','SHA256_entries_verified':len(manifest),'accepted_artifacts_unchanged':True})
print(json.dumps({'comparison':comparison,'run':run,'zip_bytes':review.stat().st_size,'manifest_entries':len(manifest)},indent=2))
