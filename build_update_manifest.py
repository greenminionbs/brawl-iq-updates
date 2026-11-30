#!/usr/bin/env python3
"""Build the public BRAWL IQ update manifest from updater-managed files."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
FILES = ('index.html', 'server.py', 'updater.py', 'VERSION')
NOTES = "Draft Best Picks now returns three recommendations whenever at least three unbanned and unpicked candidates have >=1.0% Masters–Pro usage. Exact-map evidence is prioritized; remaining slots are filled from selected-mode Masters–Pro usage and win-rate data with explicit MODE FALLBACK labels. Brawlers below 1.0% usage are never used as filler. Risky picks, ban recommendations, opponent threats, future-counter scoring, draft ordering, search, mirrored bans, map/mode responsiveness and all saved user data behavior remain unchanged."
manifest = {
    'version': VERSION,
    'notes': NOTES,
    'files': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES},
}
path = ROOT / 'updates' / 'manifest.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
print(f'Wrote {path} for {VERSION}')
