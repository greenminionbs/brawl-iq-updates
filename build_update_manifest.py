#!/usr/bin/env python3
"""Build the public BRAWL IQ update manifest from the four updater-managed files."""
from pathlib import Path
import hashlib, json
ROOT=Path(__file__).resolve().parent
VERSION=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
FILES=('index.html','server.py','updater.py','VERSION')
manifest={
  'version': VERSION,
  'notes': 'Alpha release: BRAWL IQ is branded DRAFT INTELLIGENCE · GREENMINION. The Draft Lab keeps the board-first layout with bans and picks beneath the board and the Brawler roster in the side rail. Brawler profiles include observed matchups, supported competitive modes/maps, and available Buffie references; dynamic ability values are labelled rather than guessed. Map cards target three recommendations using exact-map results first and clearly labelled mode-level fallbacks when exact-map evidence is insufficient. Stats tables are searchable and sortable. Recent Verified Matches and the separate Match History page are removed while underlying Ranked match data remains. The roster search placeholder is Search Brawler. Draft Brawler selection has no sort control and always displays names alphabetically A–Z; search and class filters preserve that order.',
  'files': {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}
}
path=ROOT/'updates'/'manifest.json'
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
print(f'Wrote {path} for {VERSION}')
