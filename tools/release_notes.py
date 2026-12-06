"""Notes de release : extrait la section d'une version du CHANGELOG.md.

Usage : python3 tools/release_notes.py V1.7.713 [--changelog CHANGELOG.md] [--manifest custom_components/foxcat_energy/manifest.json]

Affiche la section « ## V1.7.713 » sur la sortie standard. Code de sortie 1 si la section est absente (le workflow
retombe alors sur ses notes habituelles). Un écart entre la version demandée et le manifeste est signalé sur la
sortie d'erreur, sans bloquer.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def extract_section(changelog: str, version: str) -> str | None:
    """Texte de la section ``## <version>`` (sans son titre), ou ``None``. ``V``/``v`` initial indifférent."""
    number = version.lstrip("vV")
    heading = re.compile(rf"^##\s+[vV]{re.escape(number)}\s*$", re.MULTILINE)
    match = heading.search(changelog)
    if not match:
        return None
    rest = changelog[match.end():]
    following = re.search(r"^##\s", rest, re.MULTILINE)
    body = rest[: following.start()] if following else rest
    body = body.strip()
    return body or None


def manifest_version(path: Path) -> str | None:
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("version"))
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--changelog", default="CHANGELOG.md")
    parser.add_argument("--manifest", default="custom_components/foxcat_energy/manifest.json")
    args = parser.parse_args(argv)
    declared = manifest_version(Path(args.manifest))
    if declared and declared != args.version.lstrip("vV"):
        print(f"Attention : le manifeste est en {declared}, la release demandée est {args.version}.", file=sys.stderr)
    try:
        text = Path(args.changelog).read_text(encoding="utf-8")
    except OSError as err:
        print(f"CHANGELOG illisible : {err}", file=sys.stderr)
        return 1
    section = extract_section(text, args.version)
    if section is None:
        print(f"Aucune section « {args.version} » dans {args.changelog}.", file=sys.stderr)
        return 1
    print(section)
    return 0


if __name__ == "__main__":
    sys.exit(main())
