"""Instrumentation around the unchanged native Kubo adapter."""
from protocol.storage import IPFSStorage
from protocol.evidence import cid_for
from .records import CURRENT

def category(records):
    stage=CURRENT.get().get('stage');path=records.identity.get('experimental_path')
    if path=='TPV-D' and stage=='primary':return 'TPV_D_ingress'
    if path=='TPV-D' and stage=='deliver_recipient':return 'TPV_D_egress'
    if stage in ('task_gdh_accept','verify_key_dispute','group_generation','formation'):return 'GDH_public_information'
    return stage or 'infrastructure_or_unspecified'

class Events(list):
    def __init__(self,records,mirror=None):super().__init__();self.records=records;self.mirror=mirror
    def append(self,value):
        super().append(value)
        if self.mirror is not None:self.mirror.append(value)
        self.records.emit('ipfs',**value,object_category=category(self.records),recipient_context=CURRENT.get().get('actor'),cache_condition='local retained/pinned content; no cold-cache assertion',application_bytes=value.get('content_bytes'),network_transport_bytes=None)

class MeasuredStorage(IPFSStorage):
    def __init__(self,endpoint,records,events=None):
        self.records=records;super().__init__(endpoint,events=Events(records,events))
    def put(self,blob):
        ref=super().put(blob)
        self.records.emit('object',operation='published',object_category=category(self.records),recipient_context=CURRENT.get().get('actor'),cid=self._text(ref),unique_object_id=ref.hex(),stored_application_bytes=len(blob),retrieved_application_bytes=0,status='SUCCESS');return ref
    def get(self,ref):
        blob=super().get(ref)
        self.records.emit('object',operation='retrieved',object_category=category(self.records),recipient_context=CURRENT.get().get('actor'),cid=self._text(ref),unique_object_id=ref.hex(),stored_application_bytes=0,retrieved_application_bytes=len(blob),integrity_verified=cid_for(blob)==ref,status='SUCCESS');return blob
