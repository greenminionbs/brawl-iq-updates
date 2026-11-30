#!/usr/bin/env python3
"""Build the public BRAWL IQ update manifest from updater-managed files."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
FILES = ('index.html', 'server.py', 'updater.py', 'VERSION')
NOTES = 'Alpha performance correction based on the flexible ban/pick draft release. Selecting a mode now updates the mode indicator and map options immediately, then refreshes draft intelligence on the next animation frame. The mode-change handler no longer runs the unrelated full Maps-page renderer or repeats the picker/ban renderer. Prepared evidence records are cached until match data changes. Lossless indexes by Brawler, opposing pair, mode, and map/mode replace repeated full-history scans; candidate baselines, pair evidence, exact-team evidence, map statistics, and imported Corestats snapshot rankings are memoized for the current evidence set. No candidate shortlist caps, sample thresholds, scoring weights, or future-counter analysis were reduced. The full recommendation candidate set and future-counter simulation remain enabled. The Maps page still renders fully when opened. Flexible Ban/Pick phase switching, rapid name entry, Greenminion branding, all existing recommendation logic, and local data preservation remain unchanged.'
manifest = {
    'version': VERSION,
    'notes': NOTES,
    'files': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES},
}
path = ROOT / 'updates' / 'manifest.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
print(f'Wrote {path} for {VERSION}')
