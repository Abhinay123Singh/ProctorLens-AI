"""Checks for the hosted source-code offer without network access."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import os

from release_source import release_requires_revision, source_revision


class ReleaseSourceTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.revision = "a" * 40

    def test_clean_checkout_takes_precedence_over_stale_archive_configuration(self):
        (self.root / ".git").mkdir()
        responses = [SimpleNamespace(stdout=self.revision + "\n"), SimpleNamespace(stdout="")]
        with patch("release_source.subprocess.run", side_effect=responses):
            self.assertEqual(source_revision(self.root), self.revision)
        with patch("release_source.subprocess.run", side_effect=responses):
            self.assertEqual(source_revision(self.root, "b" * 40), self.revision)
        with patch("release_source.subprocess.run", side_effect=responses):
            self.assertEqual(source_revision(self.root, "feature/cloud-webcam"), self.revision)

    def test_dirty_checkout_never_claims_exact_source(self):
        (self.root / ".git").mkdir()
        with patch("release_source.subprocess.run", side_effect=[
            SimpleNamespace(stdout=self.revision), SimpleNamespace(stdout=" M app.py"),
        ]):
            self.assertIsNone(source_revision(self.root, self.revision))

    def test_source_archive_requires_valid_immutable_revision(self):
        self.assertIsNone(source_revision(self.root))
        self.assertIsNone(source_revision(self.root, "feature/cloud-webcam"))
        self.assertIsNone(source_revision(self.root, 123))
        self.assertEqual(source_revision(self.root, self.revision.upper()), self.revision)

    def test_hosted_source_requirement(self):
        with patch.dict(os.environ, PL_REQUIRE_EXACT_SOURCE="0"):
            self.assertTrue(release_requires_revision("demo.streamlit.app"))
            self.assertFalse(release_requires_revision("127.0.0.1:8501"))
        with patch.dict(os.environ, PL_REQUIRE_EXACT_SOURCE="1"):
            self.assertTrue(release_requires_revision("localhost"))
