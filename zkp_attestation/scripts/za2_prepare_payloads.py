"""ZA2 ONLY: prepare canonical original and key-mutated journals; no EVM calls."""
import argparse,hashlib,json,secrets
from pathlib import Path
from eth_abi import decode,encode
from eth_keys import keys

def main():
    p=argparse.ArgumentParser();p.add_argument('--authorized-za2',action='store_true');a=p.parse_args()
    if not a.authorized_za2:p.error('Run only after separate ZA2 authorization')
    root=Path(__file__).resolve().parents[1]
    source=root/'upstream/zkp-tee-tutorial/modules/01-aws-nitro/sample_proof.json'
    artifact=source.read_bytes()
    assert hashlib.sha256(artifact).hexdigest()=='100e60d1400f6cac71e2aab70b589149653182a7d0abe9a3d0efcdf06d8fc8f2'
    d=json.loads(artifact);proof=bytes.fromhex(d['onchain_proof'][2:]);j=bytes.fromhex(d['raw_proof']['journal'][2:])
    schema='(uint8,uint8,uint64,bytes32[],bytes,bytes,bytes,(uint64,(bytes32,bytes16))[],string)'
    original=decode([schema],j)[0];assert encode([schema],[original])==j
    assert original[6] and len(original[6])==139
    private=keys.PrivateKey(secrets.token_bytes(32));raw=private.public_key.to_bytes()
    # Preserve the sample's ASCII wrapper/length; this is a byte-binding test,
    # not a claim that its historical internal point representation is canonical.
    replacement=b'PublicKey('+(raw[:32][::-1]+raw[32:][::-1]).hex().encode()+b')'
    del private
    cases={'A_original':original}
    for name,key in [('B_replacement_key',replacement),('C_one_bit_key',bytes([original[6][0]^1])+original[6][1:])]:
        v=list(original);v[6]=key;v=tuple(v)
        assert all(v[i]==original[i] for i in range(len(v)) if i!=6)
        cases[name]=v
    out=root/'artifacts/za2/payloads'
    out.mkdir(parents=True,exist_ok=False)
    manifest={'source_sha256':hashlib.sha256(artifact).hexdigest(),'program_id':d['program_id'],'proof_sha256':hashlib.sha256(proof).hexdigest(),'proof_bytes':len(proof),'cases':{}}
    (out/'proof.hex').write_text(d['onchain_proof']+'\n')
    (out/'program_id.json').write_text(json.dumps(d['program_id'],indent=2))
    for name,v in cases.items():
        b=encode([schema],[v]);assert decode([schema],b)[0]==v
        (out/(name+'.hex')).write_text('0x'+b.hex()+'\n')
        manifest['cases'][name]={'journal_sha256':hashlib.sha256(b).hexdigest(),'public_key_hex':v[6].hex(),'key_length':len(v[6]),'journal_length':len(b),'only_public_key_changed':all(v[i]==original[i] for i in range(len(v)) if i!=6),'byte_differences':sum(x!=y for x,y in zip(j,b)),'bit_differences':sum((x^y).bit_count() for x,y in zip(j,b))}
    assert manifest['cases']['C_one_bit_key']['bit_differences']==1
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(out)
if __name__=='__main__':main()
