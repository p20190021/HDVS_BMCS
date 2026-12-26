"""Read the single requested native development execution; no sweep/repeated protocol run."""
import json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'src'))
FOLDER=ROOT/'results/development/phase4_6A/TPV/QuaEva_A1/quaeva-six-workers-serialization/attempt-001'

def test_native_quaeva_numerical_and_crypto_evidence():
    d=json.loads((FOLDER/'execution.json').read_text());m=d['measurements'];assert d['status']=='PASS'
    assert m['primary_evaluations']==1 and m['onchain_result_transactions']==m['payment_transactions']==0
    assert m['ingress_ciphertext_objects']==m['egress_ciphertext_objects']==6
    assert len({x['reference'] for x in d['submission_events']})==6 and len(d['submission_events'])==6
    assert all(x['canonical_local_receipt'] for x in d['submission_events'])
    assert d['numerical_outputs']['acceptance']==d['independent_reference']['acceptance'] and d['numerical_outputs']['scores']==d['independent_reference']['scores']
    assert d['original_recovery_hashes']==d['independent_reference']['original_hashes'] and d['application_value']==d['independent_reference']['application_value']
    assert len(d['negative_checks'])==14 and all(x['status']=='PASS' for x in d['negative_checks'])
    assert d['no_plaintext_host_interface']['ingress_ciphertexts_only'] and d['no_plaintext_host_interface']['egress_ciphertexts_only']
    setup=json.loads((FOLDER/'public_setup.json').read_text());pids=setup['role_process_ids'];assert len(set(pids.values()))==4 and not setup['hardware_attestation']

def test_actual_measurement_boundaries_and_frozen_files():
    rows=[json.loads(line) for p in FOLDER.glob('records-*.jsonl') for line in p.read_text().splitlines()]
    ops=[r for r in rows if r['kind']=='operation' and r.get('status')=='SUCCESS']
    for name in ['publisher_HPKE_encryption','publisher_signing','enclave_publisher_signature_verification','enclave_HPKE_decryption','enclave_requester_HPKE_reencryption','requester_HPKE_decryption']:
        assert sum(r['operation']==name for r in ops)==6,name
    assert sum(r['operation']=='enclave_Algorithm1' for r in ops)==1
    tx=[r for r in rows if r['kind']=='transaction'];assert sum(r['receipt_status']==0 for r in tx)==1
    assert all(r['gas_allowance']<=16777216 for r in tx)
    ipfs=[r for r in rows if r['kind']=='ipfs'];assert sum(r['operation']=='block/put' for r in ipfs)==6 and sum(r['operation']=='block/get' for r in ipfs)==6
    assert all(r['success'] for r in ipfs)
    ipc=[r for r in rows if r['kind']=='ipc'];assert any(r['operation']=='evaluate' and r['sent_serialized_bytes']>0 for r in ipc) and any(r['operation']=='consume' and r['received_serialized_bytes']>0 for r in ipc)
    primary=next(r for r in ipc if r['operation']=='evaluate' and r['status']=='SUCCESS')
    decode=next(r for r in sorted(rows,key=lambda x:x['at_ns']) if r['kind']=='ipc_serialization' and r['operation']=='role_decode_evaluate')
    assert primary['sent_serialized_bytes']==decode['serialized_bytes']
    assert any(r['kind']=='ipc_forwarding' and r['operation']=='host_pipe_write_consume' for r in rows)
    for item in json.loads((ROOT/'archive/source_changes/phase4_6A/production_before.json').read_text()):assert hashlib.sha256((ROOT/item['path']).read_bytes()).hexdigest()==item['sha256']
    for item in json.loads((ROOT/'archive/source_changes/phase4_6A/preserved_comparison_before.json').read_text()):assert hashlib.sha256((ROOT/item['path']).read_bytes()).hexdigest()==item['sha256']
