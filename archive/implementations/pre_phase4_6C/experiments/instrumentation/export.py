"""Dependency-free OOXML development export, schema-backed and verified on readback."""
import argparse,hashlib,json,math,zipfile,xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape
from .records import ROOT,dump,sha
from .aggregation import summarize

COMMON=['README','Configurations','Raw_Trials','Transactions','Summary']
SHEETS={
 'RQ1':['Numerical_Equivalence','Validation_Effectiveness','Boundary_Fixtures','Protocol_Accountability','Financial_Accountability','E1a_Numerical','E1b_Recall','E1c_FPR','E2a_Liability','E2b_Rewards'],
 'RQ2':['GDH_Trials','GDH_Actor_Times','Evidence_Trials','Attestation','E3a_Publishers','E3b_Subscribers','E3c_Evidence','Setup_Table'],
 'RQ3':['Validation_Trials','Workflow_Events','Mixed_Tasks','Feasibility','E4a_Volume_Gas','E4b_Publishers_Gas','E4c_Volume_Time','E4d_Publishers_Time','E5a_Rate_Gas','E5b_Rate_Time','Feasibility_Table'],
 'RQ4':['Lifecycle_Tasks','Epoch_Events','Shared_Evidence','IPFS_Trials','TPV_Delivery','Batch_Comparison','E6a_Milestones','E6b_Epoch_Latency','E6c_Subscriber_Latency','E7a_Epoch_Gas','E7b_Subscriber_Gas','E7c_Epoch_Tx','E7d_Subscriber_Tx']}
FIELDS=['record_id','campaign_id','run_id','trial_id','paired_workload_id','Architecture','Experimental_Path','task','epoch','actor','operation','kind','status','stage','at_ns','start_ns','end_ns','cpu_thread_ns','gas_used','gas_allowance','calldata_bytes','profile','failure_class','cid','stored_application_bytes','retrieved_application_bytes','source_record_reference']

def scalar(value):
    if value is None:return 'UNAVAILABLE'
    if isinstance(value,(dict,list,tuple)):return json.dumps(value,sort_keys=True)
    if isinstance(value,bool):return str(value)
    if isinstance(value,int) and abs(value)>2**53-1:return str(value)
    return value

def column(n):
    label=''
    while n:n,a=divmod(n-1,26);label=chr(65+a)+label
    return label

def xml_sheet(rows):
    out=['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="100" width="22" customWidth="1"/></cols><sheetData>']
    for i,row in enumerate(rows,1):
        out.append(f'<row r="{i}">')
        for j,value in enumerate(row,1):
            value=scalar(value);ref=f'{column(j)}{i}'
            if isinstance(value,(float,int)):
                if isinstance(value,float) and not math.isfinite(value):raise ValueError('nonfinite exported measurement')
                out.append(f'<c r="{ref}"><v>{repr(value)}</v></c>')
            else:out.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>')
        out.append('</row>')
    out.append(f'</sheetData><autoFilter ref="A1:{column(max(map(len,rows),default=1))}{max(1,len(rows))}"/></worksheet>')
    return ''.join(out)

def write_workbook(path,sheets):
    # Explicit indexed partitions rather than silent Excel row truncation.
    expanded={}
    for name,rows in sheets.items():
        head=rows[0];body=rows[1:]
        if len(body)<=1048575:expanded[name]=rows
        else:
            for n,start in enumerate(range(0,len(body),1048575),1):expanded[(name[:26]+'_'+str(n))[:31]]=[head]+body[start:start+1048575]
    names=list(expanded);rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'+''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(names)+1))+'</Types>')
        z.writestr('_rels/.rels',f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="'+rel+'"><sheets>'+''.join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i,n in enumerate(names,1))+'</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(names)+1))+'</Relationships>')
        for i,rows in enumerate(expanded.values(),1):z.writestr(f'xl/worksheets/sheet{i}.xml',xml_sheet(rows))
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        for i,(name,expected) in enumerate(expanded.items(),1):
            actual=[]
            for row in ET.fromstring(z.read(f'xl/worksheets/sheet{i}.xml')).findall('s:sheetData/s:row',ns):
                values=[]
                for cell in row:
                    if cell.get('t')=='inlineStr':values.append(cell.find('s:is/s:t',ns).text or '')
                    else:
                        text=cell.find('s:v',ns).text;values.append(float(text) if any(c in text for c in '.eE') else int(text))
                actual.append(values)
            assert actual==[[scalar(v) for v in row] for row in expected],name
    return {name:len(rows)-1 for name,rows in expanded.items()}

