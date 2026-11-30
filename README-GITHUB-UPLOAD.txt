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


RAPID DRAFT ENTRY UPDATE
- Type a full Brawler name in the Draft Brawler search and press Enter to add it immediately; or tap a roster tile.
- Ban Phase and Pick Phase are independent manual modes. Switch between them at any time; picks do not require six completed bans. Already-entered bans and picks remain on the board when switching.
- Pick recommendations unlock as soon as Pick Phase is selected and update as more bans are added.
- Ban entry automatically switches to the other team after three bans for the current side. Picks keep the configured 1-2-2-1-1-2 order regardless of when bans are entered.
- A Brawler already picked cannot be banned; banned or picked Brawlers cannot be selected again.
- Undo last entry follows the actual chronological order across mixed bans and picks. Ctrl/Cmd+Z also undoes the latest entry when focus is outside an input/select.

RAPID DRAFT ENTRY — LIVE MATCH WORKFLOW
1. Choose the mode, map, and which team has first pick.
2. Enter bans in BAN PHASE, or switch to PICK PHASE immediately if the teams are ready to start picking.
3. Switch between BAN PHASE and PICK PHASE whenever the live draft calls for it. The app keeps every valid entry when you switch.
4. In BAN PHASE, choose the active ban side. The app automatically switches to the other team after three bans for the current side. You can return to an unfinished side if necessary.
5. In PICK PHASE, the app assigns each pick automatically using the configured 1-2-2-1-1-2 sequence. Do not manually switch pick teams.
6. A Brawler cannot be both picked and banned, and cannot be selected more than once.
7. Pick recommendations appear as soon as PICK PHASE is selected. They use the bans recorded so far and refresh whenever more bans or picks are entered.
8. To enter quickly, click a Brawler tile, or type the Brawler's full name in the search box and press Enter. The search clears and stays focused after a successful typed entry.
9. Undo last entry (or Ctrl/Cmd+Z outside form fields) reverses the most recent ban or pick in actual entry order, even when you have switched phases several times.

The phase selector is always user-controlled. Completing all six bans while in BAN PHASE still automatically opens PICK PHASE as a convenience, but you never have to finish all bans before starting picks.
