BRAWL IQ — PRIVATE MAC VERSION
Created by Greenminion
================================

WHAT THIS IS
------------
BRAWL IQ runs on your own Mac and opens in your browser. It is not published
on the internet. The server listens only on 127.0.0.1 (localhost), which means
other people on your Wi-Fi or the public internet cannot open it.

No hosting account, public URL, website password, subscription, or paid plan
is needed. This is a local web app, not a signed standalone .app bundle.

FIRST-TIME SETUP
----------------
1. Install Python 3.11 or newer from:
   https://www.python.org/downloads/macos/
   (BRAWL IQ uses only Python's built-in libraries; there are no pip packages
   to install.)

2. Unzip BRAWL-IQ-MAC.zip. Move the BRAWL-IQ-MAC folder somewhere convenient,
   such as your Applications folder or Documents folder.

3. Double-click START_BRAWL_IQ.command.
   If macOS asks whether to open it, Control-click the file, choose Open,
   then confirm Open. This may be needed the first time for an unsigned script.

4. BRAWL IQ should open in your default browser at a local address such as
   http://127.0.0.1:54321. The port number may vary each time you start it.
   If the browser does not open automatically, copy the local address printed
   in the Terminal window into your browser.

5. Open DATA LAB in BRAWL IQ. Find the Supercell API section and enter your
   own API key. Use Verify & Save. The key is stored locally on this Mac.

GETTING A SUPERCELL API KEY
---------------------------
1. Visit https://developer.brawlstars.com/ and sign in.
2. Create an API key.
3. Add your current public IP address to the key's allowed IP addresses.
4. Paste the key into BRAWL IQ's DATA LAB and choose Verify & Save.

Do not send your API key to anyone or commit it to GitHub. Supercell may reject
requests if your network's public IP changes; update the allowed IP in the
Supercell Developer Portal if that happens.

START COLLECTING MATCH DATA
---------------------------
After your API key is verified, open DATA LAB and choose
"Start / run crawler now". The crawler automatically seeds from the available
ranked leaderboards, reads player battle logs, discovers other players from
those matches, and stores unique eligible Ranked 3v3 results locally.

The collector runs while BRAWL IQ is open on your Mac. Keep the Mac awake and
keep the Terminal window open for automatic collection. If you quit BRAWL IQ
or turn off the Mac, collection pauses; the saved database remains intact.

USING BRAWL IQ LATER
-------------------
Double-click START_BRAWL_IQ.command again. It will reopen BRAWL IQ. Your API
key, tracked players, settings, and matches remain saved between runs.

STOPPING BRAWL IQ
-----------------
Click the Terminal window that launched BRAWL IQ and press Control + C.
You can then close the Terminal window and browser tab.

WHERE YOUR DATA IS STORED
-------------------------
All private data is kept here:
~/Library/Application Support/BRAWL IQ/

Important files:
- brawl_iq.sqlite3: collected and imported match database
- private_config.json: API key and collector settings

Do not share private_config.json. To back up your data, copy the entire
"BRAWL IQ" folder from Application Support to a safe location.

TROUBLESHOOTING
---------------
- If the page does not open, look in the Terminal window for an error and
  open the http://127.0.0.1:PORT address printed there (the port number varies).
- If Python is missing or too old, install Python 3.11 or newer from python.org.
- If Supercell rejects the API key, verify that it is active and that its
  allowed IP matches your current public IP.
- If the crawler has no matches, check the collector status in DATA LAB and
  make sure a crawl has been started.

WHAT THE DATA MEANS
-------------------
- The public game-data source supplies Brawler, map, and mode metadata.
- The official Supercell API supplies player profiles, ranked leaderboard
  seed players, and recent player battle logs.
- The crawler's dataset is a growing sample, not a complete global archive.
- Matchup records describe team results when two Brawlers faced each other;
  they are not 1v1 duel win rates.
- Supercell's API does not expose ranked bans or draft order.
- Recommendations should show the actual number and scope of records used;
  low samples must not be presented as proven counters.

UNOFFICIAL FAN PROJECT
----------------------
BRAWL IQ is an unofficial fan-made project and is not affiliated with,
endorsed by, or sponsored by Supercell.


UPDATING BRAWL IQ WITHOUT REDOWNLOADING THE WHOLE APP
----------------------------------------------------
The app now includes an incremental updater in DATA LAB.

One-time update-source setup:
1. BRAWL IQ's source code must be stored in a PUBLIC GitHub repository. The
   repository contains app code only. Your match database and Supercell API
   key are stored outside this folder in Application Support and are not part
   of the update feed.
2. In DATA LAB, enter that repository as owner/repository and branch main,
   then choose Save update source.
3. Choose Check for updates. When a new version is available, choose Install
   update & restart. Only files whose SHA-256 checksums have changed are
   downloaded. BRAWL IQ backs up changed code files and restarts automatically.

The GitHub repository is a one-time update source. It is not where your match
records or API key are stored. The update source needs to be configured by the
BRAWL IQ maintainer before the in-app updater can find releases.

For the maintainer when publishing a new release:
1. Update VERSION to the new version number.
2. Run: python3 build_update_manifest.py
3. Commit/push the changed app files and updates/manifest.json to the public
   GitHub repository. Users then get the update through DATA LAB.

The updater never downloads or overwrites brawl_iq.sqlite3, private_config.json,
update_config.json, or anything inside ~/Library/Application Support/BRAWL IQ/.
