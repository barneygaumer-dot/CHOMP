#!/usr/bin/env python3

"""
CHOMP v0.2.0 - EXTRACTION
Radtel RT-860G native Linux configuration reader.

Read-only operations.
No radio memory writes.
No firmware modifications.
"""

import serial
import time
import hashlib
import json
import os
import sys

from pathlib import Path
from datetime import datetime, timezone

VERSION = "0.2.0"

PORT = __import__("os").environ.get("CHOMP_PORT", "/dev/ttyUSB0")

BAUD = 115200
BLOCK_SIZE = 1024
FRAME_SIZE = 1028

CONNECT = bytes.fromhex("34 52 05 10 9B")
END = bytes.fromhex("34 52 05 EE 79")
ACK = b"\x06"

ROOT = Path(__file__).resolve().parent.parent

REGIONS = {
    "configuration": (0x0008, 0x000B),
    "channels":      (0x0010, 0x003F),
    "zones":         (0x0070, 0x00EF),
    "fm":            (0x0358, 0x035B),
}

TOTAL_BLOCKS = sum(
    end - start + 1
    for start, end in REGIONS.values()
)

TOTAL_BYTES = TOTAL_BLOCKS * BLOCK_SIZE


def checksum(data):
    return sum(data) & 0xFF


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_exact(radio, size, timeout=3.0):
    data = bytearray()
    deadline = time.monotonic() + timeout

    while len(data) < size:
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"Timeout: received {len(data)}/{size} bytes"
            )

        chunk = radio.read(size - len(data))

        if chunk:
            data.extend(chunk)

    return bytes(data)


def read_block(radio, address):

    header = bytes([
        0x52,
        (address >> 8) & 0xFF,
        address & 0xFF
    ])

    request = header + bytes([checksum(header)])

    radio.write(request)
    radio.flush()

    response = read_exact(radio, FRAME_SIZE)

    if response[:3] != header:
        raise RuntimeError(
            f"Header mismatch at 0x{address:04X}: "
            f"{response[:3].hex(' ')}"
        )

    expected = checksum(response[:-1])
    received = response[-1]

    if expected != received:
        raise RuntimeError(
            f"Checksum failure at 0x{address:04X}: "
            f"expected {expected:02X}, "
            f"received {received:02X}"
        )

    payload = response[3:-1]

    if len(payload) != BLOCK_SIZE:
        raise RuntimeError("Invalid payload size")

    return payload


