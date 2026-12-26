"""Run one isolated process group with sampled aggregate resource stop gates."""
import os, sys, signal, subprocess, time, json, shutil
from pathlib import Path
R=Path('/local-home/hdvs-bmcs-v4e-zkp-attestation/za3')
W=Path('local-home/HDVS_Workspace/HDVS_BMCS_V4E/zkp_attestation')
L=W/'logs/za3'; name=sys.argv[1]; command=sys.argv[2:]; G=1024**3
def mem():
    return {x.split(':')[0]:int(x.split()[1])*1024 for x in Path('/proc/meminfo').read_text().splitlines() if len(x.split())>2 and x.split()[1].isdigit()}
def host():
    samples=sorted((L/'host_samples').glob('*.json'))
    x=json.loads((samples[-1] if samples else L/'host_latest.json').read_text()); assert time.time()-x['unix_time']<20,'Host watcher stale'; return x
assert mem()['MemAvailable']>=8*G
assert host()['available_physical']>=20*G
assert shutil.disk_usage('/mnt/c').free>=100*G
start=time.monotonic(); peak=0; minimum=None; stop=None; peak_swap=0
cgroup=None; cgroup_note='not attempted'
try:
    parent=Path('/sys/fs/cgroup/memory')
    if (parent/'memory.limit_in_bytes').exists():
        cgroup=parent/('hdvs-za3-'+name+'-'+str(os.getpid()))
        cgroup.mkdir()
        (cgroup/'memory.limit_in_bytes').write_text(str(32*G))
        if (cgroup/'memory.memsw.limit_in_bytes').exists():
            (cgroup/'memory.memsw.limit_in_bytes').write_text(str(32*G))
        cgroup_note='private cgroup-v1 32 GiB memory limit; no parent/shared settings changed'
except OSError as e:
    cgroup_note='private cgroup unavailable: '+str(e)
    if cgroup is not None:
        try:cgroup.rmdir()
        except OSError:pass
    cgroup=None
def enter_group():
    if cgroup is not None:(cgroup/'cgroup.procs').write_text(str(os.getpid()))
with (L/(name+'.stdout.txt')).open('w') as out,(L/(name+'.stderr.txt')).open('w') as err,(L/(name+'.resources.jsonl')).open('w') as log:
    p=subprocess.Popen(command,stdout=out,stderr=err,start_new_session=True,preexec_fn=enter_group)
    (R/(name+'.pid')).write_text(str(p.pid))
    while p.poll() is None:
        rows=[]
        for d in Path('/proc').iterdir():
            if not d.name.isdigit():continue
            try:
                s=(d/'stat').read_text(); a=s[s.rfind(')')+2:].split()
                if int(a[2])==p.pid: rows.append({'pid':int(d.name),'rss':int(a[21])*os.sysconf('SC_PAGE_SIZE'),'cpu_ticks':int(a[11])+int(a[12])})
            except (OSError,ValueError,IndexError): pass
        rss=sum(x['rss'] for x in rows); m=mem(); peak=max(peak,rss); minimum=min(minimum or m['MemAvailable'],m['MemAvailable'])
        swap=m['SwapTotal']-m['SwapFree'];peak_swap=max(peak_swap,swap)
        row={'elapsed_seconds':time.monotonic()-start,'unix_time':time.time(),'tree_rss_sum_bytes':rss,'processes':rows,'wsl_available_bytes':m['MemAvailable'],'swap_used_bytes':swap,'disk_free_bytes':shutil.disk_usage('/mnt/c').free,'native_disk_free_bytes':shutil.disk_usage(R).free}
        try: row['host']=host()
        except Exception as e: stop=str(e)
        if rss>=32*G: stop='32 GiB aggregate process-group RSS ceiling'
        if m['MemAvailable']<8*G: stop='8 GiB WSL headroom gate'
        if 'host' in row and row['host']['available_physical']<20*G: stop='20 GiB host headroom gate'
        if min(row['disk_free_bytes'],row['native_disk_free_bytes'])<100*G: stop='100 GiB disk headroom gate'
        if (L/'stop_requested').exists():stop='Explicit stop request'
        log.write(json.dumps(row)+'\n');log.flush()
        if stop:
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
            break
        time.sleep(1)
    rc=p.wait()
summary={'command':command,'exit_code':rc,'elapsed_seconds':time.monotonic()-start,'peak_sampled_tree_rss_sum_bytes':peak,'minimum_sampled_wsl_available':minimum,'maximum_sampled_swap_used':peak_swap,'stop_reason':stop,'method':'1-second process-group RSS sum including native FFI/subprocesses; shared pages may be counted twice. See cgroup_control for kernel enforcement.','cgroup_control':cgroup_note}
if cgroup is not None:
    for key in ['memory.max_usage_in_bytes','memory.failcnt','memory.oom_control']:
        summary[key]=(cgroup/key).read_text().strip()
    try:cgroup.rmdir()
    except OSError as e:summary['cgroup_cleanup_note']=str(e)
(L/(name+'.summary.json')).write_text(json.dumps(summary,indent=2)); print(json.dumps(summary));sys.exit(rc if rc>=0 else 1)
