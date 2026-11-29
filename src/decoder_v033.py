#!/usr/bin/env python3

"""
CHOMP v0.3.3 - ZONE AND BROADCAST DECODER
Radtel RT-860G
Offline analysis only.
"""

import csv
import json
import struct
import hashlib
import argparse

from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent

VERSION = "0.3.3"

BANDS = {
    0: "FM Broadcast",
    1: "Shortwave",
    2: "Mediumwave",
    3: "Longwave"
}

MODES = {
    0: "FM",
    1: "AM",
    2: "LSB",
    3: "USB",
    4: "CW"
}

STEPS = [
    "1K", "5K", "10", "50K",
    "100K", "500K", "1M", "9K"
]

BANDWIDTHS = [
    "0.5 K", "1.0 K", "1.2 K",
    "2.2 K", "3.0 K", "4.0 K"
]


def lookup(table, index):

    if isinstance(table, dict):
        return table.get(
            index, f"Unknown({index})"
        )

    if 0 <= index < len(table):
        return table[index]

    return f"Unknown({index})"


def decode_name(raw):

    return (
        raw.rstrip(b"\xFF")
        .decode("gbk", errors="replace")
        .replace("\x00", "")
        .strip()
    )


def verify_region(backup, manifest, region):

    metadata = manifest["regions"][region]

    data = (
        backup / metadata["file"]
    ).read_bytes()

    if len(data) != metadata["bytes"]:
        raise SystemExit(
            f"[FAIL] {region}: size mismatch"
        )

    actual = hashlib.sha256(data).hexdigest()

    if actual != metadata["sha256"]:
        raise SystemExit(
            f"[FAIL] {region}: SHA256 mismatch"
        )

    print(
        f"[PASS] {region:<12} "
        f"{len(data):>10,} bytes"
    )

    return data


def export_csv(filename, rows):

    output = ROOT / "recon" / filename

    output.parent.mkdir(
        parents=True, exist_ok=True
    )

    if not rows:
        print(f"[INFO] No rows for {filename}")
        return

    with output.open(
        "w", newline="", encoding="utf-8"
    ) as handle:

        writer = csv.DictWriter(
            handle,
            fieldnames=list(rows[0])
        )

        writer.writeheader()
        writer.writerows(rows)

    print(f"[SAVED] {output}")


def decode_zones(data, active_channels):

    if len(data) != 256 * 512:
        raise SystemExit("[FAIL] Invalid zone size")

    rows = []
    assigned = set()
    stats = Counter()

    print()
    print("=" * 78)
    print("ZONE DATABASE")
    print("=" * 78)

    for index in range(256):

        start = index * 512
        record = data[start:start + 512]

        name = decode_name(record[4:20])

        references = struct.unpack_from(
            "<200H", record, 20
        )

        members = [
            value + 1
            for value in references
            if value < 1024
        ]

        invalid = [
            value
            for value in references
            if value >= 1024 and value != 65535
        ]

        missing = [
            channel
            for channel in members
            if channel not in active_channels
        ]

        assigned.update(members)

        count_match = (
            record[0] == record[1] == len(members)
        )

        stats["zones"] += 1

        if members:

            stats["populated"] += 1

            print(
                f"[ZONE {index + 1:03d}] "
                f"{name!r}"
            )

            print(
                f"  Members: {len(members)}"
            )

            print(
                "  Channels: "
                + ", ".join(map(str, members))
            )

        else:
            stats["empty"] += 1

        if not count_match:
            stats["count_mismatch"] += 1

        if invalid:
            stats["invalid_references"] += len(
                invalid
            )

        if missing:
            stats["inactive_references"] += len(
                missing
            )

        rows.append({
            "zone": index + 1,
            "name": name,
            "stored_count_a": record[0],
            "stored_count_b": record[1],
            "decoded_count": len(members),
            "count_match": count_match,
            "channels": ";".join(
                map(str, members)
            ),
            "inactive_channels": ";".join(
                map(str, missing)
            ),
            "invalid_references": ";".join(
                map(str, invalid)
            ),
            "raw_hex": record.hex().upper()
        })

    print()
    print("ZONE STATISTICS")

    for key, value in stats.items():
        print(f"  {key:<24} {value}")

    unassigned = sorted(
        active_channels - assigned
    )

    print(
        f"  Assigned active channels: "
        f"{len(assigned & active_channels)}"
    )

    print(
        f"  Unassigned channels: {unassigned}"
    )

    export_csv("decoded_zones_v033.csv", rows)


