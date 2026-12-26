"""Presentation tables, captions, workbooks, physical-size proof and final bundle."""
from pathlib import Path
import csv,json,hashlib,zipfile,io,shutil,textwrap
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import openpyxl
from publication_style import apply,FONT
O=Path(__file__).resolve().parent;ROOT=O.parents[1];T=O/'Tables';N=O/'Notes'
def data(rq,name):
 with (O/'Data'/f'RQ{rq}'/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def fmt(x,d=3):
 try:return f'{float(x):,.{d}f}'
 except (ValueError,TypeError):return r'\textemdash'
def table(name,caption,label,align,header,rows,note):
 lines=[r'\begin{table*}[t]',r'\centering\small',r'\setlength{\tabcolsep}{3.5pt}',r'\caption{'+caption+'}',r'\label{'+label+'}',r'\begin{tabular}{'+align+'}',r'\hline',header+r' \\',r'\hline']
 lines += [r if isinstance(r,str) else ' & '.join(str(v) for v in r)+r' \\' for r in rows]
 lines += [r'\hline',r'\end{tabular}',r'\par\smallskip\begin{minipage}{0.98\textwidth}\small',note,r'\end{minipage}',r'\end{table*}']
 (T/name).write_text('\n'.join(lines)+'\n',encoding='utf-8')
def tables():
 # Existing RQ2 table numbers, reformatted only.
 rows=[[r['NRP'],r['NS'],f"{float(r['setup_gas'])/1e6:.6f}"]+[f"{float(r[k]):,.0f}" for k in ['setup_transaction_count','group_information_unique_bytes','group_information_retrieved_application_bytes','setup_calldata_bytes']] for r in data(2,'Setup_Table.csv')]
 table('RQ2_setup_overhead_table.tex','Measured key-establishment overhead (medians of ten setups).','tab:rq2-setup','rrrrrrr',r'$N_{RP}$ & $N_S$ & Gas ($\times10^6$) & Transactions & Object (B) & Retrieved (B) & Calldata (B)',rows,r'Gas includes mixed-purpose publisher/subscriber admission and DH registration and dedicated enclave DH authentication, group-information/commitment and activation transactions; neither category isolates cryptographic gas. Service registration and task creation are excluded. Object size is one group-information object. Retrieved bytes are application payload over recipients, not network traffic. Independently calculated medians need not add. The separate key-recovery figure uses the two-publisher/two-subscriber matched-roster dispute trace, not these honest-setup medians.')
 fs=data(3,'Feasibility.csv');rows=[]
 for nrp,ndp in [(6,50),(6,250),(6,1000),(12,250),(18,250),(24,250),(30,250)]:
  row=[nrp,ndp]
  for path in ['MOCV','TPV-V','HDVS-M','HDVS-A']:
   r=next(r for r in fs if int(r['NRP'])==nrp and int(r['NDP'])==ndp and r['original_path']==path);gas=int(r['largest_sampled_extended_tx_gas']);row.append(f'{gas/1e6:.6f} '+('P' if r['actual_constrained_outcome']=='PASS' else 'F'))
  rows.append(row)
 assert sum(r['actual_constrained_outcome']=='GAS_LIMIT_FAILURE' for r in fs)==5
 table('RQ3_blockchain_feasibility_table.tex','Sampled individual validation-transaction gas and constrained execution outcomes.','tab:rq3-feasibility','rrrrrr',r'$N_{RP}$ & Values/publisher & MOCV & TPV-V & HDVS: honest & HDVS: incorrect',rows,r'Entries give the largest sampled individual transaction gas in millions (six decimal places preserve exact integer gas), followed by P (pass) or F (gas-cap failure). Seven workloads and four paths cover all 28 actual confirmations; all five MOCV failures are retained. Maxima come from ten extended-local trials per workload/path (200M transaction allowance, 220M block limit). Outcomes are actual executions under the 16,777,216-gas cap and 30M block limit: a Shanghai cap-enforced approximation, not native Fusaka. TPV-V is the original compact recorder, not the functionality-normalized estimate or supplementary matched variant. HDVS values include the largest applicable claim/finalization/adjudication transaction. These sampled maxima are not worst-case bounds.')
 ops=data(4,'Operation_Comparison.csv');labels=list(dict.fromkeys(r['operation'] for r in ops));labels=[x for x in labels if not x.endswith('registration')]+[x for x in labels if x.endswith('registration')];rows=[]
 for group in ['Submission','Validation','Delivery']:
  rows.append(r'\multicolumn{5}{l}{\emph{'+{'Submission':'Evidence submission','Validation':'Primary validation and recovery','Delivery':'Recipient-specific delivery'}[group]+r'}} \\')
  for name in labels:
   if not name.startswith(group+':'):continue
   text=name.split(': ',1)[1];text={'SP authentication':'SP authentication','publisher authentication':'Publisher authentication','Algorithm 1':'Similarity validation','original recovery':'Original-data recovery','requester retrieval':'Requester retrieval','requester decryption':'Requester decryption'}.get(text,text.capitalize());text=text.replace('Ipfs','IPFS').replace('Cid','CID').replace('Hpke','HPKE').replace('/cid','/CID')
   vals=[]
   for nrp,path in [(6,'HDVS'),(6,'TPV-D'),(30,'HDVS'),(30,'TPV-D')]:
    r=next(r for r in ops if r['operation']==name and int(r['NRP'])==nrp and r['path']==path);vals.append('0 (absent)' if path=='HDVS' and group=='Delivery' else fmt(r['median']))
   rows.append([text]+vals)
 table('RQ4_Operation_Comparison.tex','Operation-wise processing (median accumulated operation work, ms/trial; $N_S=1$).','tab:rq4-operations','lrrrr',r'Operation & HDVS (6) & TPV-D (6) & HDVS (30) & TPV-D (30)',rows,r'Parentheses denote $N_{RP}$. Available entries use ten independent trials. Local receipt intervals include client/RPC/waiting, not isolated EVM time. Operation work is inclusive and may overlap or nest: do not sum rows to obtain elapsed processing time. E6(a) instead uses additive means of disjoint elapsed stages. A dash means not applicable, integrated or not separately timed; zeros mark structurally absent HDVS recipient delivery. TPV-D requester authentication and envelope encoding are not separately timed. Their measured inclusive intervals/residuals remain in the review data. Independent secondary verification and settlement are excluded.')
 s=data(4,'Figure_Summaries.csv');get=lambda path,ns,k:next(r for r in s if r['path']==path and int(r['NRP'])==6 and int(r['NS'])==ns and r['metric']==k)
 lines=[r'\begin{table*}[t]',r'\centering\small',r'\setlength{\tabcolsep}{3pt}',r'\caption{Subscriber-scalability timing decomposition at $N_{RP}=6$ (medians of ten trial values).}',r'\label{tab:rq4-subscriber-timing}',r'\begin{tabular}{rlrrrrr}',r'\hline',r'$N_S$ & Path & Total: first & Total: all & After: first & After: all & Extra delivery \\',r' & & (s) & (s) & (s) & (s) & (s) \\',r'\hline']
 for ns in range(1,6):
  for path in ['HDVS','TPV-D']:
   row=[ns,'HDVS-BMCS' if path=='HDVS' else path]+[fmt(get(path,ns,k)['median']) for k in ['post_collection_first','post_collection_all','committed_to_first','committed_to_all','additional_delivery']];lines.append(' & '.join(map(str,row))+r' \\')
 lines += [r'\hline',r'\end{tabular}',r'\par\medskip',r'\begin{tabular}{rrrrrrrr}',r'\hline',r'$N_S$ & Pre-IPFS & IPFS & Decryption & Similarity & Recovery & Residual & Access/recovery \\',r' & (ms) & (ms) & (ms) & (ms) & (ms) & (ms) & (ms) \\',r'\hline']
 for ns in range(1,6):lines.append(str(ns)+' & '+' & '.join(fmt(float(get('HDVS',ns,k)['median'])*1000) for k in ['individual_pre_IPFS','individual_IPFS','individual_decryption','individual_Algorithm1','individual_recovery','individual_residual','individual_processing'])+r' \\')
 lines += [r'\hline',r'\end{tabular}',r'\par\smallskip\begin{minipage}{0.98\textwidth}\small',r'Total is post-collection processing; after is processing after committed evidence availability. First/all use the actual first/all consumer completions. Bottom: HDVS only; subscriber means are formed within each trial before ten-trial aggregation. Access/recovery begins at each subscriber\textquotesingle s own IPFS request; pre-IPFS precedes that request. Similarity is Algorithm 1. Residual is the remaining request-to-use interval after the union of recorded retrieval/extraction/decryption/validation/recovery spans, not an isolated CPU or RPC cost. Components are medians, may include different timer boundaries and must not be added as a total. Concurrent subscribers share local infrastructure; no specific cause for increasing decryption/residual is established. Extra HDVS delivery is absent, not zero data-access time. Complete five-subscriber times converge and remain unchanged. All component values, Q1--Q3, earliest-request and outer-retrieval measurements remain in the review workbook/CSV inputs; no universal subscriber-independent latency claim is made.',r'\end{minipage}',r'\end{table*}']
 (T/'RQ4_Subscriber_Timing_Decomposition.tex').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 es=data(4,'Epoch_Summaries.csv');rows=[]
 for ne in [1,5,10,20]:
  for path in ['HDVS','MOCV']:
   t=next((r for r in es if int(r['NE'])==ne and r['path']==path and r['metric']=='first_use'),None);g=next(r for r in es if int(r['NE'])==ne and r['path']==path and r['metric']=='submission_gas');c=next(r for r in es if int(r['NE'])==ne and r['path']==path and r['metric']=='submission_transactions');rows.append([ne,1000//ne,'HDVS-BMCS' if path=='HDVS' else path,'10/10' if t else '0/10',fmt(t['median']) if t else r'\textemdash',fmt(float(g['median'])/1e6,6),fmt(c['median'],0),'Pass' if t else 'Gas-cap failure'])
 table('RQ4_Epoch_Feasibility.tex','Fixed-total epoch schedules: feasibility and evidence submission.','tab:rq4-epoch','rrlrrrrl',r'$N_E$ & Values/epoch & Path & Completed & First use (s) & Gas ($\times10^6$) & Transactions & Outcome',rows,r'$N_{RP}=6$, $N_S=1$, total 1,000 values/publisher, ten independent tasks per path/schedule. First use is actual first-epoch post-collection processing, not sensing/collection time. Costs sum actual chronological evidence submissions. All ten MOCV $N_E=1$ validations fail at the imposed 16,777,216-gas transaction cap; utilization time is unavailable. Their displayed submission gas/counts were successfully incurred before failure. The higher observed HDVS submission gas is preserved; its submissions include publisher-signature and evidence-binding checks. Neither these totals nor their difference isolate pure authentication gas. Validation/reconstruction, secondary verification and settlement are excluded from submission. No virtual sensing horizon is included.')

if __name__=='__main__':
 T.mkdir(exist_ok=True);tables()
