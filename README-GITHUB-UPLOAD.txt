BRAWL IQ — DRAFT INTELLIGENCE · GREENMINION — GITHUB UPLOAD

This is an ALPHA release. The public product branding is “DRAFT INTELLIGENCE · GREENMINION”;
release numbers are kept internal for the updater and are not shown as the product name.

Upload the CONTENTS of this folder to the ROOT of the public repository
https://github.com/greenminionbs/brawl-iq-updates on branch main.

Replace these files at the repository root: index.html, server.py, updater.py, VERSION, and build_update_manifest.py.
Then open the existing updates folder and replace updates/manifest.json.
Commit all changes to main. Do NOT upload this ZIP as a single file.

The normal BRAWL IQ updater installs only the four files listed in updates/manifest.json.
The manifest checksums are generated for this exact release. Do not edit any release files
after building the manifest unless you run build_update_manifest.py again.

Keep your local START_BRAWL_IQ.command, database, private_config.json, API key, player
roster, match database, and Corestats snapshots. They are not part of this public release.

This is an alpha build; statistics and recommendation coverage depend on the available competitive sample.