def decode_fm(data):

    if len(data) != 128 * 32:
        raise SystemExit("[FAIL] Invalid FM size")

    rows = []
    stats = Counter()

    print()
    print("=" * 78)
    print("MULTIBAND BROADCAST RECEIVER")
    print("=" * 78)

    for index in range(128):

        start = index * 32
        record = data[start:start + 32]

        if record[9] != 1:
            stats["inactive"] += 1
            continue

        stats["active"] += 1

        band = record[0]

        mode = (
            0 if band == 0 else record[1]
        )

        raw_frequency = struct.unpack_from(
            "<H", record, 7
        )[0]

        scales = {
            0: 10000,
            1: 1000,
            2: 1000,
            3: 1000
        }

        scale = scales.get(band)

        frequency_hz = (
            raw_frequency * scale
            if scale is not None
            else None
        )

        tuning_offset = (
            struct.unpack_from(
                "<H", record, 5
            )[0] - 32768
        )

        name = decode_name(record[16:32])

        frequency_display = (
            f"{frequency_hz / 1e6:.6f} MHz"
            if frequency_hz is not None
            else "UNKNOWN"
        )

        band_name = lookup(BANDS, band)
        mode_name = lookup(MODES, mode)

        print(
            f"[PRESET {index + 1:03d}] "
            f"{band_name:<14} "
            f"{frequency_display:<16} "
            f"{mode_name:<4} {name!r}"
        )

        rows.append({
            "preset": index + 1,
            "name": name,
            "band": band_name,
            "band_index": band,
            "mode": mode_name,
            "mode_index_raw": record[1],
            "frequency_hz": frequency_hz,
            "frequency_raw": raw_frequency,
            "step": lookup(STEPS, record[2]),
            "step_index": record[2],
            "bandwidth": lookup(
                BANDWIDTHS, record[3]
            ),
            "bandwidth_index": record[3],
            "attenuation_index": record[4],
            "tuning_offset_raw": tuning_offset,
            "raw_hex": record.hex().upper()
        })

    print()
    print("BROADCAST STATISTICS")

    for key, value in stats.items():
        print(f"  {key:<24} {value}")

    export_csv("decoded_fm_v033.csv", rows)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--backup", type=Path, required=True
    )

    args = parser.parse_args()

    print("=" * 78)
    print(f"CHOMP v{VERSION}")
    print("ZONE AND BROADCAST DECODER")
    print("OFFLINE | READ ONLY")
    print("=" * 78)

    manifest = json.loads(
        (args.backup / "manifest.json").read_text()
    )

    channels = verify_region(
        args.backup, manifest, "channels"
    )

    zones = verify_region(
        args.backup, manifest, "zones"
    )

    fm = verify_region(
        args.backup, manifest, "fm"
    )

    if len(channels) != 1024 * 48:
        raise SystemExit(
            "[FAIL] Invalid channel database size"
        )

    active_channels = {
        index + 1
        for index in range(1024)
        if channels[index * 48 + 2] == 1
    }

    decode_zones(zones, active_channels)
    decode_fm(fm)

    print()
    print("[INFO] Radio communication: NONE")
    print("[INFO] Original files unchanged")
    print("[SUCCESS] DECODING COMPLETE")


if __name__ == "__main__":
    main()
