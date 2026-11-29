"""CHOMP snapshot decoding pipeline."""

import sys
import argparse
import subprocess

from pathlib import Path

from chomp.core.backend import (
    ROOT,
    verify_snapshot,
)

DECODERS = (
    "decoder_v032.py",
    "decoder_v033.py",
)


def decode_snapshot(snapshot):

    snapshot = Path(snapshot).resolve()

    print("=" * 70, flush=True)
    print("CHOMP SNAPSHOT DECODING PIPELINE", flush=True)
    print(f"Source: {snapshot}", flush=True)
    print("=" * 70, flush=True)

    results = verify_snapshot(snapshot)

    for region, size, state in results:

        print(
            f"[{state}] {region}: {size:,} bytes",
            flush=True
        )

        if state != "VERIFIED":
            raise RuntimeError(
                f"Snapshot verification failed: {region}"
            )

    from chomp.core.provenance import (
        PROVENANCE,
        record_provenance,
    )

    PROVENANCE.unlink(missing_ok=True)

    from chomp.core.backend import CSV_FILES

    for filename in CSV_FILES.values():
        (ROOT / "recon" / filename).unlink(
            missing_ok=True
        )

    for decoder in DECODERS:

        script = ROOT / "src" / decoder

        print(
            f"\n[DECODE] {decoder}",
            flush=True
        )

        subprocess.run(
            [
                sys.executable,
                "-u",
                str(script),
                "--backup",
                str(snapshot),
            ],
            cwd=ROOT,
            check=True,
        )

    record_provenance(snapshot)

    print("[PASS] Configuration provenance recorded", flush=True)

    print(
        "\n[SUCCESS] Snapshot decoding complete",
        flush=True
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--backup",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    decode_snapshot(args.backup)


if __name__ == "__main__":
    main()
