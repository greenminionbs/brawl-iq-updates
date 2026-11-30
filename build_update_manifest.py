#!/usr/bin/env python3
import hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
FILES=("index.html","server.py","updater.py","VERSION")
manifest={"version":(ROOT/"VERSION").read_text().strip(),"notes":"ALPHA-9: Masters-to-Pro usage floors, exact-map evidence gates, usage-first bans, and ban-phase recommendation lock.","files":{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}}
out=ROOT/"updates"/"manifest.json"
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(manifest,indent=2)+"\n")
print(out)
