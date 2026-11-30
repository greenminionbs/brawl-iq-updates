#!/usr/bin/env python3
"""Build the public BRAWL IQ update manifest from updater-managed files."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
FILES = ('index.html', 'server.py', 'updater.py', 'VERSION')
NOTES = "Roster search now expands filtered results in normal page flow instead of forcing a nested scroll area; a single matching Brawler is shown in a compact, readable result card. Typing in search skips map-stat aggregation and per-Brawler Pro metadata calculations so filtering stays responsive without changing recommendation scoring. In BAN PHASE, a Brawler banned by the opposing team remains visible and can also be recorded as your team's ban. Same-team duplicate bans and bans on already-picked Brawlers remain blocked. Mirrored bans are displayed in both team ban groups, marked BOTH, and can be removed independently without clearing the other team's entry. Pick availability, ban/pick recommendation logic, thresholds, weights, future-counter analysis, mode/map responsiveness, and all saved user data behavior remain unchanged."
manifest = {
    'version': VERSION,
    'notes': NOTES,
    'files': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES},
}
path = ROOT / 'updates' / 'manifest.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
print(f'Wrote {path} for {VERSION}')
