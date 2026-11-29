"""Decoded configuration provenance."""

import json
import hashlib

from datetime import datetime, timezone

from chomp.core.backend import ROOT, CSV_FILES

PROVENANCE = ROOT / "recon" / "provenance.json"


def digest(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def record_provenance(snapshot):

    snapshot = snapshot.resolve()

    metadata = {
        "snapshot": snapshot.name,
        "snapshot_path": str(snapshot),
        "decoded_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "source_manifest_sha256": digest(
            snapshot / "manifest.json"
        ),
        "files": {},
    }

    for category, filename in CSV_FILES.items():

        path = ROOT / "recon" / filename

        metadata["files"][category] = {
            "file": filename,
            "size": path.stat().st_size,
            "sha256": digest(path),
        }

    temporary = PROVENANCE.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    temporary.replace(PROVENANCE)

    return metadata


def verify_provenance():

    if not PROVENANCE.is_file():
        return False, "No provenance manifest"

    try:

        metadata = json.loads(
            PROVENANCE.read_text()
        )

        snapshot = ROOT / "backups" / metadata["snapshot"]

        if digest(
            snapshot / "manifest.json"
        ) != metadata["source_manifest_sha256"]:

            return False, "Source manifest changed"

        for category, filename in CSV_FILES.items():

            entry = metadata["files"][category]
            path = ROOT / "recon" / filename

            if entry["file"] != filename:
                return False, f"{category} filename mismatch"

            if digest(path) != entry["sha256"]:
                return False, f"{category} checksum mismatch"

        return True, metadata["snapshot"]

    except Exception as exc:

        return False, str(exc)
