"""Durable local continuation of the already-running ZA3 job; never starts proving."""
from pathlib import Path
import subprocess,sys,os,time,json,datetime,socket,traceback
R=Path(__file__).resolve().parents[2];L=R/'logs/za3';O=R/'results/za3';A=R/'artifacts/za3'
S=R/'scripts/za3';P=A/'prove_memory_bounded';state=L/'continuation_state.json'
linux='local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation/scripts/za3/'
hidden=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
lock=L/'continuation.lock'
with lock.open('x') as f:f.write(str(os.getpid()))
def load(p):return json.loads(p.read_text(encoding='utf8'))
def update(stage,**extra):
 d={'updated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'windows_pid':os.getpid(),'stage':stage,'starts_proving':False,**extra}
 state.write_text(json.dumps(d,indent=2),encoding='utf8')
 with (L/'continuation_events.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(d)+'\n')
def run(name,command):
 with (L/(name+'.stdout.txt')).open('w',encoding='utf8') as out,(L/(name+'.stderr.txt')).open('w',encoding='utf8') as err:
  rc=subprocess.run(command,stdout=out,stderr=err,creationflags=hidden).returncode
 update(name,command=command,exit_code=rc)
 if rc:raise RuntimeError(f'{name} exited {rc}; inspect retained logs')
def refresh():
 subprocess.run([sys.executable,'-B',str(S/'refresh_reports.py')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=hidden,check=True)
node=None;node_started=False
try:
 update('WATCHING_EXISTING_PROOF',linux_proving_pid=362,proof_output=str(P))
 while not (L/'prove_memory_bounded.summary.json').exists():
  refresh()
  time.sleep(45)
 summary=load(L/'prove_memory_bounded.summary.json')
 if summary['exit_code']!=0:
  refresh();update('PROOF_TERMINATED_REQUIRES_REVIEW',summary=summary)
  sys.exit(2)
 metadata=load(P/'metadata.json')
 assert metadata['proof_generated'] and metadata['sdk_verified']
 assert metadata['program_vk']=='0x00643c7149cf335e7ec9d3f3301e69658a7f0ef2bc7546509c257ed8809f28e1'
 assert (P/'proof.evm.bin').read_bytes()[:4].hex()=='4388a21c'
 update('SDK_PROOF_VERIFIED',metadata=metadata)
 existing=load(O/'verification_results.json') if (O/'verification_results.json').exists() else {}
 if existing.get('final_positive_control') and existing.get('nitro_result')==0:
  update('EXISTING_CHAIN_RESULTS_REUSED')
 else:
  assert not (O/'deployment_results.json').exists(),'Partial chain deployment exists; review rather than deploy duplicates'
  with socket.socket() as sock:
   assert sock.connect_ex(('127.0.0.1',18547))!=0,'Windows port already in use; do not disturb it'
  update('STARTING_DEDICATED_ANVIL')
  node=subprocess.Popen(['wsl','-d','C3BTCZKP','--','bash',linux+'start_anvil.sh'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=hidden)
  for _ in range(60):
   if node.poll() is not None:raise RuntimeError(f'Anvil launcher exited {node.returncode}')
   with socket.socket() as sock:
    if sock.connect_ex(('127.0.0.1',18547))==0:node_started=True;break
   time.sleep(1)
  assert node_started,'Dedicated Anvil startup timeout'
  update('EXECUTING_ORIGINAL_V6_VERIFICATION')
  run('chain_execution',[sys.executable,'-B',str(S/'verify_chain.py'),'--authorized-za3','--proof-dir','prove_memory_bounded'])
  verification=load(O/'verification_results.json');security=load(O/'security_test_results.json')
  assert verification['sp1_verified'] and verification['nitro_result']==0 and verification['final_positive_control']
  assert len(security)==4 and all(x['error']=='ProofInvalid' for x in security)
  update('CHAIN_AND_LIMITED_SECURITY_PASSED',negative_transactions=len(security))
finally:
 if node_started:
  try:run('chain_shutdown',['wsl','-d','C3BTCZKP','--','bash',linux+'stop_anvil.sh'])
  except Exception:
   update('CHAIN_SHUTDOWN_REQUIRES_REVIEW',error=traceback.format_exc())
   raise
 if node is not None:
  try:node.wait(timeout=20)
  except subprocess.TimeoutExpired:pass
try:
 refresh()
 update('EXPERIMENT_COMPLETE_FINAL_AUDIT_PENDING',next_operation='Consolidate artifact metadata, final preservation/manifest and reports; no further proving or ZA4.')
 print('ZA3 generated-proof SDK, original SP1/Nitro and limited key-binding experiments completed. Final audit pending.')
except Exception:
 update('CONTINUATION_REQUIRES_REVIEW',error=traceback.format_exc())
 raise
