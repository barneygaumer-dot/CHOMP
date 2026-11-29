#!/usr/bin/env python3

"""
CHOMP v0.3.2 - CHANNEL DECODER
Radtel RT-860G
Source-verified channel memory interpretation.
Offline only. No radio writes.
"""

import csv
import json
import hashlib
import argparse

from pathlib import Path
from collections import Counter

from decoder_v031 import (
    ROOT,
    RECORD_SIZE,
    CHANNEL_COUNT,
    u16,
    u32,
    frequency_hz,
    decode_name
)

VERSION = "0.3.2"


def decode_tone(raw):

    mode = raw & 0xF000
    value = raw & 0x0FFF

    if raw == 0:
        return "Off"

    if mode == 0x1000:
        return f"{value / 10:.1f} Hz"

    if mode in (0x2000, 0x3000):

        polarity = "N" if mode == 0x2000 else "I"

        if value > 0o777:
            return f"Unknown(0x{raw:04X})"

        return f"D{value:03o}{polarity}"

    return f"Unknown(0x{raw:04X})"


def enum_value(value, mapping):

    return mapping.get(
        value, f"Unknown({value})"
    )


def decode_channel(record, channel):

    rx = frequency_hz(record, 0x06)
    tx = frequency_hz(record, 0x0A)

    rx_tone = u16(record, 0x04)
    tx_tone = u16(record, 0x0E)

    flags18 = record[0x12]
    flags19 = record[0x13]

    return {
        "channel": channel,
        "name": decode_name(record),
        "active": record[0x02] == 1,

        "rx_hz": rx,
        "tx_hz": tx,

        "rx_mhz": f"{rx / 1e6:.6f}",
        "tx_mhz": f"{tx / 1e6:.6f}",

        "offset_hz": tx - rx,

        "duplex": (
            "Simplex" if rx == tx
            else "+" if tx > rx
            else "-"
        ),

        "rx_tone": decode_tone(rx_tone),
        "tx_tone": decode_tone(tx_tone),

        "rx_tone_raw": f"0x{rx_tone:04X}",
        "tx_tone_raw": f"0x{tx_tone:04X}",

        "bandwidth": enum_value(
            record[0x03],
            {0: "Wide", 1: "Narrow"}
        ),

        "power": enum_value(
            record[0x10],
            {0: "Low", 1: "High"}
        ),

        "scan": (
            "Remove" if flags19 & 0x80
            else "Add"
        ),

        "modulation_index": record[0x00],

        "tx_priority_index": record[0x11],

        "tot_index": flags18 & 0x1F,

        "tone_mode_index": (
            flags18 >> 5
        ) & 0x07,

        "scramble_index": flags19 & 0x0F,

        "tail_tone_index": (
            flags19 >> 4
        ) & 0x07,

        "parameter_14_raw": (
            f"0x{u32(record, 0x14):08X}"
        ),

        "byte_01_raw": (
            f"0x{record[0x01]:02X}"
        ),

        "reserved_18_1f": (
            record[0x18:0x20].hex().upper()
        ),

        "raw_hex": record.hex().upper()
    }


def main():

    parser = argparse.ArgumentParser(
        description="CHOMP channel decoder"
    )

    parser.add_argument(
        "--backup",
        type=Path,
        required=True
    )

    args = parser.parse_args()

    print("=" * 96)
    print(f"CHOMP v{VERSION} - CHANNEL DECODER")
    print("RADTEL RT-860G | OFFLINE | READ ONLY")
    print("=" * 96)

    manifest = json.loads(
        (args.backup / "manifest.json").read_text()
    )

    data = (
        args.backup / "channels.bin"
    ).read_bytes()

    expected = manifest[
        "regions"
    ]["channels"]["sha256"]

    actual = hashlib.sha256(data).hexdigest()

    if actual != expected:
        raise SystemExit("[FAIL] SHA256 mismatch")

    if len(data) != RECORD_SIZE * CHANNEL_COUNT:
        raise SystemExit("[FAIL] Invalid database size")

    print("[PASS] Channel database SHA256 verified")
    print()

    rows = []
    stats = Counter()

    print(
        f"{'CH':>4} "
        f"{'RX MHz':>12} "
        f"{'TX MHz':>12} "
        f"{'RX TONE':>10} "
        f"{'TX TONE':>10} "
        f"{'POWER':>6} "
        f"{'BW':>8} "
        f"{'SCAN':>7}"
    )

    print("-" * 96)

    for index in range(CHANNEL_COUNT):

        start = index * RECORD_SIZE

        record = data[
            start:start + RECORD_SIZE
        ]

        if record == b"\xFF" * RECORD_SIZE:
            stats["empty"] += 1
            continue

        if record[0x02] != 1:
            stats["inactive_nonempty"] += 1
            continue

        row = decode_channel(
            record, index + 1
        )

        rows.append(row)

        stats["active"] += 1
        stats[row["power"]] += 1
        stats[row["bandwidth"]] += 1
        stats[row["duplex"]] += 1

        print(
            f"{row['channel']:4d} "
            f"{row['rx_mhz']:>12} "
            f"{row['tx_mhz']:>12} "
            f"{row['rx_tone']:>10} "
            f"{row['tx_tone']:>10} "
            f"{row['power']:>6} "
            f"{row['bandwidth']:>8} "
            f"{row['scan']:>7}"
        )

    output = (
        ROOT / "recon" /
        "decoded_channels_v032.csv"
    )

    output.parent.mkdir(
        parents=True, exist_ok=True
    )

    if rows:

        with output.open(
            "w", newline="", encoding="utf-8"
        ) as handle:

            writer = csv.DictWriter(
                handle,
                fieldnames=list(rows[0])
            )

            writer.writeheader()
            writer.writerows(rows)

        print()
        print(f"[SAVED] {output}")

    print()
    print("=" * 96)
    print("CHANNEL STATISTICS")
    print("=" * 96)

    for key, value in stats.items():
        print(f"  {key:<24} {value:,}")

    print()
    print("[INFO] Radio communication: NONE")
    print("[INFO] Original files unchanged")
    print("[SUCCESS] DECODING COMPLETE")


if __name__ == "__main__":
    main()
