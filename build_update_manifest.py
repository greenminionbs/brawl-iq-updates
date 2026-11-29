#!/usr/bin/env python3
"""Rebuild the BRAWL IQ GitHub update manifest from the release files."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RELEASE_FILES = ("index.html", "server.py", "updater.py", "VERSION")
NOTES = (
    "BRAWL IQ ALPHA-7 release. Includes draft recommendation updates, Data Lab UI cleanup, "
    "and the in-app updater repair. Existing local database and private settings are not included."
)

files = {}
for name in RELEASE_FILES:
    path = ROOT / name
    if not path.is_file():
        raise SystemExit(f"Missing release file: {name}")
    files[name] = hashlib.sha256(path.read_bytes()).hexdigest()

version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
manifest = {"version": version, "notes": NOTES, "files": files}
out = ROOT / "updates" / "manifest.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(f"Wrote {out} for version {version}")
