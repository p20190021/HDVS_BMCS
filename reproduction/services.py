"""Repository-owned local services; existing services are never stopped or reconfigured."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]

def open_port(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.5):return True
    except OSError:return False

@contextmanager
def local_services():
    children=[];owned_ports=[];env=os.environ.copy();flags={'cwd':ROOT,'env':env,'stdout':subprocess.DEVNULL,'stderr':subprocess.DEVNULL}
    if os.name=='nt':flags['creationflags']=subprocess.CREATE_NO_WINDOW
    try:
        command=json.loads(env['GANACHE_COMMAND_JSON']) if env.get('GANACHE_COMMAND_JSON') else [shutil.which('ganache') or shutil.which('ganache-cli') or 'ganache']
        for port,limit in [(18546,12000000),(18547,30000000),(18548,220000000)]:
            if open_port(port):continue
            args=command+['--server.host','127.0.0.1','--server.port',str(port),'--chain.chainId','1337','--chain.hardfork','shanghai','--miner.blockGasLimit',str(limit),'--wallet.totalAccounts','100','--wallet.defaultBalance','1000000','--logging.quiet']
            if port==18548:args+=['--miner.defaultGasPrice','20000000']
            if os.name=='nt' and Path(command[0]).suffix.lower() in ['.cmd','.bat']:
                args=[env.get('COMSPEC','cmd.exe'),'/d','/c',subprocess.list2cmdline(args)]
            try:children.append(subprocess.Popen(args,**flags));owned_ports.append(port)
            except FileNotFoundError:pass
        if not open_port(15001):
            ipfs=env.get('IPFS_BINARY') or shutil.which('ipfs')
            if ipfs:
                env['IPFS_PATH']=str(ROOT/'tools/tmp/reproduction-ipfs')
                cfg=Path(env['IPFS_PATH'])/'config'
                if not cfg.exists():
                    cfg.parent.parent.mkdir(parents=True,exist_ok=True)
                    subprocess.run([ipfs,'init','--profile=test'],check=True,**flags)
                    subprocess.run([ipfs,'config','Addresses.API','/ip4/127.0.0.1/tcp/15001'],check=True,**flags)
                    subprocess.run([ipfs,'config','Addresses.Gateway','/ip4/127.0.0.1/tcp/15002'],check=True,**flags)
                children.append(subprocess.Popen([ipfs,'daemon','--offline'],**flags))
        deadline=time.monotonic()+15
        while children and time.monotonic()<deadline and not all(open_port(p) for p in [18546,18547,18548,15001]):time.sleep(.25)
        # Retained RQ3 fee-collateral correction: excluded empty-block preparation.
        from urllib.request import Request,urlopen
        for port in owned_ports:
            if not open_port(port):continue
            for i in range(64):
                # Ganache processes batched mine requests concurrently; await each block.
                data=json.dumps({'jsonrpc':'2.0','id':i,'method':'evm_mine','params':[]}).encode()
                with urlopen(Request(f'http://127.0.0.1:{port}',data=data,headers={'Content-Type':'application/json'}),timeout=15) as response:
                    result=json.loads(response.read());assert 'error' not in result
        yield
    finally:
        for p in children:
            if p.poll() is None:p.terminate()
        for p in children:
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill()
