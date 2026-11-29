import unittest
import struct

from chomp.core.serializer import (
    encode_frequency,
    encode_tone,
    encode_name,
    patch_record,
    serialize_database,
    byte_diff,
    RECORD_SIZE,
    CHANNEL_COUNT,
)


class SerializerTests(unittest.TestCase):

    def setUp(self):

        self.original = {
            "channel": "8",
            "name": "",
            "rx_mhz": "420.075000",
            "tx_mhz": "420.075000",
            "rx_tone": "127.3 Hz",
            "tx_tone": "127.3 Hz",
            "power": "High",
            "bandwidth": "Wide",
            "scan": "Add",
        }

        record = bytearray(RECORD_SIZE)

        record[4:6] = bytes.fromhex("f914")
        record[6:10] = encode_frequency("420.075000")
        record[10:14] = encode_frequency("420.075000")
        record[14:16] = bytes.fromhex("f914")
        record[32:48] = b"\xff" * 16

        self.record = bytes(record)

    def test_frequency_encoding(self):

        self.assertEqual(
            struct.unpack(
                "<I", encode_frequency("440.075000")
            )[0],
            44007500
        )

    def test_ctcss_encoding(self):

        self.assertEqual(
            encode_tone("67.0 Hz"),
            bytes.fromhex("9e12")
        )

        self.assertEqual(
            encode_tone("127.3 Hz"),
            bytes.fromhex("f914")
        )

        self.assertEqual(
            encode_tone("141.3 Hz"),
            bytes.fromhex("8515")
        )

    def test_dcs_encoding(self):

        self.assertEqual(
            encode_tone("D023N"),
            bytes.fromhex("1320")
        )

        self.assertEqual(
            encode_tone("D754N"),
            bytes.fromhex("ec21")
        )

    def test_unchanged_record(self):

        result, changes = patch_record(
            self.record,
            self.original,
            dict(self.original)
        )

        self.assertEqual(result, self.record)
        self.assertEqual(changes, [])

    def test_single_tone_change(self):

        edited = dict(self.original)
        edited["rx_tone"] = "141.3 Hz"

        result, changes = patch_record(
            self.record,
            self.original,
            edited
        )

        self.assertEqual(
            result[4:6],
            bytes.fromhex("8515")
        )

        self.assertEqual(result[:4], self.record[:4])
        self.assertEqual(result[6:], self.record[6:])
        self.assertEqual(len(changes), 1)

    def test_name_encoding(self):

        self.assertEqual(
            encode_name("WOLFPACK"),
            b"WOLFPACK" + b"\xff" * 8
        )

    def test_name_overflow(self):

        with self.assertRaises(ValueError):
            encode_name("X" * 17)

    def test_invalid_frequency(self):

        with self.assertRaises(ValueError):
            encode_frequency("440.075001")

    def test_unverified_dcs_polarity(self):

        with self.assertRaises(ValueError):
            encode_tone("D023I")

    def test_protected_field(self):

        edited = dict(self.original)
        edited["power"] = "Low"

        with self.assertRaises(ValueError):
            patch_record(
                self.record,
                self.original,
                edited
            )

    def test_database_isolation(self):

        data = bytearray(
            b"\xff" * RECORD_SIZE * CHANNEL_COUNT
        )

        offset = 7 * RECORD_SIZE

        data[offset:offset + RECORD_SIZE] = self.record

        edited = dict(self.original)
        edited["rx_tone"] = "141.3 Hz"

        candidate, changes = serialize_database(
            bytes(data),
            [self.original],
            [edited],
        )

        diff = byte_diff(bytes(data), candidate)

        self.assertEqual(len(candidate), 49152)
        self.assertEqual(len(diff), 2)

        self.assertEqual(
            [row["offset"] for row in diff],
            [340, 341]
        )

        self.assertEqual(len(changes), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
