"""Shared content-storage contract; LocalCAS is a development fixture, not IPFS."""
from typing import Protocol
from protocol.evidence import LocalCAS, EvidenceUnavailable, ContentMismatch, cid_for, check_cid


class ContentStorage(Protocol):
    def put(self, canonical_bytes: bytes) -> bytes: ...
    def get(self, reference: bytes) -> bytes: ...


def retrieve(store: ContentStorage, reference: bytes) -> bytes:
    check_cid(reference)
    data = store.get(reference)
    if not isinstance(data, bytes) or cid_for(data) != reference:
        raise ContentMismatch('content integrity mismatch')
    return data


class IPFSStorage:
    """Minimal Kubo raw-block RPC adapter. Local node only; not a public gateway."""
    def __init__(self, endpoint, timeout=15, events=None):
        from urllib.parse import urlparse
        value=urlparse(endpoint)
        if value.scheme!='http' or value.hostname not in ('127.0.0.1','localhost','::1') or value.username or value.password:
            raise ValueError('controlled local Kubo API required')
        self.endpoint=endpoint.rstrip('/')+'/api/v0/';self.timeout=timeout;self.events=events if events is not None else []

    def _post(self, command, query=None, data=b'', content_type=None, content_bytes=None, expected_cid=None):
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        from urllib.error import URLError
        url=self.endpoint+command+('?' + urlencode(query) if query else '')
        headers={'Content-Type':content_type} if content_type else {}
        import time,json
        start=time.perf_counter();event={'operation':command,'started_at':start,'content_bytes':content_bytes,'cid':expected_cid or (query or {}).get('arg'),'success':False,'scope':'single native local Kubo service; no inter-peer or Internet latency'}
        try:
            with urlopen(Request(url,data=data,headers=headers,method='POST'),timeout=self.timeout) as response:
                blob=response.read(40_000_001)
            if len(blob)>40_000_000:raise EvidenceUnavailable('oversized Kubo response')
            event.update(success=True,response_bytes=len(blob))
            if command=='block/get':event.update(content_bytes=len(blob),integrity_verified=self._text(cid_for(blob))==expected_cid)
            elif command=='block/put':event['integrity_verified']=json.loads(blob)['Key']==expected_cid
            elif command=='pin/ls':event['pin_confirmed']=(query or {}).get('arg') in json.loads(blob).get('Keys',{})
            return blob
        except (URLError,TimeoutError,OSError) as exc:
            event['error']=type(exc).__name__;raise EvidenceUnavailable('Kubo operation unavailable') from exc
        finally:
            event['seconds']=time.perf_counter()-start;self.events.append(event)

    @staticmethod
    def _text(reference):
        import base64
        check_cid(reference)
        return 'b'+base64.b32encode(reference).decode().lower().rstrip('=')

    def put(self, canonical_bytes):
        import json,secrets,base64
        if not isinstance(canonical_bytes,bytes) or len(canonical_bytes)>2*1024*1024:
            raise ValueError('raw-block profile requires at most 2 MiB for standard Bitswap transfer')
        boundary='hdvs-'+secrets.token_hex(16)
        body=('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="evidence"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()+canonical_bytes+('\r\n--'+boundary+'--\r\n').encode()
        result=json.loads(self._post('block/put',{'cid-codec':'raw','mhtype':'sha2-256','pin':'false'},body,'multipart/form-data; boundary='+boundary,content_bytes=len(canonical_bytes),expected_cid=self._text(cid_for(canonical_bytes))))
        text=result['Key']
        if not text.startswith('b'):raise EvidenceUnavailable('unexpected Kubo CID encoding')
        raw=base64.b32decode(text[1:].upper()+'='*((-len(text[1:]))%8))
        if raw!=cid_for(canonical_bytes):raise ContentMismatch('published Kubo CID mismatch')
        self._post('pin/add',{'arg':text})
        pins=json.loads(self._post('pin/ls',{'arg':text,'type':'all'}))
        if text not in pins.get('Keys',{}):raise EvidenceUnavailable('publication was not pinned')
        return raw

    def get(self, reference):
        value=self._post('block/get',{'arg':self._text(reference)},expected_cid=self._text(reference))
        if cid_for(value)!=reference:raise ContentMismatch('Kubo response differs from authoritative CID')
        return value

    def node_info(self):
        import json
        version=json.loads(self._post('version'));identity=json.loads(self._post('id'))
        return {'version':version,'peer_id':identity['ID'],'addresses':identity.get('Addresses',[]),'api':self.endpoint,'scope':'single native offline node; local RPC operations only'}
