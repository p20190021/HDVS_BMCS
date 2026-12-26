"""Durable reserve-before-encrypt counter; separate handle survives process restart.
Missing/corrupt journal or mismatched store handle fails closed. Never recreate a
journal for a retained key. Hostile rollback/cloning requires external antirollback
storage; software SQLite is not a sealing/rollback-proof service.
"""
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import secrets
from eth_utils import keccak


@dataclass(frozen=True)
class KeyHandle:
    store_id: str
    key_id: bytes


class NonceStore:
    @classmethod
    def create(cls,path):
        path=Path(path)
        # Exclusive provisioning prevents accidental replacement of existing history.
        with path.open('xb'):
            pass
        con=sqlite3.connect(str(path))
        try:
            con.execute('PRAGMA synchronous=FULL')
            con.execute('CREATE TABLE identity (id TEXT NOT NULL)')
            con.execute('INSERT INTO identity VALUES (?)',(secrets.token_hex(32),))
            con.execute('CREATE TABLE counters (key_id BLOB PRIMARY KEY, next INTEGER NOT NULL CHECK(next>=0))')
            con.commit()
        finally:con.close()
        return cls(path)

    def __init__(self,path):
        self.path=Path(path).resolve()
        con=self._connect()
        try:
            rows=con.execute('SELECT id FROM identity').fetchall()
            if len(rows)!=1:raise ValueError("invalid nonce store")
            self.store_id=rows[0][0]
        finally:con.close()

    def _connect(self):
        con=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,timeout=30)
        con.execute('PRAGMA synchronous=FULL')
        return con

    def register_fresh_key(self,key):
        """Call once at first provisioning, never to resume a retained key.
        Persist the returned store-bound handle with the encryption key context.
        """
        if len(key)!=32:raise ValueError("AES256 key required")
        kid=keccak(b'HDVS_NONCE_KEY'+key)
        con=self._connect()
        try:
            con.execute('BEGIN IMMEDIATE')
            if con.execute('SELECT id FROM identity').fetchone()[0]!=self.store_id:raise ValueError("replaced nonce journal")
            con.execute('INSERT INTO counters VALUES (?,0)',(kid,))
            con.commit()
        finally:con.close()
        return KeyHandle(self.store_id,kid)

    def reserve(self,key,handle):
        if len(key)!=32 or handle.store_id!=self.store_id or handle.key_id!=keccak(b'HDVS_NONCE_KEY'+key):
            raise ValueError("key/journal context mismatch")
        con=self._connect()
        try:
            con.execute('BEGIN IMMEDIATE')
            if con.execute('SELECT id FROM identity').fetchone()[0]!=handle.store_id:raise ValueError("replaced nonce journal")
            row=con.execute('SELECT next FROM counters WHERE key_id=?',(handle.key_id,)).fetchone()
            if row is None or not 0<=row[0]<2**63-1:raise ValueError("unknown/exhausted nonce key")
            counter=row[0]
            con.execute('UPDATE counters SET next=? WHERE key_id=?',(counter+1,handle.key_id))
            con.commit()  # Durable reservation BEFORE caller can encrypt; a crash burns the value.
        finally:con.close()
        return counter.to_bytes(12,'big')
