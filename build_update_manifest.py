#!/usr/bin/env python3
"""Build the public BRAWL IQ update manifest from updater-managed files."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
FILES = ('index.html', 'server.py', 'updater.py', 'VERSION')
NOTES = 'Alpha update: draft phases are now user-switchable. You can alternate between Ban Phase and Pick Phase at any time without losing entries. Pick recommendations unlock when you switch into Pick Phase and update as further bans are recorded. The established 1-2-2-1-1-2 pick order is preserved, each team still has three ban slots, the ban side automatically switches after three bans, and completing all six bans while in Ban Phase still opens Pick Phase. A Brawler already picked cannot be banned; banned or picked Brawlers cannot be selected again. Undo last entry now follows actual chronological entry order across mixed bans and picks. Existing first-pick/second-pick strategy, opponent threats, build explanations, alphabetical roster, Greenminion branding, and local data preservation remain unchanged. Local database, API credentials, launcher, player roster, match history and Corestats snapshots are not part of this update.'
manifest = {
    'version': VERSION,
    'notes': NOTES,
    'files': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES},
}
path = ROOT / 'updates' / 'manifest.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
print(f'Wrote {path} for {VERSION}')
