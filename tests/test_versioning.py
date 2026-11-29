import unittest
import tempfile

from pathlib import Path

from chomp.core.versioning import (
    next_version,
    configuration_base,
)


class VersioningTests(unittest.TestCase):

    def test_first_revision(self):

        with tempfile.TemporaryDirectory() as tmp:

            path, revision = next_version(
                Path(tmp) / "WOLFPACK.chomp.json"
            )

            self.assertEqual(revision, 1)
            self.assertTrue(
                path.name.startswith("WOLFPACK_v001_")
            )


    def test_sequential_revisions(self):

        with tempfile.TemporaryDirectory() as tmp:

            base = Path(tmp) / "WOLFPACK.chomp.json"

            first, revision = next_version(base)
            first.touch()

            second, revision = next_version(first)
            second.touch()

            third, revision = next_version(second)

            self.assertEqual(revision, 3)
            self.assertNotEqual(first, second)
            self.assertNotEqual(second, third)


    def test_historical_revision(self):

        with tempfile.TemporaryDirectory() as tmp:

            base = Path(tmp) / "WOLFPACK.chomp.json"

            first, _ = next_version(base)
            first.touch()

            second, _ = next_version(first)
            second.touch()

            third, revision = next_version(first)

            self.assertEqual(revision, 3)


    def test_independent_names(self):

        with tempfile.TemporaryDirectory() as tmp:

            first, _ = next_version(
                Path(tmp) / "WOLFPACK.chomp.json"
            )

            first.touch()

            second, revision = next_version(
                Path(tmp) / "FIELD.chomp.json"
            )

            self.assertEqual(revision, 1)


    def test_base_name(self):

        self.assertEqual(
            configuration_base(
                "WOLFPACK_v004_20261118T080000Z.chomp.json"
            ),
            "WOLFPACK"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
