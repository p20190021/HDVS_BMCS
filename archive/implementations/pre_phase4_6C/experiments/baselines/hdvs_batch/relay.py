"""Local publisher-to-SP ciphertext IPC. SP has no decryption keys or plaintext API."""
import socket,struct,threading
from enclave.wire import loads,dumps
from crypto.reports import Header
from .evidence import authenticate

def read_exact(sock,n):
    result=bytearray()
    while len(result)<n:
        part=sock.recv(n-len(result))
        if not part:raise ValueError('incomplete SP frame')
        result.extend(part)
    return bytes(result)

class Collector:
    def __init__(self,setup,epoch,rec):
        self.setup=setup;self.epoch=epoch;self.rec=rec;self.received=[];self.failure=None;self.sender,self.receiver=socket.socketpair()
        self.thread=threading.Thread(target=self.collect);self.thread.start()
    def collect(self):
        try:
            for expected in self.setup.publishers:
                length=struct.unpack('!I',read_exact(self.receiver,4))[0]
                if length>40_000_000:raise ValueError('aggregate/report resource bound')
                packet=loads(read_exact(self.receiver,length).decode('utf8'));p,blob,hd,hc,sig=packet
                if p!=expected:raise ValueError('publisher attribution/order')
                header=Header(self.setup.task,self.setup.attempt,self.epoch[0],p,self.epoch[5],self.epoch[6])
                with self.rec.context(stage='Data_Submission',role='SP',actor=p),self.rec.span('SP_authenticate_publisher'):
                    authenticate(header,blob,hd,hc,sig)
                self.received.append(packet);self.receiver.sendall(b'1')
        except Exception as exc:self.failure=exc;self.receiver.close()
    def send(self,packet):
        data=dumps(packet).encode('utf8');p=packet[0]
        with self.rec.context(stage='Data_Submission',role='publisher',actor=p),self.rec.span('publisher_direct_SP_forward'):
            self.sender.sendall(struct.pack('!I',len(data))+data)
        self.rec.emit('transfer_size',operation='publisher_direct_SP_forward',actor=p,serialized_bytes=len(data)+4,ciphertext_bytes=len(packet[1]),scope='Actual local socketpair framing, not network latency')
        if read_exact(self.sender,1)!=b'1':raise ValueError('SP authentication failed')
    def close(self):
        self.thread.join(timeout=10);self.sender.close();self.receiver.close()
        if self.failure:raise self.failure
