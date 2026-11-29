#!/usr/bin/env python3
import hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
FILES=("index.html","server.py","updater.py","VERSION")
missing=[name for name in FILES if not (ROOT/name).is_file()]
if missing: raise SystemExit("Missing release files: "+", ".join(missing))
manifest={"version":(ROOT/"VERSION").read_text(encoding="utf-8").strip(),"notes":"BRAWL IQ release; see release notes for changes.","files":{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}}
out=ROOT/"updates"/"manifest.json"
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
print("Updated",out)
