#!/usr/bin/env python3

"""
CHOMP v0.3.0-dev - BINARY RECON
Radtel RT-860G offline binary analysis.

No serial communication.
No radio writes.
No modification of original binary files.
"""

import hashlib
import json
import argparse

from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent


RECORD_SIZE = 48
CHANNEL_COUNT = 1024
NAME_OFFSET = 32
NAME_LENGTH = 16


def hex_dump(data, width=16):

    for offset in range(0, len(data), width):

        chunk = data[offset:offset + width]

        hex_values = " ".join(f"{b:02X}" for b in chunk)

        ascii_values = "".join(
            chr(b) if 32 <= b <= 126 else "."
            for b in chunk
        )

        print(
            f"  {offset:04X}  "
            f"{hex_values:<47}  "
            f"|{ascii_values}|"
        )


def decode_name(record):

    raw = record[
        NAME_OFFSET:NAME_OFFSET + NAME_LENGTH
    ]

    raw = raw.split(b"\x00", 1)[0]
    raw = raw.rstrip(b"\xFF")

    return raw.decode(
        "gbk", errors="replace"
    ).strip()


def verify_file(path, expected_hash):

    data = path.read_bytes()

    actual = hashlib.sha256(data).hexdigest()

    if actual != expected_hash:
        raise RuntimeError(
            f"SHA256 mismatch: {path.name}"
        )

    print(
        f"[PASS] {path.name:<20} "
        f"{len(data):>9,} bytes"
    )

    return data


def profile_region(name, data):

    counts = Counter(data)
    total = len(data)

    print()
    print(f"[REGION] {name.upper()}")
    print(f"  Size:          {total:,} bytes")
    print(f"  Unique bytes:  {len(counts)}")
    print(f"  FF bytes:      {counts[255]:,}")
    print(f"  00 bytes:      {counts[0]:,}")

    print(
        f"  FF percentage: "
        f"{counts[255] / total * 100:.2f}%"
    )

    print(
        f"  00 percentage: "
        f"{counts[0] / total * 100:.2f}%"
    )

    print("  Most common values:")

    for value, count in counts.most_common(8):
        print(f"    0x{value:02X}: {count:,}")


def analyze_channels(data):

    if len(data) != RECORD_SIZE * CHANNEL_COUNT:
        raise RuntimeError(
            "Unexpected channel database size"
        )

    all_ff = 0
    all_zero = 0
    candidates = 0

    column_values = [
        Counter() for _ in range(RECORD_SIZE)
    ]

    print()
    print("=" * 64)
    print("CHANNEL DATABASE RECONNAISSANCE")
    print("=" * 64)

    for index in range(CHANNEL_COUNT):

        offset = index * RECORD_SIZE
        record = data[offset:offset + RECORD_SIZE]

        if record == b"\xFF" * RECORD_SIZE:
            all_ff += 1
            continue

        if record == b"\x00" * RECORD_SIZE:
            all_zero += 1
            continue

        candidates += 1

        for i, value in enumerate(record):
            column_values[i][value] += 1

        name = decode_name(record)

        print()
        print("-" * 64)

        print(
            f"[CANDIDATE CHANNEL {index + 1:04d}] "
            f"{name!r}"
        )

        print(f"  File offset: 0x{offset:05X}")

        print(
            f"  Bytes 00-03: "
            f"{record[0:4].hex(' ').upper()}"
        )

        print(
            f"  Bytes 04-07: "
            f"{record[4:8].hex(' ').upper()}"
        )

        print("  Raw record:")

        hex_dump(record)

    print()
    print("=" * 64)
    print("CHANNEL SUMMARY")
    print("=" * 64)

    print(f"Total slots:          {CHANNEL_COUNT}")
    print(f"All-FF records:       {all_ff}")
    print(f"All-zero records:     {all_zero}")
    print(f"Candidate records:    {candidates}")

    print()
    print("PARAMETER BYTE DISTRIBUTION")
    print("-" * 64)

    for offset, counts in enumerate(column_values):

        values = " ".join(
            f"{value:02X}({count})"
            for value, count in counts.most_common(5)
        )

        print(
            f"Offset 0x{offset:02X} | "
            f"Unique: {len(counts):3d} | "
            f"{values}"
        )


def main():

    parser = argparse.ArgumentParser(
        description="CHOMP offline binary reconnaissance"
    )

    parser.add_argument(
        "--backup",
        type=Path,
        required=True
    )

    args = parser.parse_args()

    print("=" * 64)
    print("CHOMP v0.3.0-dev - BINARY RECON")
    print("RADTEL RT-860G | OFFLINE ANALYSIS")
    print("=" * 64)

    manifest = json.loads(
        (args.backup / "manifest.json").read_text()
    )

    regions = {}

    for name, metadata in manifest["regions"].items():

        path = args.backup / metadata["file"]

        regions[name] = verify_file(
            path,
            metadata["sha256"]
        )

    for name, data in regions.items():
        profile_region(name, data)

    analyze_channels(regions["channels"])

    print()
    print("[SUCCESS] Binary reconnaissance complete")
    print("[INFO] Original files unchanged")
    print("[INFO] Radio communication: NONE")


if __name__ == "__main__":
    main()
