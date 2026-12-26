# Attestation Hoster

Minimal HTTP server for hosting attestation documents. Useful when the TEE and proof generator are on different machines.

## Endpoints

- `GET /health` - Health check
- `GET /attestation` - Get stored attestation (binary)
- `POST /attestation` - Store attestation (binary body)

## Usage

```bash
# Build and run
cargo build --release
./target/release/attestation-hoster

# From TEE: upload attestation
curl -X POST --data-binary @attestation.bin http://localhost:8080/attestation

# From proof generator: download attestation
curl http://localhost:8080/attestation > attestation.bin
```
