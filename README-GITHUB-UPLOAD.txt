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
- A picked Brawler cannot be banned. Each team can ban a Brawler once; if both teams ban the same Brawler, both bans are shown separately as a mirrored ban. A banned Brawler cannot be picked.
- Undo last entry follows the actual chronological order across mixed bans and picks. Ctrl/Cmd+Z also undoes the latest entry when focus is outside an input/select.

RAPID DRAFT ENTRY — LIVE MATCH WORKFLOW
1. Choose the mode, map, and which team has first pick.
2. Enter bans in BAN PHASE, or switch to PICK PHASE immediately if the teams are ready to start picking.
3. Switch between BAN PHASE and PICK PHASE whenever the live draft calls for it. The app keeps every valid entry when you switch.
4. In BAN PHASE, choose the active ban side. The app automatically switches to the other team after three bans for the current side. You can return to an unfinished side if necessary.
5. In PICK PHASE, the app assigns each pick automatically using the configured 1-2-2-1-1-2 sequence. Do not manually switch pick teams.
6. A picked Brawler cannot be banned. Each team may record the same Brawler as a ban once; mirrored bans appear under both teams. Banned Brawlers cannot be picked.
7. Pick recommendations appear as soon as PICK PHASE is selected. They use the bans recorded so far and refresh whenever more bans or picks are entered.
8. To enter quickly, click a Brawler tile, or type the Brawler's full name in the search box and press Enter. The search clears and stays focused after a successful typed entry.
9. Undo last entry (or Ctrl/Cmd+Z outside form fields) reverses the most recent ban or pick in actual entry order, even when you have switched phases several times.

The phase selector is always user-controlled. Completing all six bans while in BAN PHASE still automatically opens PICK PHASE as a convenience, but you never have to finish all bans before starting picks.


MODE-SELECTION RESPONSIVENESS CORRECTION
- Based specifically on the flexible ban/pick draft release. Changing the Game mode selector now updates the selected mode label and map dropdown immediately, then schedules the complete draft refresh for the next browser animation frame. Rapid mode changes are coalesced so obsolete intermediate refreshes are skipped.
- Selecting a mode no longer re-renders the separate full Maps page. The Maps page still renders normally when opened from navigation or when its own filter changes.
- Removed duplicate calls: the mode change now runs one full recommendation refresh, which already refreshes the Brawler picker, ban recommendations, opponent threats, and match intelligence. Map selection, phase switches, side changes, undo, clear and unban actions were also consolidated so they do not render the same panels twice.
- Prepared match evidence is reused until the underlying API/local match arrays or their lengths change. Lossless indexes by Brawler, opposing Brawler pair, mode and map/mode replace repeated full-history scans. Per-evidence caches reuse candidate baselines, pair evidence, exact-team evidence and map statistics. Imported Corestats snapshot lookup and sorted rankings are cached.
- These are computation-reuse changes only. No Brawler candidates are removed, no thresholds or scoring weights are changed, and full future-counter simulation remains enabled. The Maps page and complete draft analyses remain available.

This release's internal updater version is ALPHA-GREENMINION-20261130-ROSTER-SEARCH-MIRROR-BAN-FIX. Public product branding remains “DRAFT INTELLIGENCE · GREENMINION” and the UI continues to label the release simply “ALPHA.”


ROSTER SEARCH + MIRRORED BAN CORRECTION
- Search results expand in normal page flow with no nested roster scrollbar. Search results use a responsive compact grid, and a single result displays as a readable horizontal card.
- Search input filters only the roster while typing; it skips map-stat aggregation and per-Brawler Pro metadata calculations. This does not change recommendation scoring or analysis depth.
- In BAN PHASE, a Brawler banned by the opposing team remains visible and can be selected to record the other team's ban. The same team cannot ban the same Brawler twice, and a picked Brawler cannot be banned.
- Mirrored bans are shown in both team ban groups with a BOTH marker. Each team's ban can be removed independently, and Undo last continues to use chronological entry history.


THREE BEST PICKS UPDATE
- The Draft Best Picks panel now fills three positions from exact-map Masters–Pro evidence first, then selected-mode Masters–Pro evidence if exact-map evidence is sparse.
- Mode-level fallback cards are explicitly labelled MODE FALLBACK; they are not presented as exact-map proof.
- Minimum competitive usage for this fallback path is 1.0%. Brawlers below 1.0% are never used as filler.
- If fewer than three eligible unbanned/unpicked candidates remain (for example, in account-restricted mode), BRAWL IQ explains the limitation rather than inventing recommendations.
- Risky Picks remain a separate additional section. Ban strategy, opponent threats, future-counter analysis and all recommendation scoring remain intact.
