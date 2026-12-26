"""Focused direct-contract development isolation; no historical deployment fixture."""
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
@pytest.fixture(autouse=True)
def isolated(fn_isolation):pass
