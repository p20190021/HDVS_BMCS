"""Results-only RQ3 export and compact review; never dispatches experiments."""
import sys, json, time, statistics, collections, hashlib, zipfile, shutil, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'scripts')]
from experiments.readiness import campaign
from experiments.instrumentation.aggregation import quantile
from experiments.instrumentation.export import write_workbook
from eth_utils import keccak
from eth_abi import decode
RAW = ROOT / 'results/formal/phase4_7-v0.9'
OUT = ROOT / 'results/formal/RQ3'
META = ROOT / 'results/manifests/formal_RQ3'

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def dump(p, v):
    Path(p).write_text(json.dumps(v, indent=2) + '\n', encoding='utf-8')

def stats(v):
    v = list(v)
    q1, q3 = (quantile(v, 0.25), quantile(v, 0.75))
    return dict(n=len(v), mean=statistics.mean(v), median=statistics.median(v), Q1=q1, Q3=q3, IQR=q3 - q1, minimum=min(v), maximum=max(v))

def table(rows, empty=('status',)):
    cols = list(dict.fromkeys((k for r in rows for k in r))) or list(empty)
    return [cols] + [[r.get(k, 'N/A') for k in cols] for r in rows]

def records(folder):
    return [{**json.loads(l), 'source_record_reference': str(p.relative_to(ROOT)) + ':' + str(i)} for p in sorted(folder.glob('records-*.jsonl')) for i, l in enumerate(p.read_text().splitlines(), 1)]

def merge(xs):
    result = []
    for a, b in sorted(xs):
        if b <= a:
            continue
        if result and a <= result[-1][1]:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result

def span_size(xs):
    return sum((b - a for a, b in merge(xs)))

