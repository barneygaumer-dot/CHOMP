"""CHOMP application backend."""

import csv
import json
import hashlib

from pathlib import Path
from serial.tools import list_ports

ROOT = Path(__file__).resolve().parents[2]
VERSION = "0.4.25-HF3"

BACKUPS = ROOT / "backups"
RECON = ROOT / "recon"

CSV_FILES = {
    "Channels": "decoded_channels_v032.csv",
    "Zones": "decoded_zones_v033.csv",
    "Broadcast": "decoded_fm_v033.csv",
}

REGIONS = {
    "configuration": 4096,
    "channels": 49152,
    "zones": 131072,
    "fm": 4096,
}


def snapshots():
    return sorted(
        (
            path for path in BACKUPS.iterdir()
            if path.is_dir()
            and (path / "manifest.json").is_file()
        ),
        reverse=True,
    )


def verify_snapshot(path):

    manifest = json.loads(
        (path / "manifest.json").read_text()
    )

    results = []

    for region, size in REGIONS.items():

        metadata = manifest["regions"][region]
        filename = path / metadata["file"]

        if not filename.is_file():
            results.append((region, 0, "MISSING"))
            continue

        data = filename.read_bytes()
        digest = hashlib.sha256(data).hexdigest()

        valid = (
            digest == metadata["sha256"]
            and len(data) == size
        )

        results.append((
            region,
            len(data),
            "VERIFIED" if valid else "FAILED",
        ))

    return results


def load_csv(category):

    path = RECON / CSV_FILES[category]

    with path.open(
        newline="", encoding="utf-8"
    ) as handle:

        reader = csv.DictReader(handle)
        rows = list(reader)

        translations = {
            "未知电台": "Unknown Station",
            "未知频道": "Unknown Channel",
            "未命名": "Unnamed",
            "默认": "Default",
        }

        for row in rows:
            for key, value in row.items():
                if isinstance(value, str):
                    row[key] = translations.get(value, value)

        return reader.fieldnames or [], rows


def serial_adapters():

    return [
        {
            "device": port.device,
            "description": port.description,
            "hardware": port.hwid,
            "serial": port.serial_number or "",
        }
        for port in list_ports.comports()
    ]


def hexdump(data):

    lines = []

    for offset in range(0, len(data), 16):

        chunk = data[offset:offset + 16]

        hexpart = " ".join(
            f"{byte:02X}" for byte in chunk
        )

        ascii_part = "".join(
            chr(byte) if 32 <= byte < 127 else "."
            for byte in chunk
        )

        lines.append(
            f"{offset:08X}  "
            f"{hexpart:<47}  "
            f"|{ascii_part}|"
        )

    return "\n".join(lines)
