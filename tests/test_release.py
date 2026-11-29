import tempfile
import unittest
from pathlib import Path

from ops.release import read


class ReleaseManifestTests(unittest.TestCase):
    def test_only_changed_service_pin(self):
        with tempfile.TemporaryDirectory() as root:
            manifest = Path(root) / "release.env"
            manifest.write_text("# release manifest\nBOOKING_IMAGE=ghcr.io/motokh/rental-booking@sha256:" + "a" * 64)
            current = read(manifest)
            manifest.write_text("BOOKING_IMAGE=ghcr.io/motokh/rental-booking@sha256:" + "b" * 64)
            upgraded = read(manifest)
            self.assertEqual([key for key in current if current[key] != upgraded[key]], ["booking"])

    def test_mutable_tags_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            manifest = Path(root) / "release.env"
            manifest.write_text("BOOKING_IMAGE=ghcr.io/motokh/rental-booking:latest")
            with self.assertRaises(ValueError):
                read(manifest)
