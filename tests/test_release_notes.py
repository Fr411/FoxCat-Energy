"""Outil de release : extraction des notes depuis le CHANGELOG."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release_notes", ROOT / "tools" / "release_notes.py")
rn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rn)

SAMPLE = "# Changelog\n\n## V1.7.713\n\n- a\n- b\n\n## V1.7.712\n\n- c\n"


class ReleaseNotes(unittest.TestCase):
    def test_section_extraite_sans_la_suivante(self):
        self.assertEqual(rn.extract_section(SAMPLE, "V1.7.713"), "- a\n- b")
        self.assertEqual(rn.extract_section(SAMPLE, "1.7.712"), "- c")

    def test_version_absente(self):
        self.assertIsNone(rn.extract_section(SAMPLE, "V1.7.999"))
        self.assertIsNone(rn.extract_section(SAMPLE, "V1.7.71"))

    def test_changelog_reel_contient_la_version_du_manifeste(self):
        version = rn.manifest_version(ROOT / "custom_components" / "foxcat_energy" / "manifest.json")
        self.assertTrue(version)
        self.assertIsNotNone(rn.extract_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version))


if __name__ == "__main__":
    unittest.main()
