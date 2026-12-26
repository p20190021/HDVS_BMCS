"""Resolve installable tools through PATH or explicit environment variables."""
import os
import shutil

def solc():
    value = os.environ.get('SOLC_BINARY') or shutil.which('solc')
    if not value:
        raise RuntimeError('solc 0.8.30 required: install it and add solc to PATH, or set SOLC_BINARY')
    return value

def configure_rpc_timeout():
    """Retain the accepted extended-execution HTTP wait budget; timers remain measured."""
    from web3 import HTTPProvider
    if getattr(HTTPProvider,'_hdvs_timeout_configured',False):return
    original=HTTPProvider.__init__
    def init(self,*args,**kwargs):
        request=dict(kwargs.pop('request_kwargs',{}) or {});request['timeout']=600
        return original(self,*args,request_kwargs=request,**kwargs)
    HTTPProvider.__init__=init
    HTTPProvider._hdvs_timeout_configured=True
