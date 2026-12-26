"""RQ4 accepted-catalog result extraction only. Never executes a protocol."""
import sys, json, time, statistics, collections, hashlib, zipfile, shutil, csv, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from experiments.instrumentation.export import write_workbook
from experiments.instrumentation.aggregation import quantile
R = ROOT / 'results/formal/RQ4'
RAW = ROOT / 'results/formal/phase4_7-v0.9'
META = ROOT / 'results/manifests/formal_RQ4'

def dump(p, v):
    Path(p).write_text(json.dumps(v, indent=2) + '\n')

def sha(p):
    p = Path(p)
    if p.exists():
        data = p.read_bytes()
    elif (ROOT / 'documentation/historical_processing_scripts.zip').exists():
        with zipfile.ZipFile(ROOT / 'documentation/historical_processing_scripts.zip') as archive:
            data = archive.read(p.relative_to(ROOT).as_posix())
    else:
        # Fresh execution uses the portable orchestrator, not the historical runner.
        data = (ROOT / 'reproduction/fresh.py').read_bytes()
    return hashlib.sha256(data).hexdigest()

def read(p):
    return json.loads(Path(p).read_text())

def jl(p):
    return [json.loads(l) for l in Path(p).read_text().splitlines()] if Path(p).exists() else []

def table(rows):
    keys = list(dict.fromkeys((k for row in rows for k in row))) or ['status']
    return [keys] + [[row.get(k, 'UNAVAILABLE') for k in keys] for row in rows]

def stat(v):
    q1, q3 = (quantile(v, 0.25), quantile(v, 0.75))
    return dict(n=len(v), mean=statistics.mean(v), median=statistics.median(v), Q1=q1, Q3=q3, IQR=q3 - q1, minimum=min(v), maximum=max(v))

def union(intervals):
    out = []
    for a, b in sorted(intervals):
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return sum((b - a for a, b in out))

def intersect(row, a, b):
    return (max(a, row['start_ns']), min(b, row['end_ns']))

def txcategory(row, path):
    if path == 'TPV-D':
        return 'submission' if row['operation'] == 'publisher_evidence_transaction' else 'delivery' if row['operation'] == 'delivery_reference_transaction' else 'excluded_setup'
    if path == 'MOCV':
        return 'submission' if row.get('stage') == 'transformed_evidence' or row['operation'] == 'submitEvidence' else 'validation' if row['operation'] == 'MOCV_Algorithm1_terminal' else 'reconstruction' if row['operation'] == 'releaseReconstruction' else 'excluded_setup_or_settlement'
    return 'submission' if row.get('stage') == 'evidence' else 'validation_accountability' if row.get('stage') == 'runtime' else 'excluded_setup_or_settlement'