def export(root,output):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True);records=[];hashes={}
    for path in sorted(root.rglob('records-*.jsonl')):
        # Failed/interrupted attempts remain visible, never promoted to independent successful trials.
        hashes[str(path)]=sha(path)
        identity=json.loads((path.parent/'identity.json').read_text())
        hashes[str(path.parent/'identity.json')]=sha(path.parent/'identity.json')
        for line_no,line in enumerate(path.read_text().splitlines(),1):
            row=json.loads(line);row.setdefault('profile',identity['configuration']['profile']['name']);row['source_sha256']=identity['source']['sha256'];row['configuration_sha256']=identity['configuration_sha256'];row['source_record_reference']=str(path)+':'+str(line_no);row['Architecture']=row['architecture'];row['Experimental_Path']=row['experimental_path'];records.append(row)
    ids=[r['record_id'] for r in records];assert len(ids)==len(set(ids))
    tx=[r for r in records if r['kind']=='transaction'];keys=[r.get('transaction_hash') for r in tx if r.get('transaction_hash')];assert len(keys)==len(set(keys))
    schema=json.loads((ROOT/'experiments/instrumentation/workbook_schema.json').read_text());result={}
    for rq in SHEETS:
        tables={name:[schema['sheets'][rq][name]['columns']] for name in COMMON+SHEETS[rq]}
        tables['README']=[['Property','Value'],['Status','DEVELOPMENT_ONLY'],['Units','times ns or explicitly seconds; gas gas-units; application sizes bytes; wei/hashes/large integers text'],['Missing','UNAVAILABLE; N/A only for semantically unsupported quantities; failures retained'],['Statistics','Type7 linear quartiles; independent trial IDs; inclusive spans cannot be summed as elapsed'],['Scope','No formal RQ results or placeholder measured figure values. Empty schema sheets have headers only.']]
        rows=[[r.get(k) for k in FIELDS] for r in records];tables['Raw_Trials']+=rows;tables['Transactions']+=[[r.get(k) for k in FIELDS] for r in tx]
        # Keep every additional field losslessly, including money, flags, counts and timings.
        tables['Configurations']=[['run_id','Architecture','Experimental_Path','identity_reference','configuration_json','source_sha256']]
        for identity in sorted(root.rglob('identity.json')):
            d=json.loads(identity.read_text());tables['Configurations'].append([d['run_id'],d['architecture'],d['experimental_path'],str(identity),json.dumps(d['configuration'],sort_keys=True),d['source']['sha256']])
        tables['Raw_Details']=[['record_id','Architecture','Experimental_Path','source_record_reference','complete_record_json']]+[[r['record_id'],r['architecture'],r['experimental_path'],r['source_record_reference'],json.dumps(r,sort_keys=True)] for r in records]
        tables['Summary']=[['Architecture','Experimental_Path','profile','stage','source_version','attempted_mined_transactions','successful','failed','gas_used_all_mined','source_record_ids']]
        groups=defaultdict(list)
        for r in tx:groups[(r['architecture'],r['experimental_path'],r.get('profile'),r.get('stage'),r['source_sha256'])].append(r)
        for key,rs in sorted(groups.items(),key=str):tables['Summary'].append([*key,len(rs),sum(r.get('receipt_status')==1 for r in rs),sum(r.get('receipt_status')==0 for r in rs),sum(r.get('gas_used',0) for r in rs),[r['record_id'] for r in rs]])
        lookup={r['record_id']:r for r in records}
        for row in tables['Summary'][1:]:
            source=[lookup[x] for x in row[-1]]
            assert row[5]==len(source) and row[6]+row[7]==len(source) and row[8]==sum(int(x['gas_used']) for x in source)
        for r in records:
            if r['kind']=='financial' and r.get('operation')=='actual_balance_conservation':assert sum(int(x) for x in r['credits_wei'].values())==int(r['deposit_balance_wei']) and int(r['conservation_error_wei'])==0
        tables['Metric_Summary']=[['Architecture','Experimental_Path','configuration','profile','source_version','metric','unit','attempted','successful','failed','median','q1','q3','iqr','minimum','maximum','source_run_ids']]
        metrics=defaultdict(list)
        for r in records:
            if r['kind']=='validation_trial':
                for field in ('active_validation_seconds','L_all_seconds'):
                    metrics[(r['architecture'],r['experimental_path'],r['workload_configuration_id'],r['profile'],r['source_sha256'],field)].append({**r,'trial_id':r['trial_id']+':epoch:'+str(r['epoch'])})
            if r['kind']=='tpv_delivery':metrics[(r['architecture'],r['experimental_path'],r['workload_configuration_id'],r['profile'],r['source_sha256'],'L_all_seconds')].append({**r,'epoch':0})
            if r['kind']=='execution':
                for field in ('active_validation_seconds','L_all_seconds'):metrics.setdefault((r['architecture'],r['experimental_path'],r['workload_configuration_id'],r['profile'],r['source_sha256'],field),[])
        for key,rs in sorted(metrics.items(),key=str):
            # Epochs are correlated within a run: aggregate once per independent task.
            byrun=defaultdict(list)
            for r in rs:byrun[r['run_id']].append(r)
            trials=[]
            executions=[r for r in records if r['kind']=='execution' and (r['architecture'],r['experimental_path'],r['workload_configuration_id'],r['profile'],r['source_sha256'])==key[:-1]]
            for execution in executions:
                xs=byrun.get(execution['run_id'],[]);value=None
                if xs and all(x.get(key[-1]) is not None for x in xs):value=sum(x[key[-1]] for x in xs) if key[-1]=='active_validation_seconds' else next(x[key[-1]] for x in xs if x['epoch']==0)
                trials.append({'trial_id':execution['trial_id'],'run_id':execution['run_id'],'status':execution['status'],key[-1]:value})
            if trials:
                values=summarize(trials,key[-1]);tables['Metric_Summary'].append([*key,'seconds',*[values[k] for k in ('attempted','successful','failed','median','q1','q3','iqr','minimum','maximum','source_run_ids')]])
        destinations={'RQ1':{'financial':'Financial_Accountability','numerical':'Numerical_Equivalence','effectiveness':'Validation_Effectiveness','boundary':'Boundary_Fixtures','accountability':'Protocol_Accountability'},'RQ2':{'operation':'GDH_Actor_Times','gdh_trial':'GDH_Trials','evidence_trial':'Evidence_Trials','attestation':'Attestation'},'RQ3':{'milestone':'Workflow_Events','validation_trial':'Validation_Trials','feasibility':'Feasibility','mixed_task':'Mixed_Tasks'},'RQ4':{'milestone':'Epoch_Events','ipfs':'IPFS_Trials','object':'Shared_Evidence','lifecycle':'Lifecycle_Tasks','tpv_delivery':'TPV_Delivery','batch':'Batch_Comparison'}}
        for r in records:
            dest=destinations[rq].get(r['kind'])
            if dest:tables[dest].append([r.get(k) for k in tables[dest][0]])
        if rq=='RQ4':
            tables['Lifecycle_Tasks']=[['Architecture','Experimental_Path','run_id','source_version','gas_used','transactions','observation_class','source_transaction_ids','boundary']]
            for identity_file in sorted(root.rglob('identity.json')):
                meta=json.loads(identity_file.read_text());status=identity_file.parent/'status.json'
                if meta['architecture'] not in ('MOCV','HDVS_BMCS') or not status.exists() or json.loads(status.read_text())['status']!='SUCCESS':continue
                source=[r for r in tx if r['run_id']==meta['run_id'] and r['source_sha256']==meta['source']['sha256']]
                depfile=identity_file.parent/'deployment_records.json';deployments=json.loads(depfile.read_text()) if depfile.exists() else []
                service_hashes={x['transaction'].removeprefix('0x') for x in deployments if x.get('contract') in ('BRSC','NitroEnclaveVerifier','SP1Verifier')}
                excluded={'fixture_wallet_funding','registerSP','requestRegistrationNonce','registerSimulatedIdentity','registerEnclaveEncryptionKey','configureServicePolicy','setRootCert','setZkConfiguration'}
                actual=[r for r in source if r['operation'] not in excluded and r['transaction_hash'].removeprefix('0x') not in service_hashes and r.get('stage')!='service' and r.get('failure_class')!='negative_probe' and r.get('receipt_status')==1]
                tables['Lifecycle_Tasks'].append([meta['architecture'],meta['experimental_path'],meta['run_id'],meta['source']['sha256'],sum(x['gas_used'] for x in actual),len(actual),'DERIVED_SUM_OF_ACTUAL_DEVELOPMENT_RECEIPTS',[x['record_id'] for x in actual],'Per-task deployment through owed withdrawals; excludes service/bootstrap, fixture wallet funding and negative probes. No TPV lifecycle total.'])
        if rq=='RQ2':
            historical=ROOT/'results/manifests/historical_attestation.json';hashes[str(historical)]=sha(historical)
            tables['Attestation']=[['Metric','Value','Unit','Observation_Class','Source','Source_SHA256','Boundary_or_Limitation']]+[[r['metric'],r['value'],r['unit'],r['observation_class'],r['source'],r.get('sha256','N/A'),r.get('boundary',r.get('limitation','N/A'))] for r in json.loads(historical.read_text())['records']]
        path=output/f'{rq}_Results_DEVELOPMENT_ONLY.xlsx';counts=write_workbook(path,tables)
        result[rq]={'path':str(path),'sha256':sha(path),'verified_rows_by_sheet':counts,'exact_xml_roundtrip':'PASS'}
    dump(output/'export_integrity.json',{'status':'PASS','development_only':True,'records':len(records),'unique_record_ids':len(set(ids)),'transaction_records':len(tx),'export_script_sha256':sha(__file__),'schema_sha256':sha(ROOT/'experiments/instrumentation/workbook_schema.json'),'input_sha256':hashes,'workbooks':result});return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--output',required=True);args=p.parse_args();print(json.dumps(export(args.root,args.output)))
if __name__=='__main__':main()