def summarize(trials):
    groups = collections.defaultdict(list)
    for r in trials:
        groups[r['experiment_id'], r['configuration_id'], r['path']].append(r)
    metrics = ['validation_gas', 'validation_transactions', 'maximum_transaction_gas', 'validation_calldata_bytes', 'active_validation_seconds', 'actual_elapsed_seconds', 'excluded_clock_seconds', 'transaction_receipt_union_seconds', 'other_active_workflow_seconds', 'actual_claims', 'ordinary_finalizations', 'atomic_adjudications']
    return [dict(experiment_id=e, configuration_id=c, path=p, NRP=rows[0]['NRP'], NS=rows[0]['NS'], NE=rows[0]['NE'], matrix_columns=rows[0]['matrix_columns'], adjudication_percent=rows[0]['adjudication_percent'], attempted=len(rows), completed=len(rows), failed=0, rows=rows[0]['rows'], NDP_per_publisher_per_epoch=rows[0]['rows'] * rows[0]['matrix_columns'], NDP_total_per_publisher=rows[0]['rows'] * rows[0]['matrix_columns'] * rows[0]['NE'], metrics={k: stats((r[k] for r in rows)) for k in metrics}, source_trial_ids=[r['trial_id'] for r in rows]) for (e, c, p), rows in sorted(groups.items())]

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    catalog = campaign.load()
    planned = [r for r in catalog['trials'] if r['RQ'] == 'RQ3']
    trials = []
    epochs = []
    txs = []
    workflow = []
    failures = []
    feas = []
    configs = []
    components = []
    evidence = []
    attempts = []
    warmups = []
    for row in [r for r in catalog['warmups'] + planned if r['RQ'] == 'RQ3']:
        ident = campaign.identity(row)
        trial = RAW / ident['architecture'] / ident['experimental_path'] / ident['run_id']
        done = trial / 'complete.json'
        negative = trial / 'reference_failure_complete.json'
        for folder in sorted(trial.glob('attempt-*')):
            state = json.loads((folder / 'status.json').read_text()) if (folder / 'status.json').exists() else {'status': 'INTERRUPTED'}
            attempts.append(dict(trial_id=row['trial_id'], trial_kind=row['trial_kind'], attempt=folder.name, status=state['status'], source=folder.relative_to(ROOT).as_posix()))
            if state['status'] != 'SUCCESS':
                detail = json.loads((folder / 'failure.json').read_text()) if (folder / 'failure.json').exists() else {}
                failures.append({'trial_id': row['trial_id'], 'trial_kind': row['trial_kind'], 'attempt': folder.name, 'status': state['status'], **detail, 'source': folder.relative_to(ROOT).as_posix()})
        if row['trial_kind'] == 'WARMUP':
            warmups.append(dict(trial_id=row['trial_id'], completed=done.exists()))
            continue
        if not done.exists() and (not negative.exists()):
            continue
        complete = json.loads((done if done.exists() else negative).read_text())
        folder = trial / complete.get('successful_attempt', complete.get('failed_attempt'))
        meta = json.loads((folder / 'identity.json').read_text())
        raw = records(folder)
        cfg = meta['configuration'].get('workload', meta['configuration'].get('configuration', meta['configuration']))
        cfg = {**cfg.get('experimental_configuration', {}), **cfg}
        path = row['architecture']
        base = dict(trial_id=row['trial_id'], experiment_id=row['experiment_id'], configuration_id=row['configuration_id'], path=path, status='GAS_LIMIT_FAILURE' if negative.exists() else 'SUCCESS', seed=meta['dataset_seed'], NRP=cfg['publishers'], NS=cfg['subscribers'], NE=cfg['epochs'], matrix_columns=cfg['columns'], rows=cfg['rows'], adjudication_percent=cfg.get('adjudication_percent', 0), profile=meta.get('profile', 'UNAVAILABLE'), source_sha256=meta['source']['sha256'], source=folder.relative_to(ROOT).as_posix())
        configs.append(dict(**base, configuration=cfg))
        valid = [r for r in raw if campaign.validation_transaction(r, path) and r.get('gas_used') is not None]
        for r in raw:
            if r['kind'] == 'transaction':
                txs.append({**base, **{k: r.get(k) for k in ['epoch', 'operation', 'transaction_hash', 'receipt_status', 'gas_used', 'gas_allowance', 'calldata_bytes', 'block_gas_limit', 'start_ns', 'end_ns', 'source_record_reference']}, 'validation_stage': campaign.validation_transaction(r, path)})
        if negative.exists():
            failed = next((r for r in reversed(raw) if r['kind'] == 'transaction'), {})
            feas.append({**base, 'actual_constrained_status': 'GAS_LIMIT_FAILURE', 'selected_extended_max_gas': cfg.get('selected_extended_max_gas'), 'selected_source_trial_id': cfg.get('selected_source_trial_id'), 'transaction_cap': 16777216, 'block_gas_limit': 30000000, 'failing_operation': failed.get('operation'), 'transaction_hash': failed.get('transaction_hash'), 'receipt_record_reference': failed.get('source_record_reference'), 'gas_used': failed.get('gas_used'), 'receipt_status': failed.get('receipt_status'), 'failure_source': str((folder / 'failure.json').relative_to(ROOT))})
            evidence.append(folder)
            continue
        d = json.loads((folder / 'execution.json').read_text())
        assert d['status'] == 'PASS'
        receipt_inputs = {}
        if path.startswith('HDVS') or path == 'TPV-V':
            for f in folder.glob('*receipts.jsonl'):
                for line in f.read_text().splitlines():
                    receipt = json.loads(line)
                    receipt_inputs[receipt['receipt']['transactionHash'].removeprefix('0x')] = receipt['transaction']['input']
        outs = d['outputs']
        assert len(outs) == cfg['epochs']
        for o in outs:
            actual = o.get('output', o)
            ref = o.get('independent_reference', o.get('reference', {}))
            ref = ref.get('expected', ref)
            assert actual['acceptance'] == ref['acceptance'] and actual['scores'] == ref['scores']
        per = []
        for e in range(cfg['epochs']):
            frozen = next((r for r in raw if r['kind'] == 'milestone' and r['operation'] == 'evidence_frozen' and (r.get('epoch') == e)))
            terminal = next((r for r in raw if r['kind'] == 'milestone' and r['operation'] == 'terminal_result' and (r.get('epoch') == e)))
            start, end = (frozen['at_ns'], terminal['at_ns'])
            assert end > start
            etx = [r for r in valid if r.get('start_ns') is not None and start <= r['start_ns'] and (r['end_ns'] <= end)]
            expected = 2 if path.startswith('HDVS') else 1
            assert len(etx) == expected and all((r['receipt_status'] == 1 for r in etx)), (base['trial_id'], e, len(etx))
            endpoint = max(etx, key=lambda r: r['end_ns'])
            end = endpoint['end_ns']
            clocks = [(max(start, r['start_ns']), min(end, r['end_ns'])) for r in raw if r['kind'] == 'clock' and r.get('start_ns') is not None and (r['end_ns'] > start) and (r['start_ns'] < end)]
            excluded = span_size(clocks)
            txunion = span_size([(r['start_ns'], r['end_ns']) for r in etx])
            assert txunion <= end - start - excluded
            ms = d['milestones'][e]
            elapsed = (end - start) / 1000000000.0
            active = (end - start - excluded) / 1000000000.0
            v = {**base, 'epoch': e, 'validation_gas': sum((r['gas_used'] for r in etx)), 'validation_transactions': len(etx), 'maximum_transaction_gas': max((r['gas_used'] for r in etx)), 'validation_calldata_bytes': sum((r['calldata_bytes'] for r in etx)), 'active_validation_seconds': active, 'actual_elapsed_seconds': elapsed, 'excluded_clock_seconds': excluded / 1000000000.0, 'transaction_receipt_union_seconds': txunion / 1000000000.0, 'other_active_workflow_seconds': active - txunion / 1000000000.0, 'legacy_runner_active_seconds': ms['active_validation_seconds'], 'corrected': bool(ms.get('corrected', False)), 'reference_agreement': True, 'start_ns': start, 'end_ns': end, 'boundary': 'recorded frozen-evidence availability to actual terminal transaction receipt; actual logical-clock intervals excluded only from active time', 'source_start': frozen['source_record_reference'], 'source_terminal': terminal['source_record_reference']}
            assert abs(v['active_validation_seconds'] - v['transaction_receipt_union_seconds'] - v['other_active_workflow_seconds']) < 1e-08
            v.update(boundary='recorded frozen-evidence availability/validation preparation to actual terminal transaction receipt; actual clock/idle intervals excluded only from active time', source_terminal=endpoint['source_record_reference'], terminal_output_access_marker_ns=terminal['at_ns'])
            actual = outs[e].get('output', outs[e])
            ref = outs[e].get('independent_reference', outs[e].get('reference', {}))
            ref = ref.get('expected', ref)
            v.update(terminal_acceptance=actual['acceptance'], terminal_scores=actual['scores'], terminal_flags=actual.get('flags', 'N/A'), independent_reference_sha256=hashlib.sha256(json.dumps({k: ref[k] for k in ['acceptance', 'scores']}, sort_keys=True).encode()).hexdigest())
            if path == 'TPV-V':
                payload = receipt_inputs[endpoint['transaction_hash'].removeprefix('0x')]
                decoded = decode(['uint256', 'bytes', 'bytes', 'bytes'], bytes.fromhex(payload[10:]))
                assert decoded[0] == e
                v['terminal_invalidity_bytes_hex'] = '0x' + decoded[2].hex()
                v['terminal_flags'] = 'Recorded as exact invalidity bytes from authenticated result transaction'
            epochs.append(v)
            per.append(v)
            for r in raw:
                if r['kind'] in ('milestone', 'clock', 'span', 'ipfs') and start <= r['at_ns'] <= end:
                    workflow.append({**base, **r, 'scope': 'existing operation/event within primary window; inclusive views are not additive'})
            for r in etx:
                operation = r['operation']
                if path.startswith('HDVS'):
                    selector = receipt_inputs[r['transaction_hash'].removeprefix('0x')][:10]
                    functions = {'0x' + keccak(text=s)[:4].hex(): n for s, n in [('uploadResult(uint64,uint256,bytes)', 'subscriber_claim'), ('adjudicate(uint64,uint256,bytes,bytes)', 'atomic_adjudication'), ('finalizeEpoch(uint256)', 'ordinary_finalization')]}
                    assert selector in functions, (r['transaction_hash'], selector)
                    operation = functions[selector]
                    if operation != 'subscriber_claim':
                        assert (operation == 'atomic_adjudication') == v['corrected']
                components.append({**base, 'epoch': e, 'operation': operation, 'original_observer_label': r['operation'], 'gas_used': r['gas_used'], 'calldata_bytes': r['calldata_bytes'], 'transaction_hash': r['transaction_hash'], 'submit_to_receipt_seconds': r['submit_to_receipt_seconds'], 'source_record_reference': r['source_record_reference']})
        for i, event in enumerate(d.get('events', [])):
            workflow.append({**base, **event, 'kind': 'existing_application_event', 'scope': 'raw existing application timing; not added to elapsed workflow', 'source_record_reference': str((folder / 'execution.json').relative_to(ROOT)) + f'#events/{i}'})
        for worker in d.get('worker_events', []):
            for i, event in enumerate(worker.get('events', [])):
                workflow.append({**base, **event, 'epoch': worker['epoch'], 'kind': 'existing_worker_event', 'scope': 'existing worker diagnostic; not added to elapsed workflow', 'source_record_reference': str((folder / 'execution.json').relative_to(ROOT)) + f'#worker_events/{worker['epoch']}/events/{i}'})
        task = {**base, **{k: sum((r[k] for r in per)) for k in ['validation_gas', 'validation_transactions', 'validation_calldata_bytes', 'active_validation_seconds', 'actual_elapsed_seconds', 'excluded_clock_seconds', 'transaction_receipt_union_seconds', 'other_active_workflow_seconds']}, 'maximum_transaction_gas': max((r['maximum_transaction_gas'] for r in per)), 'actual_corrected_epochs': [r['epoch'] for r in per if r['corrected']], 'reference_agreement': True, 'actual_protocol_verifications': d.get('mandatory_verifications', 'N/A'), 'classification': 'MEASURED; task totals sum actual chronological epochs, not extrapolated costs'}
        operations = collections.Counter((r['operation'] for r in components if r['trial_id'] == base['trial_id']))
        task.update(actual_claims=operations['subscriber_claim'], ordinary_finalizations=operations['ordinary_finalization'], atomic_adjudications=operations['atomic_adjudication'])
        if path.startswith('HDVS'):
            task['cohort_sha256'] = cfg['cohort_sha256']
        else:
            request = sorted((RAW / '_dispatch' / row['trial_id']).glob('request-*.json'))[-1]
            task['cohort_sha256'] = [hashlib.sha256(json.dumps(c).encode()).hexdigest() for c in json.loads(request.read_text())['cohorts']]
        if cfg['epochs'] == 20:
            order = list(range(20))
            random.Random(base['seed'] + 810000).shuffle(order)
            task.update(permutation_seed=base['seed'] + 810000, mismatch_permutation=order if path == 'HDVS' else 'N/A (baseline has no subscriber-claim misconduct)', epoch_ids=[r['epoch'] for r in per])
            if path == 'HDVS':
                assert task['actual_corrected_epochs'] == sorted(order[:base['adjudication_percent'] // 5])
        if path.startswith('HDVS'):
            assert d['mandatory_verifications'] == cfg['epochs'] == d['worker']['validation_runs']
            task['actual_protocol_verifications'] = d['worker']['validation_runs']
        if cfg['epochs'] == 20 and path == 'HDVS':
            assert len(task['actual_corrected_epochs']) == cfg.get('adjudication_percent', 0) * 20 // 100
        trials.append(task)
        if row['experiment_id'] == 'RQ3-reference-confirmations':
            feas.append({**base, 'actual_constrained_status': 'PASS', 'selected_extended_max_gas': cfg.get('selected_extended_max_gas'), 'selected_source_trial_id': cfg.get('selected_source_trial_id'), 'transaction_cap': 16777216, 'block_gas_limit': 30000000, 'maximum_transaction_gas': task['maximum_transaction_gas'], 'transaction_hashes': [v['transaction_hash'] for v in valid], 'receipt_record_references': [v['source_record_reference'] for v in valid]})
    p0 = {r['seed']: r for r in trials if r['experiment_id'] == 'RQ3-adjudication-HDVS' and r['adjudication_percent'] == 0}
    for r in trials:
        if r['experiment_id'] == 'RQ3-adjudication-HDVS' and r['seed'] in p0:
            r.update(incremental_validation_gas_vs_p0=r['validation_gas'] - p0[r['seed']]['validation_gas'], paired_p0_trial_id=p0[r['seed']]['trial_id'])
    paired = collections.defaultdict(list)
    for r in trials:
        if r['experiment_id'] == 'RQ3-scalability':
            paired['E4', r['NRP'], r['matrix_columns'], r['seed']].append(r)
        elif r['NE'] == 20:
            paired['E5', r['seed']].append(r)
    for rows in paired.values():
        assert len({tuple(r['cohort_sha256']) for r in rows}) == 1, 'Paired cohorts differ'
    for r in feas:
        candidates = [t for t in trials if t['experiment_id'] == 'RQ3-scalability' and (t['NRP'], t['NS'], t['matrix_columns'], t['path']) == (r['NRP'], r['NS'], r['matrix_columns'], r['path'])]
        assert len(candidates) == 10
        chosen = max(candidates, key=lambda t: (t['maximum_transaction_gas'], -t['seed']))
        assert r['seed'] == chosen['seed'] and r['selected_source_trial_id'] == chosen['trial_id'] and (r['selected_extended_max_gas'] == chosen['maximum_transaction_gas'])
    summary = summarize([r for r in trials if r['experiment_id'] != 'RQ3-reference-confirmations'])
    function_totals = collections.defaultdict(lambda: collections.Counter())
    for r in components:
        function_totals[r['experiment_id'], r['configuration_id'], r['path'], r['operation']][r['trial_id']] += r['gas_used']
    function_summary = [dict(experiment_id=e, configuration_id=c, path=p, operation=o, metric='full validation transaction gas', **stats(values.values()), source_trial_ids=list(values), additivity='Arithmetic means of disjoint function totals add; independent component medians need not add.') for (e, c, p, o), values in sorted(function_totals.items())]
    workflow_summary = [{**{k: v for k, v in r.items() if k != 'metrics'}, 'component': k, 'unit': 'seconds', **r['metrics'][k], 'additivity': 'Transaction receipt interval union + other active workflow = active workflow in each trial; means add. Other active work is not isolated computation.'} for r in summary for k in ['transaction_receipt_union_seconds', 'other_active_workflow_seconds']]
    figures = {n: [] for n in ['E4a_Volume_Gas', 'E4b_Publishers_Gas', 'E4c_Volume_Time', 'E4d_Publishers_Time', 'E5a_Rate_Gas', 'E5b_Rate_Time']}
    feasibility_table = []
    for nrp, ncol in [(6, 10), (6, 50), (6, 200), (12, 50), (18, 50), (24, 50), (30, 50)]:
        ft = {'NRP': nrp, 'NDP_per_publisher_per_epoch': 5 * ncol}
        for path in ['MOCV', 'TPV-V', 'HDVS-M', 'HDVS-A']:
            r = next((r for r in feas if (r['NRP'], r['matrix_columns'], r['path']) == (nrp, ncol, path)), None)
            ft[path] = f'{r['selected_extended_max_gas'] / 1000000.0:.6f} M gas; {r['actual_constrained_status']}' if r else 'UNAVAILABLE'
        feasibility_table.append(ft)
    for r in summary:
        for metric, unit, suffix in [('validation_gas', 'gas', 'Gas'), ('active_validation_seconds', 's/task', 'Time')]:
            base = {k: v for k, v in r.items() if k not in ['metrics']}
            base.update(metric=metric, unit=unit, **r['metrics'][metric])
            base['attempted'] = r['completed']
            if r['experiment_id'] == 'RQ3-scalability':
                base['unit'] = 'gas/epoch' if metric == 'validation_gas' else 's/epoch'
                if r['NRP'] == 6:
                    figures['E4' + ('a_Volume_Gas' if suffix == 'Gas' else 'c_Volume_Time')].append(base)
                if r['matrix_columns'] == 50:
                    figures['E4' + ('b_Publishers_Gas' if suffix == 'Gas' else 'd_Publishers_Time')].append(base)
            elif r['experiment_id'] == 'RQ3-adjudication-HDVS':
                base['unit'] = 'gas/task' if metric == 'validation_gas' else 's/task'
                figures['E5' + ('a_Rate_Gas' if suffix == 'Gas' else 'b_Rate_Time')].append(base)
            else:
                base['unit'] = 'gas/task' if metric == 'validation_gas' else 's/task'
                for rate in [0, 5, 25, 50, 100]:
                    figures['E5' + ('a_Rate_Gas' if suffix == 'Gas' else 'b_Rate_Time')].append({**base, 'adjudication_percent': rate, 'reference_reused': True})
    counts = collections.Counter((r['experiment_id'] for r in trials))
    expected = {'RQ3-scalability': 280, 'RQ3-adjudication-HDVS': 50, 'RQ3-adjudication-references': 20}
    done = all((counts[k] == v for k, v in expected.items())) and len(feas) == 28 and all((r['completed'] for r in warmups))
    history = [json.loads(l) for l in (META / 'stage_history.jsonl').read_text().splitlines()] if (META / 'stage_history.jsonl').exists() else []
    result = {'status': 'PASS' if done else 'INCOMPLETE', 'counts': dict(counts), 'planned': expected, 'constrained_confirmations': {'completed': len(feas), 'pass': sum((r['actual_constrained_status'] == 'PASS' for r in feas)), 'gas_limit_failures': sum((r['actual_constrained_status'] != 'PASS' for r in feas))}, 'measured_mixed_epoch_paths': sum((r['NE'] for r in trials if r['NE'] == 20)), 'warmups': warmups, 'retained_failures': failures, 'statistics': summary, 'stage_execution': history, 'campaign_session_seconds': sum((json.loads(l).get('campaign_elapsed_seconds', 0) for l in (META / 'sessions.jsonl').read_text().splitlines())), 'timing_boundary': 'Primary active workflow is measured frozen-evidence to actual terminal transaction receipt minus actual clock/idle intervals; legacy narrower helper timings retained separately. No overlapping actor durations summed as elapsed.', 'components': 'Receipt interval union plus other active workflow partitions measured active interval. The remainder includes computation, authentication, IPFS/RPC/IPC and coordination; it is not isolated cryptographic computation.', 'qualifications': ['Simulated enclave application', 'single local Kubo/Ganache', 'Shanghai cap-enforced approximation, not native Fusaka', 'extended local: 200M transaction/220M block; reference: 16,777,216/30M', 'local fee collateral correction retained with initial failed warmup; no production or admission-rule changes']}
    sessions = [json.loads(l) for l in (META / 'sessions.jsonl').read_text().splitlines()]
    result['campaign_wall_span_seconds'] = (max((r.get('utc_end_ns', r.get('utc_start_ns', 0)) for r in sessions)) - min((r['utc_start_ns'] for r in sessions if 'utc_start_ns' in r))) / 1000000000.0
    stage_seconds = collections.Counter()
    for event in history:
        stage_seconds[event['experiment'] + (' / warmup' if event['warmup'] else ' / measured-or-confirmation')] += event['elapsed_seconds']
    result['stage_execution_seconds'] = dict(stage_seconds)
    result['feasibility_records'] = feas
    result['largest_successfully_confirmed_sampled_points'] = {}
    for path in ['MOCV', 'TPV-V', 'HDVS-M', 'HDVS-A']:
        good = [r for r in feas if r['path'] == path and r['actual_constrained_status'] == 'PASS']
        result['largest_successfully_confirmed_sampled_points'][path] = {}
        for sweep, rows, key in [('sensing_volume', [r for r in good if r['NRP'] == 6], lambda r: r['matrix_columns']), ('publisher_count', [r for r in good if r['matrix_columns'] == 50], lambda r: r['NRP'])]:
            r = max(rows, key=key) if rows else None
            result['largest_successfully_confirmed_sampled_points'][path][sweep] = {'NRP': r['NRP'], 'NDP_per_publisher': 5 * r['matrix_columns']} if r else 'UNAVAILABLE'
    dump(OUT / 'RQ3_execution_summary.json', result)
