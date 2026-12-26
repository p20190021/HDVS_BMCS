"""Run existing Brownie checks with a workspace-owned cache, never user-global writes."""
import sys,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
import brownie._config as config
config.DATA_FOLDER=ROOT/'tools/tmp/phase4_6C_brownie'
config.DATA_FOLDER.mkdir(parents=True,exist_ok=True)
config._make_data_folders(config.DATA_FOLDER)
os.environ.setdefault('HDVS_CHECK_OUTPUT','archive/source_changes/phase4_6C/checks')
import shutil
from reproduction.runtime import solc
solcx_path=ROOT/'tools/solcx'
solcx_target=solcx_path/'solc-v0.8.30'
if os.name=='nt': solcx_target=solcx_target/'solc.exe'
solcx_target.parent.mkdir(parents=True,exist_ok=True)
if not solcx_target.exists(): shutil.copy2(solc(),solcx_target)
os.environ['SOLCX_BINARY_PATH']=str(solcx_path)
os.environ.pop('PYTEST_DISABLE_PLUGIN_AUTOLOAD',None)
from brownie._cli import test
sys.argv=['brownie','test',*sys.argv[1:]]
test.main()
