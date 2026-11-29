#!/usr/bin/env python3

"""
CHOMP v0.3.1 - FREQUENCY DECODER
Offline binary analysis. No radio communication.
"""

import csv
import json
import hashlib
import argparse

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RECORD_SIZE = 48
CHANNEL_COUNT = 1024


def u16(data, offset):
    return int.from_bytes(
        data[offset:offset + 2], "little"
    )


def u32(data, offset):
    return int.from_bytes(
        data[offset:offset + 4], "little"
    )


def frequency_hz(data, offset):
    return u32(data, offset) * 10


def decode_name(record):
    return (
        record[32:48]
        .split(b"\x00", 1)[0]
        .rstrip(b"\xFF")
        .decode("gbk", errors="replace")
        .strip()
    )


def decode_channel(record, number):

    freq_a = frequency_hz(record, 0x06)
    freq_b = frequency_hz(record, 0x0A)

    return {
        "channel": number,
        "name": decode_name(record),
        "frequency_a_hz": freq_a,
        "frequency_b_hz": freq_b,
        "frequency_a_mhz": f"{freq_a / 1e6:.6f}",
        "frequency_b_mhz": f"{freq_b / 1e6:.6f}",
        "offset_b_minus_a_hz": freq_b - freq_a,
        "tone_a_raw": f"0x{u16(record, 0x04):04X}",
        "tone_b_raw": f"0x{u16(record, 0x0E):04X}",
        "flag_00": record[0x00],
        "flag_01": record[0x01],
        "flag_02": record[0x02],
        "flag_03": record[0x03],
        "flag_10": record[0x10],
        "flag_11": record[0x11],
        "flag_12": record[0x12],
        "flag_13": record[0x13],
        "raw_hex": record.hex().upper()
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--backup", type=Path, required=True
    )

    args = parser.parse_args()

    manifest = json.loads(
        (args.backup / "manifest.json").read_text()
    )

    data = (args.backup / "channels.bin").read_bytes()

    expected = manifest["regions"]["channels"]["sha256"]
    actual = hashlib.sha256(data).hexdigest()

    if actual != expected:
        raise SystemExit("[FAIL] SHA256 mismatch")

    if len(data) != RECORD_SIZE * CHANNEL_COUNT:
        raise SystemExit("[FAIL] Invalid database size")

    print("=" * 78)
    print("CHOMP v0.3.1 - FREQUENCY DECODER")
    print("RADTEL RT-860G | OFFLINE | READ ONLY")
    print("=" * 78)
    print("[PASS] Channel database SHA256 verified")
    print()

    rows = []

    print(
        f"{'CH':>4} "
        f"{'FREQ A MHz':>12} "
        f"{'FREQ B MHz':>12} "
        f"{'DELTA Hz':>10} "
        f"{'TONE A':>8} "
        f"{'TONE B':>8}"
    )

    print("-" * 78)

    for index in range(CHANNEL_COUNT):

        start = index * RECORD_SIZE
        record = data[start:start + RECORD_SIZE]

        if record in (
            b"\xFF" * RECORD_SIZE,
            b"\x00" * RECORD_SIZE
        ):
            continue

        row = decode_channel(record, index + 1)
        rows.append(row)

        print(
            f"{row['channel']:4d} "
            f"{row['frequency_a_mhz']:>12} "
            f"{row['frequency_b_mhz']:>12} "
            f"{row['offset_b_minus_a_hz']:>10} "
            f"{row['tone_a_raw']:>8} "
            f"{row['tone_b_raw']:>8}"
        )

    output = ROOT / "recon" / "decoded_channels.csv"

    output.parent.mkdir(parents=True, exist_ok=True)

    if rows:

        with output.open(
            "w", newline="", encoding="utf-8"
        ) as handle:

            writer = csv.DictWriter(
                handle, fieldnames=list(rows[0])
            )

            writer.writeheader()
            writer.writerows(rows)

        print()
        print(f"[SAVED] {output}")

    print(f"[INFO] Candidate channels: {len(rows)}")
    print(f"[INFO] Blank slots: {CHANNEL_COUNT - len(rows)}")
    print("[INFO] Radio communication: NONE")
    print("[INFO] Original files unchanged")
    print("[SUCCESS] DECODING COMPLETE")


if __name__ == "__main__":
    main()
