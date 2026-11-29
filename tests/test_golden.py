"""CHOMP real-world binary serialization acceptance tests."""

import csv
import unittest
import hashlib

from chomp.core.backend import ROOT, verify_snapshot
from chomp.core.provenance import verify_provenance
from chomp.core.serializer import (
    serialize_database,
    byte_diff,
    encode_frequency,
    encode_tone,
    ALL_FIELDS,
)

SNAPSHOTS = (
    "20261118T070139_335509Z",
    "20261118T073427_424169Z",
)

EXPECTED_HASH = (
    "fad2249c67516d3525cae535cb26a7e099"
    "7d3e035d1bb3058c620a2bbd604c99"
)


class GoldenTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        valid, snapshot = verify_provenance()

        if not valid:
            raise RuntimeError(snapshot)

        if snapshot not in SNAPSHOTS:
            raise RuntimeError("Unexpected source snapshot")

        path = ROOT / "recon" / "decoded_channels_v032.csv"

        with path.open(newline="", encoding="utf-8") as handle:

            cls.rows = [
                {key: row[key] for key in ALL_FIELDS}
                for row in csv.DictReader(handle)
            ]

        cls.images = []

        for name in SNAPSHOTS:

            path = ROOT / "backups" / name

            results = verify_snapshot(path)

            if not all(
                state == "VERIFIED"
                for _, _, state in results
            ):
                raise RuntimeError("Snapshot verification failed")

            data = (path / "channels.bin").read_bytes()

            if hashlib.sha256(data).hexdigest() != EXPECTED_HASH:
                raise RuntimeError("Golden hash mismatch")

            cls.images.append(data)

    def test_golden_images_identical(self):

        self.assertEqual(self.images[0], self.images[1])

    def test_channel_count(self):

        self.assertEqual(len(self.rows), 27)

    def test_no_change_round_trip(self):

        for image in self.images:

            candidate, changes = serialize_database(
                image,
                self.rows,
                [dict(row) for row in self.rows],
            )

            self.assertEqual(candidate, image)
            self.assertEqual(changes, [])

    def test_frequency_encoding_against_radio(self):

        for image in self.images:

            for row in self.rows:

                base = (int(row["channel"]) - 1) * 48

                self.assertEqual(
                    encode_frequency(row["rx_mhz"]),
                    image[base + 6:base + 10]
                )

                self.assertEqual(
                    encode_frequency(row["tx_mhz"]),
                    image[base + 10:base + 14]
                )

    def test_tone_encoding_against_radio(self):

        for image in self.images:

            for row in self.rows:

                base = (int(row["channel"]) - 1) * 48

                self.assertEqual(
                    encode_tone(row["rx_tone"]),
                    image[base + 4:base + 6]
                )

                self.assertEqual(
                    encode_tone(row["tx_tone"]),
                    image[base + 14:base + 16]
                )

    def test_controlled_tone_change(self):

        edited = [dict(row) for row in self.rows]

        for row in edited:
            if row["channel"] == "8":
                row["rx_tone"] = "141.3 Hz"

        candidate, changes = serialize_database(
            self.images[0],
            self.rows,
            edited,
        )

        diff = byte_diff(self.images[0], candidate)

        self.assertEqual(len(candidate), 49152)
        self.assertEqual(len(changes), 1)
        self.assertEqual(len(diff), 2)

        self.assertEqual(
            [item["offset"] for item in diff],
            [340, 341]
        )

        self.assertEqual(
            candidate[340:342],
            bytes.fromhex("8515")
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
