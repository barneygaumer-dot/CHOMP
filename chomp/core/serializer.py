"""CHOMP v0.4.3 offline channel serialization."""

import argparse
import hashlib
import json
import struct
import os

from decimal import Decimal
from pathlib import Path
from datetime import datetime, timezone

from chomp.core.backend import ROOT, verify_snapshot

VERSION = "0.4.3"
RECORD_SIZE = 48
CHANNEL_COUNT = 1024

SUPPORTED_FIELDS = {
    "name",
    "rx_mhz",
    "tx_mhz",
    "rx_tone",
    "tx_tone",
    "power", "bandwidth", "scan",
}

PROTECTED_FIELDS = set()

ALL_FIELDS = SUPPORTED_FIELDS | PROTECTED_FIELDS | {
    "channel"
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(rows):
    return json.dumps(
        rows,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )


def encode_frequency(value):

    mhz = Decimal(str(value))

    if not mhz.is_finite():
        raise ValueError("Frequency must be finite")

    units = mhz * Decimal(100000)

    if units != units.to_integral_value():
        raise ValueError("Frequency requires 10 Hz resolution")

    if not 0 < units <= 0xFFFFFFFF:
        raise ValueError("Frequency outside storage range")

    return struct.pack("<I", int(units))


def encode_tone(value):

    if value == "Off":
        return struct.pack("<H", 0)

    if value.endswith(" Hz"):

        tone = Decimal(value[:-3])

        if not tone.is_finite():
            raise ValueError("Invalid CTCSS tone")

        units = tone * 10

        if units != units.to_integral_value():
            raise ValueError("Invalid CTCSS precision")

        if not 1 <= units <= 0xFFF:
            raise ValueError("CTCSS outside encoding range")

        raw = 0x1000 | int(units)

        return struct.pack("<H", raw)

    if (
        len(value) == 5
        and value.startswith("D")
        and value[-1] == "N"
        and all(c in "01234567" for c in value[1:4])
    ):

        raw = 0x2000 | int(value[1:4], 8)

        return struct.pack("<H", raw)

    raise ValueError(
        f"Unsupported or unverified tone: {value}"
    )


def encode_name(value):

    if not isinstance(value, str):
        raise ValueError("Invalid name type")

    if any(ord(c) < 32 for c in value):
        raise ValueError("Control character in name")

    data = value.encode("gbk")

    if len(data) > 16:
        raise ValueError("Name exceeds 16 bytes")

    return data.ljust(16, b"\xff")


def patch_record(original_record, original, edited):

    if len(original_record) != RECORD_SIZE:
        raise ValueError("Invalid record size")

    if set(original) != ALL_FIELDS:
        raise ValueError("Invalid original schema")

    if set(edited) != ALL_FIELDS:
        raise ValueError("Invalid edited schema")

    if original["channel"] != edited["channel"]:
        raise ValueError("Channel identity changed")

    for field in PROTECTED_FIELDS:

        if original[field] != edited[field]:
            raise ValueError(
                f"Unverified field modification: {field}"
            )

    record = bytearray(original_record)

    encoders = {
        "rx_tone": (4, 6, encode_tone),
        "rx_mhz": (6, 10, encode_frequency),
        "tx_mhz": (10, 14, encode_frequency),
        "tx_tone": (14, 16, encode_tone),
        "name": (32, 48, encode_name),
    }

    encoders.update({
        "power": (16,17,lambda v: bytes([("Low","High").index(v)])),
        "bandwidth": (3,4,lambda v: bytes([("Wide","Narrow").index(v)])),
        "scan": (19,20,lambda v: bytes([(original_record[19]&127)|(("Add","Remove").index(v)<<7)])),
    })
    changes = []

    for field, (start, end, encoder) in encoders.items():

        if original[field] == edited[field]:
            continue

        if field in ("power","bandwidth") and original_record[start] not in (0,1):
            raise ValueError("Invalid baseline enum")
        encoded = encoder(edited[field])

        if len(encoded) != end - start:
            raise ValueError("Encoded field size mismatch")

        before = bytes(record[start:end])

        record[start:end] = encoded

        changes.append({
            "channel": int(original["channel"]),
            "field": field,
            "old_value": original[field],
            "new_value": edited[field],
            "record_offset": start,
            "old_hex": before.hex(),
            "new_hex": encoded.hex(),
        })

    return bytes(record), changes


def serialize_database(data, original, edited):

    if len(data) != RECORD_SIZE * CHANNEL_COUNT:
        raise ValueError("Invalid channel database size")

    old_rows = {
        int(row["channel"]): row for row in original
    }

    new_rows = {
        int(row["channel"]): row for row in edited
    }

    if (
        len(old_rows) != len(original)
        or len(new_rows) != len(edited)
    ):
        raise ValueError("Duplicate channel IDs")

    if set(old_rows) != set(new_rows):
        raise ValueError("Channel membership changed")

    candidate = bytearray(data)
    changes = []

    for channel in sorted(old_rows):

        if not 1 <= channel <= CHANNEL_COUNT:
            raise ValueError("Channel outside database")

        start = (channel - 1) * RECORD_SIZE
        end = start + RECORD_SIZE

        raw = data[start:end]

        if raw == b"\xff" * RECORD_SIZE:
            raise ValueError("Cannot modify empty record")

        new_record, modified = patch_record(
            raw,
            old_rows[channel],
            new_rows[channel],
        )

        candidate[start:end] = new_record
        changes.extend(modified)

    return bytes(candidate), changes


def byte_diff(original, candidate):

    if len(original) != len(candidate):
        raise ValueError("Binary size mismatch")

    return [
        {
            "offset": offset,
            "channel": offset // RECORD_SIZE + 1,
            "record_offset": offset % RECORD_SIZE,
            "before": f"{before:02X}",
            "after": f"{after:02X}",
        }
        for offset, (before, after)
        in enumerate(zip(original, candidate))
        if before != after
    ]


def create_candidate(snapshot, original, edited):

    snapshot = Path(snapshot).resolve()

    if not snapshot.is_relative_to(
        (ROOT / "backups").resolve()
    ):
        raise ValueError("Invalid snapshot location")

    results = verify_snapshot(snapshot)

    if not all(
        state == "VERIFIED"
        for _, _, state in results
    ):
        raise ValueError("Snapshot integrity failure")

    source = (snapshot / "channels.bin").read_bytes()

    candidate, changes = serialize_database(
        source,
        original,
        edited,
    )

    diff = byte_diff(source, candidate)

    stamp = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S_%fZ"
    )

    os.umask(0o077)

    output = ROOT / "candidates" / stamp
    output.mkdir(parents=True, exist_ok=False)

    (output / "channels.bin").write_bytes(candidate)

    report = {
        "serializer": VERSION,
        "source_snapshot": snapshot.name,
        "source_sha256": digest(source),
        "candidate_sha256": digest(candidate),
        "size": len(candidate),
        "changed_fields": len(changes),
        "changed_bytes": len(diff),
        "changes": changes,
        "byte_differences": diff,
        "radio_write_authorized": False,
    }

    (output / "report.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    return output, report
