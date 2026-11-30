#!/usr/bin/env python3
"""Build the public BRAWL IQ update manifest from the updater-managed files."""
from pathlib import Path
import hashlib, json
ROOT=Path(__file__).resolve().parent
VERSION=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
FILES=('index.html','server.py','updater.py','VERSION')
manifest={
  'version': VERSION,
  'notes': "Alpha update: public branding remains DRAFT INTELLIGENCE · GREENMINION. The Draft Lab keeps its board-first layout, alphabetical Brawler rail, and the existing draft recommendations. Ban intelligence now has distinct first-pick and second-pick strategies: protect your projected opener by targeting evidence-backed counters when picking first, or deny the opponent's projected opener when picking second. The Opponent Threat panel shows the three strongest eligible enemy replies, scored at the opponent's projected pick position against the revealed blue composition, with map/mode evidence and supported matchup notes. Recommended builds now explain selected Gadget and Star Power functions, display the November 23 competitive option-rate comparison where available, explain the effect and tactical use of each gear priority, and distinguish individual gear rankings from a tested two-gear combination. Search, roster A–Z order, map recommendations, Stats, and local data preservation remain unchanged. Local database, API credentials, launcher, player roster, match history and Corestats snapshots are not part of this update.",
  'files': {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}
}
path=ROOT/'updates'/'manifest.json'
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
print(f'Wrote {path} for {VERSION}')
