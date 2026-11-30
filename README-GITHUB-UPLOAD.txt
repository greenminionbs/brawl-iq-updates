BRAWL IQ — DRAFT INTELLIGENCE · GREENMINION — GITHUB UPLOAD

This is an ALPHA release. The public product branding is “DRAFT INTELLIGENCE · GREENMINION”; release identifiers are internal to the updater and are not shown as the product name.

Upload the CONTENTS of this folder to the ROOT of the public repository
https://github.com/greenminionbs/brawl-iq-updates on branch main.

Replace these files at the repository root: index.html, server.py, updater.py, VERSION, and build_update_manifest.py.
Then open the existing updates folder and replace updates/manifest.json.
Commit all changes to main. Do NOT upload this ZIP as a single file.

This release changes draft intelligence in three places:
- First-pick ban advice protects your projected opener and recommends supported counters to ban.
- Second-pick ban advice identifies and prioritizes the opponent’s projected best first pick to deny.
- Opponent Threat shows the three strongest eligible replies into your revealed composition, using the opponent’s projected draft slot and supported map/mode/matchup evidence.
- Recommended Builds now explains what the selected Gadget and Star Power do and why they fit the mode objective, shows available competitive option win-rate comparisons, and explains each gear effect and the conditions where it is useful.

The build comparison data is a dated competitive snapshot from November 23, 2026, not a live feed. Reported win rates are observational and are not proof that an ability caused the result. Gear priorities are individually ranked; the exact two-gear combination was not separately tested. Map-specific conditions such as bush density are described as conditions for the user to apply, not guessed automatically by the app.

The normal BRAWL IQ updater installs only the four files listed in updates/manifest.json. The manifest checksums are generated for this exact release. Do not edit any release files after building the manifest unless you run build_update_manifest.py again.

Keep your local START_BRAWL_IQ.command, database, private_config.json, update_config.json, API key, player roster, match database, and Corestats snapshots. They are not part of this public release.

This is an alpha build; statistics and recommendation coverage depend on the available competitive sample.
