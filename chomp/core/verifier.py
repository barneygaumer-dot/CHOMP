"""CHOMP v0.4.5 independent binary verification."""

import json
import hashlib
import argparse
import struct

from decimal import Decimal
from pathlib import Path

from chomp.core.backend import ROOT, verify_snapshot

VERSION = "0.4.5"

RECORD_SIZE = 48
DATABASE_SIZE = 49152
CHANNEL_COUNT = 1024

FIELD_MAP = {
    "rx_tone": (4, 6),
    "rx_mhz": (6, 10),
    "tx_mhz": (10, 14),
    "tx_tone": (14, 16),
    "name": (32, 48),
    "power": (16,17), "bandwidth": (3,4), "scan": (19,20),
}


def require(condition, message):

    if not condition:
        raise ValueError(message)


def sha256(data):

    return hashlib.sha256(data).hexdigest()


def decode_tone(data):

    raw = struct.unpack("<H", data)[0]

    if raw == 0:
        return "Off"

    mode = raw >> 12
    value = raw & 4095

    if mode == 1:
        return f"{Decimal(value) / 10:.1f} Hz"

    if mode == 2:
        return f"D{value:03o}N"

    raise ValueError(
        f"Unsupported tone encoding: 0x{raw:04X}"
    )


def decode_field(record, field):

    start, end = FIELD_MAP[field]
    data = record[start:end]

    if field in ("rx_mhz", "tx_mhz"):

        units = struct.unpack("<I", data)[0]

        return f"{Decimal(units) / 100000:.6f}"

    if field in ("rx_tone", "tx_tone"):

        return decode_tone(data)

    if field in ("power","bandwidth"):
        require(data[0] in (0,1), "Invalid channel enum")
        return (("Low","High") if field=="power" else ("Wide","Narrow"))[data[0]]
    if field == "scan":
        return ("Add","Remove")[data[0] >> 7]
    if field == "name":

        return data.rstrip(b"\xff").decode("gbk")

    raise ValueError(f"Unsupported field: {field}")


def verify_candidate(directory, expected_changes=None):

    directory = Path(directory).resolve()

    require(
        directory.is_relative_to(
            (ROOT / "candidates").resolve()
        ),
        "Invalid candidate directory"
    )

    report = json.loads(
        (directory / "report.json").read_text(
            encoding="utf-8"
        )
    )

    snapshot = (
        ROOT / "backups" / report["source_snapshot"]
    ).resolve()

    require(
        snapshot.parent == (ROOT / "backups").resolve(),
        "Invalid source snapshot"
    )

    results = list(verify_snapshot(snapshot))

    require(
        len(results) == 4 and all(
            state == "VERIFIED"
            for _, _, state in results
        ),
        "Golden backup verification failed"
    )

    original = (snapshot / "channels.bin").read_bytes()
    candidate = (directory / "channels.bin").read_bytes()

    require(
        len(original) == len(candidate) == DATABASE_SIZE,
        "Database size mismatch"
    )

    require(
        sha256(original) == report["source_sha256"],
        "Original SHA256 mismatch"
    )

    require(
        sha256(candidate) == report["candidate_sha256"],
        "Candidate SHA256 mismatch"
    )

    changes = report["changes"]

    require(
        len(changes) == report["changed_fields"],
        "Field count mismatch"
    )

    if expected_changes is not None:

        actual = {
            (int(c["channel"]), c["field"]):
                str(c["new_value"])
            for c in changes
        }

        require(
            actual == expected_changes,
            "Candidate does not match operator edits"
        )

    allowed_offsets = set()
    inspected = set()
    messages = []

    for change in changes:

        channel = int(change["channel"])
        field = change["field"]

        require(
            1 <= channel <= CHANNEL_COUNT,
            "Invalid channel number"
        )

        require(
            field in FIELD_MAP,
            f"Unsupported field: {field}"
        )

        identity = (channel, field)

        require(
            identity not in inspected,
            "Duplicate field modification"
        )

        inspected.add(identity)

        base = (channel - 1) * RECORD_SIZE

        old_record = original[base:base + RECORD_SIZE]
        new_record = candidate[base:base + RECORD_SIZE]

        require(
            old_record != b"\xff" * RECORD_SIZE,
            "Unexpected empty source record"
        )

        if field == "scan":
            require((old_record[19]&127)==(new_record[19]&127), "Protected scan byte bits changed")
        old_value = decode_field(old_record, field)
        new_value = decode_field(new_record, field)

        require(
            old_value == str(change["old_value"]),
            f"Original decode mismatch: CH {channel} {field}"
        )

        require(
            new_value == str(change["new_value"]),
            f"Candidate decode mismatch: CH {channel} {field}"
        )

        require(
            old_value != new_value,
            "Redundant modification"
        )

        start, end = FIELD_MAP[field]

        require(
            int(change["record_offset"]) == start,
            "Reported field offset mismatch"
        )

        require(
            old_record[start:end].hex() == change["old_hex"],
            "Original field bytes mismatch"
        )

        require(
            new_record[start:end].hex() == change["new_hex"],
            "Candidate field bytes mismatch"
        )

        allowed_offsets.update(
            range(base + start, base + end)
        )

        messages.append(
            f"[PASS] CH {channel:04d} {field}: "
            f"{old_value!r} -> {new_value!r}"
        )

    differences = {
        i for i, (a, b) in enumerate(
            zip(original, candidate)
        )
        if a != b
    }

    unexpected = differences - allowed_offsets

    require(
        not unexpected,
        f"Unauthorized byte changes: {sorted(unexpected)}"
    )

    require(
        len(differences) == report["changed_bytes"],
        "Changed byte count mismatch"
    )

    messages.extend([
        "[PASS] Golden backup integrity",
        "[PASS] Candidate SHA256 integrity",
        "[PASS] Independent field decoding",
        "[PASS] No unauthorized byte modifications",
        f"[PASS] Modified bytes: {len(differences):,}",
        f"[PASS] Preserved bytes: "
        f"{DATABASE_SIZE - len(differences):,}",
        "[LOCKED] Radio write authorization",
    ])

    return messages


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--candidate",
        required=True,
        type=Path
    )

    args = parser.parse_args()

    print("=" * 70)
    print(f"CHOMP v{VERSION} INDEPENDENT VERIFIER")
    print("=" * 70)

    try:

        for message in verify_candidate(args.candidate):
            print(message)

    except Exception as exc:

        print(f"[FAIL] {exc}")
        return 1

    print("[SUCCESS] CANDIDATE VALIDATED")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