def extract():

    print("=" * 64)
    print(f"CHOMP v{VERSION} - EXTRACTION")
    print("RADTEL RT-860G | READ ONLY")
    print("=" * 64)
    print(f"Port:   {PORT}")
    print(f"Baud:   {BAUD}")
    print(f"Blocks: {TOTAL_BLOCKS}")
    print(f"Bytes:  {TOTAL_BYTES:,}")
    print("-" * 64)

    timestamp = datetime.now(timezone.utc)
    folder = timestamp.strftime("%Y%m%dT%H%M%S_%fZ")

    destination = ROOT / "backups" / folder

    buffers = {}
    completed = 0
    started = time.monotonic()

    try:
        with serial.Serial(
            port=PORT,
            baudrate=BAUD,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.2,
            write_timeout=1,
            exclusive=True,
            rtscts=False,
            dsrdtr=False,
            xonxoff=False
        ) as radio:

            radio.dtr = True
            radio.rts = False

            time.sleep(0.2)
            radio.reset_input_buffer()

            try:
                print(f"[TX] {CONNECT.hex(' ').upper()}")

                radio.write(CONNECT)
                radio.flush()

                response = read_exact(radio, 1)

                if response != ACK:
                    raise RuntimeError(
                        f"Unexpected handshake: {response.hex()}"
                    )

                print("[RX] 06")
                print("[PASS] Radio acknowledged")

                for name, (start, end) in REGIONS.items():

                    print()
                    print(
                        f"[READ] {name.upper()} "
                        f"0x{start:04X}-0x{end:04X}"
                    )

                    region = bytearray()

                    for address in range(start, end + 1):

                        payload = read_block(radio, address)

                        # Preserve CPS password comparison.
                        # Empty password is represented by
                        # twelve bytes of 0xFF.
                        if address == 0x0008:

                            if payload[:12] != b"\xFF" * 12:
                                raise RuntimeError(
                                    "Password protection or unknown "
                                    "configuration detected. "
                                    "Extraction aborted."
                                )

                            print("[PASS] Blank password verified")

                        region.extend(payload)

                        completed += 1
                        percent = completed / TOTAL_BLOCKS * 100

                        print(
                            f"[PASS] Block 0x{address:04X} | "
                            f"1024 bytes | Checksum OK | "
                            f"{completed}/{TOTAL_BLOCKS} "
                            f"({percent:.1f}%)"
                        )

                        time.sleep(0.001)

                    buffers[name] = bytes(region)

            finally:
                print()
                print(f"[TX] END: {END.hex(' ').upper()}")

                radio.write(END)
                radio.flush()
                time.sleep(0.1)

                print("[INFO] Termination command sent")

        # Save only after all requested blocks validate.

        combined = b"".join(
            buffers[name] for name in REGIONS
        )

        if len(combined) != TOTAL_BYTES:
            raise RuntimeError("Incomplete extraction")

        os.umask(0o077)
        destination.mkdir(parents=True, exist_ok=False)

        manifest = {
            "application": "CHOMP",
            "version": VERSION,
            "radio": "Radtel RT-860G",
            "timestamp_utc": timestamp.isoformat(),
            "serial_port": PORT,
            "baud_rate": BAUD,
            "block_size": BLOCK_SIZE,
            "total_blocks": completed,
            "total_bytes": len(combined),
            "regions": {},
        }

        for name, data in buffers.items():

            filename = f"{name}.bin"
            path = destination / filename

            path.write_bytes(data)

            if path.read_bytes() != data:
                raise RuntimeError(f"Backup verification failed: {name}")

            start, end = REGIONS[name]

            manifest["regions"][name] = {
                "file": filename,
                "start_block": start,
                "end_block": end,
                "bytes": len(data),
                "sha256": sha256(data),
            }

            print(f"[SAVED] {filename}: {len(data):,} bytes")

        combined_path = destination / "radio_config.bin"
        combined_path.write_bytes(combined)

        if combined_path.read_bytes() != combined:
            raise RuntimeError("Combined backup verification failed")

        manifest["combined"] = {
            "file": "radio_config.bin",
            "bytes": len(combined),
            "sha256": sha256(combined),
        }

        manifest["elapsed_seconds"] = round(
            time.monotonic() - started, 3
        )

        (destination / "manifest.json").write_text(
            json.dumps(manifest, indent=4) + "\n"
        )

        names = sorted([f"{name}.bin" for name in REGIONS] + ["radio_config.bin"])
        (destination / "SHA256SUMS").write_text("".join(f"{sha256((destination / name).read_bytes())}  {name}\n" for name in names))
        for path in destination.iterdir():
            path.chmod(0o400)

        print()
        print("=" * 64)
        print("[SUCCESS] EXTRACTION COMPLETE")
        print(f"Blocks:  {completed}")
        print(f"Bytes:   {len(combined):,}")
        print(f"Elapsed: {manifest['elapsed_seconds']} seconds")
        print(f"SHA256:  {sha256(combined)}")
        print(f"Backup:  {destination}")
        print("=" * 64)

        return 0

    except KeyboardInterrupt:
        print("\n[ABORT] Operator interrupted")
        return 130

    except (serial.SerialException, RuntimeError, OSError) as exc:
        print(f"\n[FAIL] {exc}")
        print(f"[INFO] Validated blocks: {completed}")
        return 1


if __name__ == "__main__":
    sys.exit(extract())
