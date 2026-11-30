BRAWL IQ ALPHA-9 — GITHUB UPLOAD FILES

Upload the CONTENTS of this folder (not the ZIP itself) to the ROOT of:
https://github.com/greenminionbs/brawl-iq-updates
Branch: main

Replace these root files: index.html, server.py, updater.py, VERSION, build_update_manifest.py
Also replace updates/manifest.json

Do not upload local database files, private_config.json, API keys, update_config.json, Corestats snapshots, roster cache, or match data. Keep START_BRAWL_IQ.command on your Mac.

Recommendation rules in this release:
- Map shortlist: >=1.5% Masters-to-Pro mode pick rate, plus published exact-map top-five evidence (or imported Pro map snapshot with >=15 appearances and win data).
- Safe picks: up to 3; >=1.5% Masters-to-Pro mode pick rate plus exact-map win-rate evidence; rank prioritizes usage, then win rate, then draft fit.
- Risky picks: up to 2; >=1.0% Masters-to-Pro usage plus 55%+ exact-map win rate or a published map-counter result. Local matchups alone cannot qualify.
- Ban suggestions: >=1.5% competitive usage; rank prioritizes usage and imported Pro ban rate before map fit/counter context.
- Draft recommendations and draft-ranked picker sorting remain hidden until all six bans are complete.
- Data Lab's removed scanned-player section stays removed; background scanning remains intact.

Competitive mode-rate snapshot is dated 2026-11-29; do not represent it as live data.
