#!/bin/bash
# Build CLI tools for macOS
# Run from repository root: ./scripts/build-macos.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
BUILD_DIR="${BUILD_DIR:-/tmp/zkp-builds}"

# Detect architecture
ARCH=$(uname -m)
case "$ARCH" in
    x86_64)
        BIN_DIR="$REPO_ROOT/bin/darwin-x86_64"
        ;;
    arm64)
        BIN_DIR="$REPO_ROOT/bin/darwin-arm64"
        ;;
    *)
        echo "Error: Unsupported architecture: $ARCH"
        exit 1
        ;;
esac

echo "Building for macOS $ARCH..."
echo "Build directory: $BUILD_DIR"
echo "Binary output: $BIN_DIR"
echo ""

mkdir -p "$BUILD_DIR"
mkdir -p "$BIN_DIR"

# Check prerequisites
if ! command -v cargo &> /dev/null; then
    echo "Error: Rust/Cargo not found. Install from https://rustup.rs/"
    exit 1
fi

# Build automata-dcap
echo "=== Building automata-dcap ==="
cd "$BUILD_DIR"
if [ ! -d "automata-dcap-attestation" ]; then
    git clone --recurse-submodules https://github.com/automata-network/automata-dcap-attestation.git
fi
cd automata-dcap-attestation/rust-crates
git pull --recurse-submodules || true
cargo build --release --package automata-dcap-cli --no-default-features --features sp1
cp target/release/automata-dcap "$BIN_DIR/"
echo "✓ automata-dcap built successfully"
echo ""

# Build nitro-attest-cli
echo "=== Building nitro-attest-cli ==="
cd "$BUILD_DIR"
if [ ! -d "aws-nitro-enclave-attestation" ]; then
    git clone https://github.com/automata-network/aws-nitro-enclave-attestation.git
fi
cd aws-nitro-enclave-attestation
git pull || true
cargo build --release --package nitro-attest-cli --no-default-features --features sp1
cp target/release/nitro-attest-cli "$BIN_DIR/"
echo "✓ nitro-attest-cli built successfully"
echo ""

echo "=== Build Complete ==="
echo "Binaries installed to: $BIN_DIR"
ls -la "$BIN_DIR"