def main():
    R.mkdir(parents=True, exist_ok=True)
    cat = read(ROOT / 'results/manifests/phase4_7/campaign_catalog.json')
    plans = [v for v in cat['trials'] if v['RQ'] == 'RQ4' and v['handler'] != 'retained_batching']
    warmups = [v for v in cat['warmups'] if v['RQ'] == 'RQ4']
    ledger = jl(META / 'attempts.jsonl')
    last = {v['trial_id']: v for v in ledger if v['status'] != 'RUNNING'}
    trials = []
    epochs = []
    consumers = []
    transactions = []
    raw_rows = []
    objects = []
    ipfs = []
    deliveries = []
    batches = []
    operations = []
    partitions = []
    resources = []
    failures = []
    partial = []
    configs = []
    receipt_evidence = []
    for plan in plans + warmups:
        path = plan['architecture']
        arch = 'HDVS_BMCS' if path.startswith('HDVS') else path
        trial = RAW / arch / path / plan['trial_id']
        done = trial / 'complete.json'
        cfg = plan['configuration']
        base = {'trial_id': plan['trial_id'], 'experiment_id': plan['experiment_id'], 'configuration_id': plan.get('configuration_id', plan['trial_id']), 'path': path, 'seed': plan['dataset_seed'], 'NRP': cfg['publishers'], 'NS': cfg['subscribers'], 'NE': cfg['epochs'], 'rows': cfg['rows'], 'columns': cfg['columns'], 'trial_kind': plan['trial_kind']}
        configs.append({**base, 'configuration': cfg, 'status': 'COMPLETED' if done.exists() else last.get(plan['trial_id'], {}).get('status', 'PENDING')})
        attempts = sorted(trial.glob('attempt-*'))
        if not done.exists():
            for attempt in attempts:
                if (attempt / 'failure.json').exists():
                    failures.append({**base, **read(attempt / 'failure.json'), 'source': str(attempt.relative_to(ROOT)), 'actual_status': last.get(plan['trial_id'], {}).get('status', 'FAILED')})
                    if plan['trial_kind'] == 'MEASURED':
                        fr = [{**json.loads(line), 'source_reference': str(file.relative_to(ROOT)) + ':' + str(i)} for file in attempt.glob('records-*.jsonl') for i, line in enumerate(file.read_text().splitlines(), 1)]
                        ft = [v for v in fr if v['kind'] == 'transaction' and v.get('gas_used') is not None]
                        for v in ft:
                            transactions.append({**base, **v, 'category': txcategory(v, path), 'trial_status': 'FAILED; retained actual receipts'})
                        relevant_hashes = {v.get('transaction_hash', '').removeprefix('0x') for v in ft if txcategory(v, path) == 'submission' or v.get('receipt_status') == 0}
                        for file in attempt.glob('*receipts.jsonl'):
                            for receipt in jl(file):
                                if receipt.get('receipt', {}).get('transactionHash', '').removeprefix('0x') in relevant_hashes:
                                    receipt_evidence.append({**base, 'trial_status': 'FAILED; actual successful prior submissions and failing receipt retained', 'source': str(file.relative_to(ROOT)), **receipt})
                        for ready in [v for v in fr if v['kind'] == 'milestone' and v['operation'] == 'cohort_ready']:
                            e = ready.get('epoch')
                            frozen = next((v for v in fr if v['kind'] == 'milestone' and v['operation'] == 'evidence_frozen' and (v.get('epoch') == e)), None)
                            if frozen:
                                es = [v for v in ft if txcategory(v, path) == 'submission' and ready['at_ns'] <= v['start_ns'] <= frozen['at_ns']]
                                partial.append({**base, 'epoch': e, 'status': 'COMPLETED SUBMISSION WITH LATER PATH FAILURE; not successful utilization', 'submission_seconds': (frozen['at_ns'] - ready['at_ns']) / 1000000000.0, 'submission_gas': sum((v['gas_used'] for v in es)), 'submission_transactions': len(es), 'submission_calldata': sum((v['calldata_bytes'] for v in es)), 't_ready_ns': str(ready['at_ns']), 't_commit_ns': str(frozen['at_ns']), 'source': str(attempt.relative_to(ROOT))})
            continue
        folder = trial / read(done)['successful_attempt']
        meta = read(folder / 'identity.json')
        d = read(folder / 'execution.json')
        assert d['status'] == 'PASS'
        if plan['trial_kind'] == 'WARMUP':
            continue
        records = []
        for file in sorted(folder.glob('records-*.jsonl')):
            for i, line in enumerate(file.read_text().splitlines(), 1):
                records.append({**json.loads(line), 'source_reference': str(file.relative_to(ROOT)) + ':' + str(i)})
        base.update(source=folder.relative_to(ROOT).as_posix(), source_sha256=meta['source']['sha256'], profile=meta.get('profile'), execution_sha256=sha(folder / 'execution.json'))
        tx = [v for v in records if v['kind'] == 'transaction' and v.get('gas_used') is not None]
        for v in tx:
            transactions.append({**base, **v, 'category': txcategory(v, path)})
        for file in folder.glob('*receipts.jsonl'):
            for v in jl(file):
                h = v.get('receipt', {}).get('transactionHash', '').removeprefix('0x')
                match = next((x for x in tx if x.get('transaction_hash', '').removeprefix('0x') == h and txcategory(x, path) in ('submission', 'delivery')), None)
                if match:
                    receipt_evidence.append({**base, 'category': txcategory(match, path), 'source': str(file.relative_to(ROOT)), **v})
        for v in read(folder / 'transactions.json') if (folder / 'transactions.json').exists() else []:
            h = str(v.get('transaction', '')).removeprefix('0x')
            match = next((x for x in tx if x.get('transaction_hash', '').removeprefix('0x') == h and txcategory(x, path) in ('submission', 'delivery')), None)
            if match and (not any((x.get('trial_id') == base['trial_id'] and x.get('receipt', {}).get('transactionHash', '').removeprefix('0x') == h for x in receipt_evidence))):
                receipt_evidence.append({**base, 'category': txcategory(match, path), 'source': str((folder / 'transactions.json').relative_to(ROOT)), **v})
        for v in records:
            if v['kind'] in ('milestone', 'clock', 'batch', 'submission'):
                raw_rows.append({**base, **v})
            if v['kind'] == 'object':
                objects.append({**base, **v})
            if v['kind'] == 'ipfs':
                ipfs.append({**base, **v})
            if v['kind'] == 'batch':
                pub = next((x for x in records if x['kind'] == 'object' and x['operation'] == 'published' and (x.get('stage') == 'evidence') and (x.get('epoch') == v.get('epoch'))), None)
                batches.append({**base, **v, 'CID': pub['cid'] if pub else 'UNAVAILABLE', 'publisher_count': v['record_count'], 'safety_allowance_ratio': 1.1, 'allowance_after_margin': v.get('gas_allowance'), 'default_requested_maximum': 'largest remaining publisher cohort' if v.get('requested_maximum') is None else v['requested_maximum']})
        spans = [v for v in records if v['kind'] in ('span', 'operation') and 'start_ns' in v and ('end_ns' in v)]
        seen = {(v.get('operation'), v['start_ns'], v['end_ns']) for v in spans}
        for i, v in enumerate(d.get('events', d.get('cryptographic_operations', []))):
            if 'start_ns' in v and 'end_ns' in v and ((v.get('operation'), v['start_ns'], v['end_ns']) not in seen):
                spans.append({**v, 'source_reference': str((folder / 'execution.json').relative_to(ROOT)) + f'#events/{i}'})
                seen.add((v.get('operation'), v['start_ns'], v['end_ns']))
        for v in spans:
            stage = str(v.get('stage', '')).lower()
            op = str(v.get('operation', '')).lower()
            family = 'Delivery_Components' if 'delivery' in stage or 'requester' in op else 'Submission_Components' if 'submission' in stage or 'publisher_evidence' in stage or 'publisher_' in op or ('aggregate' in op) else 'Validation_Components'
            operations.append({**base, **v, 'family': family, 'duration_seconds': (v['end_ns'] - v['start_ns']) / 1000000000.0, 'semantics': 'Accumulated inclusive operation work; may nest/overlap, never sum as elapsed'})
        marks = [v for v in records if v['kind'] == 'milestone']
        trial_epochs = []
        if path == 'TPV-D':
            a, b = (d['t_ready_ns'], d['t_commit_ns'])
            quality = d['primary_validation_complete_ns']
            es = [v for v in tx if txcategory(v, path) == 'submission']
            ds = [v for v in tx if txcategory(v, path) == 'delivery']
            assert len(es) == base['NRP'] and len(ds) == base['NS'] and (d['primary_evaluations'] == 1)
            for v in d['deliveries']:
                end = v['use_complete_ns']
                consumer = {**base, 'epoch': 0, 'actor': v['actor'], 'recipient': v['requester'], 't_ready_ns': str(a), 't_commit_ns': str(b), 't_quality_ns': str(quality), 't_original_ns': str(end), 't_use_ns': str(end), 'initial_utilization_seconds': (end - b) / 1000000000.0, 'post_collection_seconds': (end - a) / 1000000000.0, 'milestone_qualification': 'Original recovery/use sampled together after authenticated receive IPC returns; primary quality sampled once before deliveries'}
                consumers.append(consumer)
                deliveries.append({**base, **v, 'primary_evaluations': 1, 'ingress_retrieval_order': d['ingress_retrieval_order']})
            ends = [v['use_complete_ns'] for v in d['deliveries']]
            e = {**base, 'epoch': 0, 'submission_seconds': (b - a) / 1000000000.0, 'initial_use_first_seconds': (min(ends) - b) / 1000000000.0, 'initial_use_all_seconds': (max(ends) - b) / 1000000000.0, 'post_collection_first_seconds': (min(ends) - a) / 1000000000.0, 'L_all_seconds': (max(ends) - a) / 1000000000.0, 't_ready_ns': str(a), 't_commit_ns': str(b), 'primary_validation_elapsed_seconds': (quality - b) / 1000000000.0, 'delivery_elapsed_all_seconds': (max(ends) - quality) / 1000000000.0, 'submission_gas': sum((v['gas_used'] for v in es)), 'submission_transactions': len(es), 'submission_calldata': sum((v['calldata_bytes'] for v in es)), 'delivery_gas': sum((v['gas_used'] for v in ds)), 'delivery_transactions': len(ds), 'delivery_calldata': sum((v['calldata_bytes'] for v in ds)), 'primary_evaluations': 1, 'accountability_excluded': 'N/A for selected TPV-D; no added result/finalization gate'}
            assert abs(e['submission_seconds'] + e['primary_validation_elapsed_seconds'] + e['delivery_elapsed_all_seconds'] - e['L_all_seconds']) < 1e-08
            trial_epochs.append(e)
        else:
            if path == 'HDVS':
                assert d['mandatory_verifications'] == base['NE'] == d['worker']['validation_runs']
            for m in d['milestones']:
                idx = m['epoch']
                ready = next((v for v in marks if v['operation'] == 'cohort_ready' and v.get('epoch') == idx))
                frozen = next((v for v in marks if v['operation'] == 'evidence_frozen' and v.get('epoch') == idx))
                a, b = (ready['at_ns'], frozen['at_ns'])
                quality = [v for v in marks if v.get('epoch') == idx and v['operation'] in ('initial_assessment_ready', 'primary_assessment_ready')]
                used = [v for v in marks if v.get('epoch') == idx and v['operation'] == 'application_consumed']
                assert len(used) == base['NS']
                es = [v for v in tx if txcategory(v, path) == 'submission' and a <= v['start_ns'] <= b]
                clocks = [v for v in records if v['kind'] == 'clock' and v['end_ns'] > a and (v['start_ns'] < b)]
                excluded = union([intersect(v, a, b) for v in clocks]) / 1000000000.0
                submission = (b - a) / 1000000000.0
                ends = []
                for v in used:
                    actor = v.get('actor')
                    q = next((x for x in quality if x.get('actor') == actor), None) or next((x for x in quality if x.get('actor') is None), None)
                    orig = next((x for x in marks if x['operation'] == 'original_recovered' and x.get('epoch') == idx and (x.get('actor') == actor)))
                    end = q['at_ns'] if path == 'HDVS' and q else v['at_ns']
                    ends.append(end)
                    qevent = next((x for x in d.get('events', []) if x.get('event') == 'initial_quality_assessed' and x.get('actor') == actor and (x.get('epoch_index') == idx)), None)
                    oevent = next((x for x in d.get('events', []) if x.get('event') == 'data_recovered' and x.get('actor') == actor and (x.get('epoch_index') == idx)), None)
                    qstamp = int(round(qevent['at'] * 1000000000.0)) if qevent else q['at_ns'] if q else None
                    ostamp = int(round(oevent['at'] * 1000000000.0)) if oevent else orig['at_ns']
                    consumers.append({**base, 'epoch': idx, 'actor': actor, 't_ready_ns': str(a), 't_commit_ns': str(b), 't_quality_ns': str(qstamp) if qstamp is not None else 'UNAVAILABLE', 't_original_ns': str(ostamp), 't_use_ns': str(end), 'initial_utilization_seconds': (end - b) / 1000000000.0, 'post_collection_seconds': (end - a) / 1000000000.0, 'milestone_qualification': 'HDVS uses assessment/original-ready marker before application checksum; MOCV uses recorded consumer completion. No virtual challenge-window or horizon seconds included'})
                e = {**base, 'epoch': idx, 'submission_seconds': submission, 'initial_use_first_seconds': (min(ends) - b) / 1000000000.0, 'initial_use_all_seconds': (max(ends) - b) / 1000000000.0, 'post_collection_first_seconds': (min(ends) - a) / 1000000000.0, 'L_all_seconds': (max(ends) - a) / 1000000000.0, 't_ready_ns': str(a), 't_commit_ns': str(b), 'actual_local_clock_overhead_seconds': excluded, 'submission_gas': sum((v['gas_used'] for v in es)), 'submission_transactions': len(es), 'submission_calldata': sum((v['calldata_bytes'] for v in es)), 'delivery_gas': 0, 'delivery_transactions': 0, 'delivery_calldata': 0, 'primary_evaluations': base['NS'] if path == 'HDVS' else 1, 'requester_specific_delivery': 'N/A: none required by HDVS' if path == 'HDVS' else 'MOCV reconstruction retained separately', 'independent_verifications': 1 if path == 'HDVS' else 'N/A'}
                e['reconstruction_gas'] = sum((v['gas_used'] for v in tx if txcategory(v, path) == 'reconstruction' and b <= v['start_ns'] <= max(ends)))
                if path == 'HDVS':
                    vs = next((v for v in marks if v['operation'] == 'independent_verification_started' and v.get('epoch') == idx))
                    ve = next((v for v in marks if v['operation'] == 'signed_independent_verification' and v.get('epoch') == idx))
                    terminal = next((v for v in marks if v['operation'] == 'terminal_result' and v.get('epoch') == idx))
                    rtx = [v for v in tx if txcategory(v, path) == 'validation_accountability' and b <= v['start_ns'] <= terminal['at_ns']]
                    e.update(independent_verification_workflow_seconds=float(ve['completed_at']) - vs['at_ns'] / 1000000000.0, official_claim_gas=sum((v['gas_used'] for v in rtx if v['operation'] == 'subscriber_claim')), terminal_accountability_gas=sum((v['gas_used'] for v in rtx if v['operation'] != 'subscriber_claim')), accountability_scope='Actual required HDVS secondary verification/terminal receipts; excluded from initial-use cost boundary; not isolated enclave CPU')
                assert es and abs(e['submission_seconds'] + e['initial_use_all_seconds'] - e['L_all_seconds']) < 1e-07
                trial_epochs.append(e)
        epochs.extend(trial_epochs)
        windows = [(int(e['t_ready_ns']), max((int(c['t_use_ns']) for c in consumers if c['trial_id'] == base['trial_id'] and c['epoch'] == e['epoch']))) for e in trial_epochs]
        secondary_windows = []
        if path == 'HDVS':
            for mark in marks:
                if mark['operation'] == 'independent_verification_started':
                    terminal = next((x for x in marks if x['operation'] == 'terminal_result' and x.get('epoch') == mark.get('epoch')))
                    secondary_windows.append((mark['at_ns'], terminal['at_ns']))
        for operation in operations:
            if operation['trial_id'] != base['trial_id']:
                continue
            operation['recorded_component_family'] = operation['family']
            is_secondary = path == 'HDVS' and operation.get('actor') not in d.get('subscribers', []) and (not str(operation.get('operation', '')).startswith('subscriber_')) and any((a <= operation['start_ns'] < b for a, b in secondary_windows))
            in_use = any((operation['end_ns'] > a and operation['start_ns'] < b for a, b in windows))
            if is_secondary:
                operation['family'] = 'Secondary_Accountability'
                operation['measurement_scope'] = 'Mandatory HDVS secondary verification/accountability; excluded from ordinary initial use'
            elif not in_use:
                operation['family'] = 'Excluded_Preparation' if operation['end_ns'] <= min((a for a, b in windows)) else 'Excluded_Outside_Initial_Use'
                operation['measurement_scope'] = 'Outside measured submission/use windows; retained separately, not comparative processing cost'
            else:
                operation['measurement_scope'] = 'Actual operation overlapping measured initial submission/use; inclusive work, not an additive elapsed total'
        obs = [v for v in records if v['kind'] == 'object' and any((a <= v['at_ns'] <= b for a, b in windows)) and (not (path == 'HDVS' and v.get('operation') == 'retrieved' and (v.get('role') != 'subscriber')))]
        timed_ipfs = [v for v in records if v['kind'] == 'ipfs' and any((a <= v['at_ns'] <= b for a, b in windows)) and (not (path == 'HDVS' and v.get('operation') == 'block/get' and (v.get('role') != 'subscriber')))]
        for v in obs + timed_ipfs:
            resources.append({**base, **v, 'scope': 'Actual initial submission/use resource window; HDVS SP secondary retrieval excluded'})
        published = {v['unique_object_id']: v['stored_application_bytes'] for v in obs if v['operation'] == 'published'}
        gotten = [v for v in obs if v['operation'] == 'retrieved']
        per = {**base, 'status': 'SUCCESS', 'epoch_count': len(trial_epochs), 'submission_gas': sum((v['submission_gas'] for v in trial_epochs)), 'submission_transactions': sum((v['submission_transactions'] for v in trial_epochs)), 'submission_calldata': sum((v['submission_calldata'] for v in trial_epochs)), 'submission_seconds': sum((v['submission_seconds'] for v in trial_epochs)), 'delivery_gas': sum((v['delivery_gas'] for v in trial_epochs)), 'delivery_transactions': sum((v['delivery_transactions'] for v in trial_epochs)), 'delivery_calldata': sum((v['delivery_calldata'] for v in trial_epochs)), 'first_epoch_L_all_seconds': trial_epochs[0]['L_all_seconds'], 'first_subscriber_seconds': trial_epochs[0]['post_collection_first_seconds'], 'all_subscribers_seconds': trial_epochs[0]['L_all_seconds'], 'first_initial_utilization_seconds': trial_epochs[0]['initial_use_first_seconds'], 'all_initial_utilization_seconds': trial_epochs[0]['initial_use_all_seconds'], 'cumulative_post_collection_active_seconds': sum((v['L_all_seconds'] for v in trial_epochs)), 'unique_published_application_bytes': sum(published.values()), 'unique_logical_objects': len(published), 'retrieved_application_bytes': sum((v['retrieved_application_bytes'] for v in gotten)), 'retrieval_count': len(gotten), 'byte_scope': 'Application payloads in initial-use windows; HDVS independent SP/verifier retrieval excluded from consumer totals and retained in raw resources; not wire traffic'}
        per['reconstruction_gas'] = sum((e.get('reconstruction_gas', 0) for e in trial_epochs))
        per['delivery_scope'] = 'Actual TPV-D requester-specific delivery; HDVS has no such stage; MOCV reconstruction gas separately retained'
        per['primary_validation_and_recovery_elapsed_seconds'] = sum((e.get('primary_validation_elapsed_seconds', e['initial_use_all_seconds']) for e in trial_epochs))
        per['recipient_specific_delivery_elapsed_seconds'] = sum((e.get('delivery_elapsed_all_seconds', 0) for e in trial_epochs))
        assert abs(per['submission_seconds'] + per['primary_validation_and_recovery_elapsed_seconds'] + per['recipient_specific_delivery_elapsed_seconds'] - per['cumulative_post_collection_active_seconds']) < 1e-06
        per['actual_recorded_operation_counts'] = dict(collections.Counter((v.get('operation', 'UNLABELLED') for v in spans)))
        trials.append(per)
        for e in trial_epochs:
            a, b = (int(e['t_ready_ns']), int(e['t_commit_ns']))
            end = max((int(c['t_use_ns']) for c in consumers if c['trial_id'] == base['trial_id'] and c['epoch'] == e['epoch']))
            stage_windows = [('submission', a, b), ('initial_validation_and_delivery', b, end)]
            for label, start, finish in stage_windows:
                relevant = [v for v in spans + tx if v['end_ns'] > start and v['start_ns'] < finish]
                covered = union([intersect(v, start, finish) for v in relevant]) / 1000000000.0
                elapsed = (finish - start) / 1000000000.0
                partitions.append({**base, 'epoch': e['epoch'], 'stage': label, 'start_ns': str(start), 'end_ns': str(finish), 'elapsed_seconds': elapsed, 'recorded_operation_or_transaction_union_seconds': covered, 'coordination_or_uninstrumented_residual_seconds': elapsed - covered, 'semantics': 'Disjoint union plus residual equals raw measured interval; operation labels are inclusive views, not additive. Actual local clock overhead separately reported; virtual seconds are never added.'})
    summary = []
    grouped = collections.defaultdict(list)
    metrics = ['primary_validation_and_recovery_elapsed_seconds', 'recipient_specific_delivery_elapsed_seconds', 'submission_seconds', 'submission_gas', 'submission_transactions', 'submission_calldata', 'delivery_gas', 'delivery_transactions', 'delivery_calldata', 'first_epoch_L_all_seconds', 'first_subscriber_seconds', 'all_subscribers_seconds', 'first_initial_utilization_seconds', 'all_initial_utilization_seconds', 'cumulative_post_collection_active_seconds', 'unique_published_application_bytes', 'unique_logical_objects', 'retrieved_application_bytes', 'retrieval_count']
    for t in trials:
        for metric in metrics:
            grouped[t['experiment_id'], t['configuration_id'], t['path'], metric].append(t)
    for (exp, cfg, path, metric), ts in grouped.items():
        summary.append({'experiment_id': exp, 'configuration_id': cfg, 'path': path, 'NRP': ts[0]['NRP'], 'NS': ts[0]['NS'], 'NE': ts[0]['NE'], 'rows_per_epoch': ts[0]['rows'], 'columns': ts[0]['columns'], 'NDP_per_publisher_per_epoch': ts[0]['rows'] * ts[0]['columns'], 'total_NDP_per_publisher': ts[0]['rows'] * ts[0]['columns'] * ts[0]['NE'], 'metric': metric, 'unit': 'gas' if metric.endswith('_gas') else 'bytes' if 'bytes' in metric or 'calldata' in metric else 'count' if metric.endswith(('_transactions', '_count', '_objects')) else 'seconds', **stat([t[metric] for t in ts]), 'attempted': sum((c['configuration_id'] == cfg and c['path'] == path and (c['status'] not in ('PENDING', 'RUNNING')) and (c['trial_kind'] == 'MEASURED') for c in configs)), 'completed': len(ts), 'source_trial_ids': [t['trial_id'] for t in ts]})
    coverage = []
    for exp, cfg, path in sorted({(c['experiment_id'], c['configuration_id'], c['path']) for c in configs if c['trial_kind'] == 'MEASURED'}):
        rows = [c for c in configs if c['configuration_id'] == cfg and c['path'] == path and (c['trial_kind'] == 'MEASURED')]
        completed = sum((c['status'] == 'COMPLETED' for c in rows))
        failed = sum((c['status'] in ['GAS_LIMIT_FAILURE', 'FAILED'] for c in rows))
        coverage.append({'experiment_id': exp, 'configuration_id': cfg, 'path': path, 'planned': len(rows), 'attempted': completed + failed, 'completed': completed, 'retained_failures': failed, 'pending': len(rows) - completed - failed})
        if completed == 0:
            summary.append({'experiment_id': exp, 'configuration_id': cfg, 'path': path, 'NRP': rows[0]['NRP'], 'NS': rows[0]['NS'], 'NE': rows[0]['NE'], 'metric': 'No successful complete utilization path; see retained failures/partial submission', 'n': 0, 'mean': 'UNAVAILABLE', 'median': 'UNAVAILABLE', 'Q1': 'UNAVAILABLE', 'Q3': 'UNAVAILABLE', 'IQR': 'UNAVAILABLE', 'minimum': 'UNAVAILABLE', 'maximum': 'UNAVAILABLE', 'attempted': failed, 'completed': 0, 'source_trial_ids': [c['trial_id'] for c in rows]})
    paired = []
    for exp, cfg in sorted({(t['experiment_id'], t['configuration_id']) for t in trials}):
        left = {t['seed']: t for t in trials if t['configuration_id'] == cfg and t['path'] == 'HDVS'}
        right_path = 'TPV-D' if exp == 'RQ4-scalability' else 'MOCV'
        right = {t['seed']: t for t in trials if t['configuration_id'] == cfg and t['path'] == right_path}
        seeds = sorted(set(left) & set(right))
        if seeds:
            for metric in metrics:
                paired.append({'experiment_id': exp, 'configuration_id': cfg, 'comparison': 'HDVS minus ' + right_path, 'metric': metric, 'unit': 'gas' if metric.endswith('_gas') else 'bytes' if 'bytes' in metric or 'calldata' in metric else 'count' if metric.endswith(('_transactions', '_count', '_objects')) else 'seconds', **stat([left[seed][metric] - right[seed][metric] for seed in seeds]), 'paired_seeds': seeds, 'trial_pairs': [[left[seed]['trial_id'], right[seed]['trial_id']] for seed in seeds], 'interpretation': 'Within-seed differences before aggregation; no unmatched or failed path imputation'})
    opgroup = collections.defaultdict(list)
    for o in operations:
        opgroup[o['trial_id'], o.get('operation'), o['family']].append(o)
    optotals = []
    for (tid, op, family), vs in opgroup.items():
        v = vs[0]
        optotals.append({k: v[k] for k in ['trial_id', 'experiment_id', 'configuration_id', 'path', 'NRP', 'NS', 'NE']} | {'operation': op, 'family': family, 'count': len(vs), 'accumulated_operation_seconds': sum((x['duration_seconds'] for x in vs)), 'semantics': 'Accumulated operation work; inclusive/nested/concurrent; not elapsed stage latency', 'source_references': [x.get('source_reference') for x in vs]})
    ipfs_totals = []
    ig = collections.defaultdict(list)
    for v in resources:
        if v['kind'] == 'ipfs' and 'seconds' in v:
            ig[v['trial_id'], v['operation'], v.get('stage'), v.get('role')].append(v)
    for (tid, op, stage, role), vs in ig.items():
        v = vs[0]
        ipfs_totals.append({k: v[k] for k in ['trial_id', 'experiment_id', 'configuration_id', 'path', 'NRP', 'NS', 'NE']} | {'operation': op, 'stage': stage, 'role': role, 'count': len(vs), 'accumulated_seconds': sum((x['seconds'] for x in vs)), 'application_bytes': sum((x.get('content_bytes', 0) or 0 for x in vs)), 'semantics': 'Accumulated native local Kubo operation service times; not additive to enclosing publication/retrieval spans; not Internet latency'})
    ipfs_stats = []
    igs = collections.defaultdict(list)
    for v in ipfs_totals:
        igs[v['experiment_id'], v['configuration_id'], v['path'], v['operation'], v['stage'], v['role']].append(v)
    for (exp, cfg, path, op, stage, role), vs in igs.items():
        ipfs_stats.append({'experiment_id': exp, 'configuration_id': cfg, 'path': path, 'operation': op, 'stage': stage, 'role': role, 'unit': 'accumulated local service seconds/trial', **stat([v['accumulated_seconds'] for v in vs]), 'count_mean': statistics.mean((v['count'] for v in vs)), 'source_trial_ids': [v['trial_id'] for v in vs]})
    opstats = []
    og = collections.defaultdict(list)
    for v in optotals:
        og[v['experiment_id'], v['configuration_id'], v['path'], v['family'], v['operation']].append(v)
    for (exp, cfg, path, family, op), vs in og.items():
        opstats.append({'experiment_id': exp, 'configuration_id': cfg, 'path': path, 'family': family, 'operation': op, 'unit': 'accumulated operation seconds/trial (nonadditive)', **stat([v['accumulated_operation_seconds'] for v in vs]), 'count_mean': statistics.mean((v['count'] for v in vs)), 'source_trial_ids': [v['trial_id'] for v in vs]})
    sessions = jl(META / 'sessions.jsonl')
    elapsed = sum((s.get('campaign_elapsed_seconds', 0) for s in sessions))
    measured_failures = [f for f in failures if f['trial_kind'] == 'MEASURED']
    counts = collections.Counter((t['experiment_id'] for t in trials))
    status = 'COMPLETE_WITH_RETAINED_FAILURES' if len(trials) + len({f['trial_id'] for f in measured_failures}) == 260 and measured_failures else 'PASS' if len(trials) == 260 else 'INCOMPLETE'
    result = {'status': status, 'completed_observations': dict(counts), 'observation_coverage': coverage, 'planned': {'RQ4-scalability': 180, 'RQ4-epoch-schedules': 80}, 'completed_epochs': len(epochs), 'warmups_completed': sum((v['status'] == 'COMPLETED' and v['trial_kind'] == 'WARMUP' for v in configs)), 'warmup_failures': sum((v['trial_kind'] == 'WARMUP' and v['status'] == 'GAS_LIMIT_FAILURE' for v in configs)), 'prescribed_warmups': 26, 'measured_failure_trials': len({f['trial_id'] for f in measured_failures}), 'remaining_unattempted_or_interrupted': 260 - len(trials) - len({f['trial_id'] for f in measured_failures}), 'campaign_execution_seconds': elapsed, 'execution_stage_seconds': dict(sum((collections.Counter({v['experiment_id'] + (' / warmup' if v['warmup'] else ' / measured'): v.get('elapsed_seconds', 0)}) for v in ledger if v['status'] != 'RUNNING'), collections.Counter())), 'statistics': summary, 'paired_comparisons': paired, 'operation_statistics': opstats, 'IPFS_operation_statistics': ipfs_stats, 'failures': failures, 'limitations': ['Single local Kubo/Ganache and simulated enclave; no Internet/public-chain latency claim', 'Accumulated operation timers are not additive elapsed stage times', 'MOCV schedules use prescribed reference cap; failures are actual feasibility outcomes', 'No compatible RQ3 reuse: different seeds/profile/boundaries'], 'source_manifest': read(META / 'approval.json')['runner_source_sha256'], 'orchestration_sha256': sha(ROOT / 'scripts/run_formal_rq4.py'), 'extraction_sha256': sha(Path(__file__)), 'partial_submission_observations': partial}
    dump(R / 'RQ4_execution_summary.json', result)
