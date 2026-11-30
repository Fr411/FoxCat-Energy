"""Concordance des versions : moteur, manifeste, dashboards et filigrane de l'Accueil."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
VERSIONS = COMPONENT / "dashboard" / "versions"
VARIANTS = {
    "tablet": ("dashboard_v", "manifest_v", "TABLETTE"),
    "mobile": ("dashboard_mobile_v", "manifest_mobile_v", "MOBILE"),
}


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("-")[0].split("."))


def _latest(prefix: str) -> str:
    found = []
    for path in VERSIONS.glob(f"{prefix}*.yaml"):
        match = re.fullmatch(re.escape(prefix) + r"(\d+(?:\.\d+)+)\.yaml", path.name)
        if match:
            found.append(match.group(1))
    return max(found, key=_key)


class EngineVersionTests(unittest.TestCase):
    def test_const_version_matches_the_manifest(self):
        const = (COMPONENT / "const.py").read_text(encoding="utf-8")
        declared = re.search(r'^VERSION\s*=\s*"([^"]+)"', const, re.M).group(1)
        manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(declared, manifest, "const.VERSION et manifest.json doivent porter la même version")

    def test_changelog_and_journal_name_the_current_version(self):
        manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))["version"]
        root = COMPONENT.parents[1]
        self.assertIn(f"## V{manifest}", (root / "CHANGELOG.md").read_text(encoding="utf-8"))
        self.assertIn(f"| {manifest} |", (root / "JOURNAL_VERSIONS.md").read_text(encoding="utf-8"))


class DashboardVersionTests(unittest.TestCase):
    def test_tablet_and_mobile_share_the_latest_version(self):
        self.assertEqual(_latest("dashboard_v"), _latest("dashboard_mobile_v"))

    def test_manifest_matches_the_file_version_and_is_recommended(self):
        for variant, (prefix, manifest_prefix, _label) in VARIANTS.items():
            version = _latest(prefix)
            manifest = json.loads((VERSIONS / f"{manifest_prefix}{version}.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["dashboard_version"], version, variant)
            self.assertEqual(manifest["variant"], variant)
            self.assertTrue(manifest["recommended"], variant)
            self.assertIn(version, manifest["name"], variant)

    def test_home_page_watermark_shows_engine_and_dashboard_versions(self):
        for variant, (prefix, _manifest_prefix, label) in VARIANTS.items():
            version = _latest(prefix)
            text = (VERSIONS / f"{prefix}{version}.yaml").read_text(encoding="utf-8")
            self.assertIn(f"DASHBOARD {label} {version}", text, f"filigrane absent ou périmé ({variant})")
            self.assertIn("[[foxcat:diagnostic.engine_version]]", text)
            # Le filigrane appartient à la page d'accueil : aucune autre vue ne commence entre les deux.
            at = text.index(f"DASHBOARD {label} {version}")
            home = text.rindex("  title: Accueil", 0, at)
            self.assertIsNone(re.search(r"\n- (type|title):", text[home:at]), variant)

    def test_latest_dashboards_carry_no_stale_version_labels(self):
        for prefix, _m, _label in VARIANTS.values():
            text = (VERSIONS / f"{prefix}{_latest(prefix)}.yaml").read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?:FOXCAT ENERGY|FoxCat Energy|COMPTABILISÉ|EMS) V1\.[0-9]+\.[0-9]+", text), [])
            self.assertNotIn("Version 1.7.0", text)


if __name__ == "__main__":
    unittest.main()
