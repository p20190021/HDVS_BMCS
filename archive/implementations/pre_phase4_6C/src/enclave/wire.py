"""Restricted public-data JSON IPC. No pickle, private-key or GroupKey transport."""
import dataclasses
import importlib
import json

TYPES=set()  # Finalized IPC uses public dict/list/tuple/bytes only; no legacy objects.


def encode(value):
    if value is None or type(value) in (str,int,bool):return value
    if isinstance(value,bytes):return {'$bytes':value.hex()}
    if isinstance(value,tuple):return {'$tuple':[encode(v) for v in value]}
    if isinstance(value,list):return [encode(v) for v in value]
    if dataclasses.is_dataclass(value):
        name=type(value).__module__+'.'+type(value).__name__
        if name not in TYPES:raise ValueError('private/unsupported IPC object')
        return {'$type':name,'fields':{f.name:encode(getattr(value,f.name)) for f in dataclasses.fields(value)}}
    if isinstance(value,dict) and all(type(k)==str for k in value):return {k:encode(v) for k,v in value.items()}
    raise ValueError('unsupported IPC value')


def decode(value):
    if isinstance(value,list):return [decode(v) for v in value]
    if isinstance(value,dict):
        if set(value)=={'$bytes'}:return bytes.fromhex(value['$bytes'])
        if set(value)=={'$tuple'}:return tuple(decode(v) for v in value['$tuple'])
        if set(value)=={'$type','fields'}:
            if value['$type'] not in TYPES:raise ValueError('unapproved IPC type')
            module,name=value['$type'].rsplit('.',1);cls=getattr(importlib.import_module(module),name)
            return cls(**{k:decode(v) for k,v in value['fields'].items()})
        return {k:decode(v) for k,v in value.items()}
    return value


def dumps(value):return json.dumps(encode(value),separators=(',',':'))
def loads(value):return decode(json.loads(value))
