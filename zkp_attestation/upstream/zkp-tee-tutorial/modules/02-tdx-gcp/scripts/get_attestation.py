#!/usr/bin/env python3
"""
TDX Attestation Generator for GCP
Generates a TDX quote using the configfs-tsm interface.

Usage:
    sudo python3 get_attestation.py > quote.hex
    sudo python3 get_attestation.py --report-data "0x$(printf '0%.0s' {1..128})"
    sudo python3 get_attestation.py --binary > quote.bin

Requirements:
    - Linux kernel 6.7+ with configfs-tsm support
    - Running on a TDX-enabled VM (GCP c3-standard with TDX)
    - Root privileges (for configfs access)
"""

import os
import sys
import argparse


def find_tsm_entry():
    """Find an available TSM report entry."""
    base_path = '/sys/kernel/config/tsm/report'

    if not os.path.exists(base_path):
        raise RuntimeError(
            f"TSM interface not found at {base_path}. "
            "Are you running on a TDX VM with kernel 6.7+?"
        )

    # Try existing entries first
    for i in range(10):
        entry = os.path.join(base_path, f'entry{i}')
        if os.path.exists(entry):
            return entry

    raise RuntimeError("No TSM report entries found")


def get_tdx_quote(report_data: bytes) -> bytes:
    """Get TDX quote using configfs-tsm interface."""
    if len(report_data) != 64:
        raise ValueError("Report data must be exactly 64 bytes")

    entry = find_tsm_entry()

    # Write report data (inblob)
    inblob_path = os.path.join(entry, 'inblob')
    with open(inblob_path, 'wb') as f:
        f.write(report_data)

    # Read generation to trigger quote generation
    gen_path = os.path.join(entry, 'generation')
    with open(gen_path, 'r') as f:
        _ = f.read()

    # Read the quote (outblob)
    outblob_path = os.path.join(entry, 'outblob')
    with open(outblob_path, 'rb') as f:
        quote = f.read()

    return quote


def main():
    parser = argparse.ArgumentParser(
        description='Generate TDX attestation quote using configfs-tsm'
    )
    parser.add_argument(
        '--report-data', type=str, default=None,
        help='64-byte report data as hex string (with or without 0x prefix)'
    )
    parser.add_argument(
        '--binary', action='store_true',
        help='Output as binary (default is hex)'
    )
    args = parser.parse_args()

    # Prepare report data
    if args.report_data:
        rd = args.report_data.removeprefix('0x')
        report_data = bytes.fromhex(rd)
        if len(report_data) < 64:
            report_data = report_data + b'\x00' * (64 - len(report_data))
        elif len(report_data) > 64:
            report_data = report_data[:64]
    else:
        report_data = b'\x00' * 64

    try:
        quote = get_tdx_quote(report_data)
    except PermissionError:
        print("Error: Permission denied. Run with sudo.", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    # Output
    if args.binary:
        sys.stdout.buffer.write(quote)
    else:
        print(quote.hex())

    # Print info to stderr
    print(f"Generated TDX quote: {len(quote)} bytes", file=sys.stderr)


if __name__ == '__main__':
    main()
