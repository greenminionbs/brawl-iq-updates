#!/usr/bin/env python3
"""BRAWL IQ local collector. Python standard library only."""
from __future__ import annotations

import csv
from contextlib import contextmanager
import hashlib
from html.parser import HTMLParser
import hmac
import http.cookies
import io
import json
import math
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("BRAWL_IQ_DATA_DIR", str(ROOT))).expanduser().resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "brawl_iq.sqlite3"
CONFIG_PATH = DATA_DIR / "private_config.json"
CORESTATS_PATH = DATA_DIR / "corestats_snapshots.json"
CORESTATS_LOCK = threading.Lock()
UPDATE_CONFIG_PATH = ROOT / "update_config.json"
API_BASE = "https://api.brawlstars.com/v1"
PUBLIC_MODE = os.environ.get("BRAWL_IQ_PUBLIC_MODE", "0").strip().lower() in {"1", "true", "yes"}
HOST = "0.0.0.0" if PUBLIC_MODE else "127.0.0.1"
PORT = int(os.environ.get("PORT", "8765"))
SESSION_COOKIE = "brawl_iq_session"
SESSION_SECONDS = 30 * 24 * 60 * 60
LOGIN_ATTEMPTS: dict[str, list[float]] = {}
LOGIN_ATTEMPTS_LOCK = threading.Lock()
DEFAULT_INTERVAL_MINUTES = 15
DEFAULT_PLAYERS_PER_CYCLE = 50
PLAYER_REFRESH_HOURS = 6
LEADERBOARD_REFRESH_HOURS = 24
CRAWL_REGIONS = ["global", "US"]
CONFIG_LOCK = threading.Lock()
DB_LOCK = threading.Lock()
SYNC_LOCK = threading.Lock()
SYNC_STATE_LOCK = threading.Lock()
SYNC_STATE: dict[str, Any] = {
    "running": False,
    "startedAt": None,
    "finishedAt": None,
    "currentPlayer": None,
    "playersDone": 0,
    "playersTotal": 0,
    "newMatches": 0,
    "scanned": 0,
    "discoveredPlayers": 0,
    "seededPlayers": 0,
    "queueSize": 0,
    "phase": "idle",
    "lastMessage": "Crawler is ready. Top global/US player rankings seed a high-lobby-biased crawl; only Ranked matches are saved.",
}


def _persisted_secret(filename: str, env_name: str, nbytes: int = 32) -> str:
    supplied = os.environ.get(env_name, "").strip()
    if supplied:
        return supplied
    path = DATA_DIR / filename
    try:
        value = path.read_text("utf-8").strip()
        if value:
            return value
    except OSError:
        pass
    value = secrets.token_urlsafe(nbytes)
    try:
        path.write_text(value, encoding="utf-8")
        os.chmod(path, 0o600)
    except OSError:
        if PUBLIC_MODE:
            raise RuntimeError(f"Cannot persist {filename}; configure {env_name} as a hosting secret.")
    return value


if PUBLIC_MODE:
    ACCESS_PASSWORD = os.environ.get("BRAWL_IQ_ACCESS_PASSWORD", "")
    if len(ACCESS_PASSWORD) < 12:
        raise RuntimeError("Public mode requires BRAWL_IQ_ACCESS_PASSWORD to be at least 12 characters.")
    PRIVATE_PATH = os.environ.get("BRAWL_IQ_PRIVATE_PATH", "").strip().strip("/")
    if not PRIVATE_PATH:
        PRIVATE_PATH = _persisted_secret(".private_path", "BRAWL_IQ_PRIVATE_PATH", 24)
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,100}", PRIVATE_PATH):
        raise RuntimeError("BRAWL_IQ_PRIVATE_PATH must be 24-100 URL-safe letters, numbers, underscores, or hyphens.")
    BASE_PATH = "/" + PRIVATE_PATH
    SESSION_SECRET = _persisted_secret(".session_secret", "BRAWL_IQ_SESSION_SECRET", 48)
else:
    ACCESS_PASSWORD = ""
    PRIVATE_PATH = ""
    BASE_PATH = ""
    SESSION_SECRET = ""


def _session_signature(payload: str) -> str:
    return hmac.new(SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _make_session() -> str:
    payload = f"{int(time.time()) + SESSION_SECONDS}:{secrets.token_urlsafe(16)}"
    return payload + "." + _session_signature(payload)


def _valid_session(cookie_header: str | None) -> bool:
    if not PUBLIC_MODE or not cookie_header:
        return not PUBLIC_MODE
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(cookie_header)
        morsel = jar.get(SESSION_COOKIE)
        if morsel is None:
            return False
        token = morsel.value
        payload, signature = token.rsplit(".", 1)
        expiry_text, _nonce = payload.split(":", 1)
        if int(expiry_text) < int(time.time()):
            return False
        return hmac.compare_digest(signature, _session_signature(payload))
    except (ValueError, TypeError, http.cookies.CookieError):
        return False


def _login_limited(ip: str) -> bool:
    now = time.time()
    with LOGIN_ATTEMPTS_LOCK:
        attempts = [t for t in LOGIN_ATTEMPTS.get(ip, []) if now - t < 900]
        LOGIN_ATTEMPTS[ip] = attempts
        return len(attempts) >= 8


def _record_login_failure(ip: str) -> None:
    with LOGIN_ATTEMPTS_LOCK:
        LOGIN_ATTEMPTS.setdefault(ip, []).append(time.time())


def _clear_login_failures(ip: str) -> None:
    with LOGIN_ATTEMPTS_LOCK:
        LOGIN_ATTEMPTS.pop(ip, None)


class ApiError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_config() -> dict[str, Any]:
    with CONFIG_LOCK:
        try:
            obj = json.loads(CONFIG_PATH.read_text("utf-8"))
            if not isinstance(obj, dict):
                return {}
            return obj
        except (OSError, json.JSONDecodeError):
            return {}


def save_config(config: dict[str, Any]) -> None:
    with CONFIG_LOCK:
        temp = CONFIG_PATH.with_suffix(".tmp")
        temp.write_text(json.dumps(config, indent=2), encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(CONFIG_PATH)
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except OSError:
            pass



def _sanitize_corestats_snapshots(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("Corestats snapshots must be a list of at most 100 entries.")

    def number(raw: Any, default: float = 0.0, low: float = 0.0, high: float = 100000.0) -> float:
        try:
            result = float(raw)
        except (TypeError, ValueError):
            return default
        if not math.isfinite(result):
            return default
        return max(low, min(high, result))

    cleaned: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        map_name = str(item.get("map") or "").strip()[:100]
        mode_name = str(item.get("mode") or "").strip()[:40]
        if not map_name or not mode_name:
            continue
        try:
            total_sets = int(number(item.get("totalSets"), 0, 1, 100000))
            sets_with_bans = int(number(item.get("setsWithBans"), 0, 0, 100000))
        except (TypeError, ValueError):
            continue
        if total_sets < 1 or sets_with_bans > total_sets:
            continue
        window_days = int(number(item.get("windowDays"), 30, 14, 90))
        if window_days not in (14, 30, 60, 90):
            window_days = 30
        as_of = str(item.get("asOf") or "")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
            as_of = utc_now()[:10]
        rows = item.get("brawlers")
        if not isinstance(rows, list):
            continue
        safe_rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in rows[:250]:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()[:64]
            key = re.sub(r"[^a-z0-9]", "", name.lower())
            if not name or not key or key in seen:
                continue
            seen.add(key)
            safe_rows.append({
                "name": name,
                "sets": int(number(row.get("sets"), 0, 0, 100000)),
                "pickRate": number(row.get("pickRate"), 0, 0, 100),
                "banRate": number(row.get("banRate"), 0, 0, 100),
                "presenceRate": number(row.get("presenceRate"), 0, 0, 100),
                "winRate": number(row.get("winRate"), 50, 0, 100),
                "wins": number(row.get("wins"), 0, 0, 100000),
                "losses": number(row.get("losses"), 0, 0, 100000),
            })
        if not safe_rows:
            continue
        cleaned.append({
            "source": "Corestats Pro Scrim Meta",
            "map": map_name, "mode": mode_name, "totalSets": total_sets,
            "setsWithBans": sets_with_bans, "windowDays": window_days,
            "tiers": str(item.get("tiers") or "S,A")[:32], "asOf": as_of,
            "brawlers": safe_rows,
        })
    return cleaned


def load_corestats_snapshots() -> list[dict[str, Any]]:
    with CORESTATS_LOCK:
        try:
            raw = CORESTATS_PATH.read_text("utf-8")
            if len(raw.encode("utf-8")) > 1_000_000:
                return []
            obj = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            return []
        try:
            return _sanitize_corestats_snapshots(obj.get("snapshots", [])) if isinstance(obj, dict) else []
        except ValueError:
            return []


def save_corestats_snapshots(value: Any) -> list[dict[str, Any]]:
    cleaned = _sanitize_corestats_snapshots(value)
    payload = json.dumps({"snapshots": cleaned}, ensure_ascii=False, indent=2) + "\n"
    if len(payload.encode("utf-8")) > 1_000_000:
        raise ValueError("Imported Corestats data is too large to save (1 MB maximum).")
    with CORESTATS_LOCK:
        temp = CORESTATS_PATH.with_suffix(".tmp")
        temp.write_text(payload, encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(CORESTATS_PATH)
        try:
            os.chmod(CORESTATS_PATH, 0o600)
        except OSError:
            pass
    return cleaned

def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def database():
    conn = db_connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with DB_LOCK, database() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tracked_players (
                tag TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                trophies INTEGER,
                highest_trophies INTEGER,
                added_at TEXT NOT NULL,
                last_sync TEXT,
                last_error TEXT,
                matches_added INTEGER NOT NULL DEFAULT 0,
                discovery_depth INTEGER NOT NULL DEFAULT 0,
                discovered_from TEXT,
                is_seed INTEGER NOT NULL DEFAULT 0,
                next_sync_at TEXT,
                rank_name TEXT,
                rank_tier INTEGER,
                ranked_elo INTEGER
            )
        """)
        # Migrate databases created by earlier BRAWL IQ builds without deleting data.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(tracked_players)").fetchall()}
        migrations = {
            "discovery_depth": "INTEGER NOT NULL DEFAULT 0",
            "discovered_from": "TEXT",
            "is_seed": "INTEGER NOT NULL DEFAULT 0",
            "next_sync_at": "TEXT",
            "rank_name": "TEXT",
            "rank_tier": "INTEGER",
            "ranked_elo": "INTEGER",
        }
        for column, declaration in migrations.items():
            if column not in columns:
                conn.execute(f"ALTER TABLE tracked_players ADD COLUMN {column} {declaration}")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                match_id TEXT PRIMARY KEY,
                battle_time TEXT NOT NULL,
                mode TEXT NOT NULL,
                map TEXT NOT NULL,
                battle_type TEXT NOT NULL,
                team_a_json TEXT NOT NULL,
                team_b_json TEXT NOT NULL,
                winner TEXT NOT NULL CHECK (winner IN ('A','B','D')),
                source_tag TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                rank_tier INTEGER,
                rank_bracket TEXT
            )
        """)
        match_columns = {row[1] for row in conn.execute("PRAGMA table_info(matches)").fetchall()}
        if "rank_tier" not in match_columns:
            conn.execute("ALTER TABLE matches ADD COLUMN rank_tier INTEGER")
        if "rank_bracket" not in match_columns:
            conn.execute("ALTER TABLE matches ADD COLUMN rank_bracket TEXT")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS player_rank_cache (
                tag TEXT PRIMARY KEY,
                rank_name TEXT NOT NULL,
                rank_tier INTEGER NOT NULL,
                ranked_elo INTEGER,
                fetched_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_mode_map ON matches(mode, map)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_battle_time ON matches(battle_time)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_rank_tier ON matches(rank_tier)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_players_queue ON tracked_players(discovery_depth, next_sync_at, last_sync)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pro_roster (
                tag TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                team TEXT NOT NULL DEFAULT '',
                added_at TEXT NOT NULL,
                last_profile_check TEXT
            )
        """)
        pro_cols = {row[1] for row in conn.execute("PRAGMA table_info(pro_roster)").fetchall()}
        if "last_pro_sync" not in pro_cols:
            conn.execute("ALTER TABLE pro_roster ADD COLUMN last_pro_sync TEXT")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pro_matches (
                match_id TEXT PRIMARY KEY, source_type TEXT NOT NULL, battle_time TEXT NOT NULL,
                mode TEXT NOT NULL, map TEXT NOT NULL, battle_type TEXT NOT NULL,
                team_a_json TEXT NOT NULL, team_b_json TEXT NOT NULL, winner TEXT NOT NULL,
                source_tag TEXT NOT NULL, imported_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pro_matches_source_date ON pro_matches(source_type,battle_time)")
        conn.execute("""CREATE TABLE IF NOT EXISTS bsc_public_crawls (
            id INTEGER PRIMARY KEY AUTOINCREMENT, source_url TEXT NOT NULL, fetched_at TEXT NOT NULL,
            http_status INTEGER NOT NULL, page_title TEXT NOT NULL DEFAULT '', event_links_json TEXT NOT NULL DEFAULT '[]',
            structured_blocks INTEGER NOT NULL DEFAULT 0, page_hash TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bsc_crawls_date ON bsc_public_crawls(fetched_at)")
        # Keep only verified Mythic+ Ranked evidence. Legacy rows without verified
        # player rank snapshots cannot be safely included in elite-lobby analytics.
        conn.execute("DELETE FROM matches WHERE lower(trim(battle_type)) NOT LIKE '%ranked%'")
        conn.execute("DELETE FROM matches WHERE lower(replace(mode,' ','')) NOT IN ('gemgrab','brawlball','knockout','bounty','hotzone','heist')")


def normalized_tag(value: str) -> str:
    tag = re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()
    if not 3 <= len(tag) <= 16:
        raise ValueError("Enter a valid Brawl Stars player tag, such as #2PP.")
    return tag


def official_get(path: str, api_key: str) -> Any:
    url = API_BASE + path
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "BRAWL-IQ-local-collector/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read()
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ApiError("Supercell returned a response that was not valid JSON.", 502)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = str(body.get("message") or body.get("reason") or body.get("detail") or "")
        except Exception:
            pass
        if exc.code in (401, 403):
            raise ApiError(
                "Supercell rejected this API key. Check that the key is active and that its allowed IP address matches this network.",
                401,
            )
        if exc.code == 404:
            raise ApiError("Player tag not found. Recheck the tag and try again.", 404)
        if exc.code == 429:
            raise ApiError("Supercell rate-limited the request. Wait a little before syncing again.", 429)
        if exc.code >= 500:
            raise ApiError("Supercell's API is temporarily unavailable. Try again later.", 502)
        raise ApiError(f"Supercell API error ({exc.code}). {detail}".strip(), 400)
    except urllib.error.URLError as exc:
        raise ApiError(f"Could not reach Supercell's API: {exc.reason}", 502)
    except TimeoutError:
        raise ApiError("Supercell's API request timed out. Try again.", 504)


def config_key() -> str:
    # On hosted deployments the key is supplied as a server-side environment secret.
    return str(os.environ.get("SUPERCELL_API_KEY") or load_config().get("api_key") or "").strip()


def display_mode(value: Any) -> str:
    text = str(value or "Unknown mode").strip()
    known = {
        "gemgrab": "Gem Grab", "brawlball": "Brawl Ball", "hotzone": "Hot Zone",
        "heist": "Heist", "knockout": "Knockout", "bounty": "Bounty",
        "wipeout": "Wipeout", "duels": "Duels", "basketbrawl": "Basket Brawl",
        "volleybrawl": "Volley Brawl", "payload": "Payload", "siege": "Siege",
        "takedown": "Takedown", "loneStar": "Lone Star", "showdown": "Showdown",
        "soloshowdown": "Solo Showdown", "duoshowdown": "Duo Showdown",
    }
    key = re.sub(r"[^a-z]", "", text.lower())
    if key in known:
        return known[key]
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return " ".join(w.capitalize() for w in spaced.split())


def player_brawler_name(player: dict[str, Any]) -> str | None:
    brawler = player.get("brawler")
    if isinstance(brawler, dict):
        name = brawler.get("name")
        if name:
            return str(name).strip()
    return None


def make_match_id(battle_time: str, mode: str, map_name: str, teams: list[list[dict[str, Any]]]) -> str:
    """Stable match identity, preserving the previous BRAWL IQ ID format for upgrades."""
    signatures: list[str] = []
    for team in teams:
        members = []
        for player in team:
            tag = re.sub(r"[^A-Za-z0-9]", "", str(player.get("tag") or "")).upper()
            brawler_id = str(player.get("brawler_id") or player.get("brawler") or "")
            if not tag:
                raise ValueError("A ranked match is missing one or more player tags.")
            members.append(f"{tag}:{brawler_id}")
        signatures.append(",".join(sorted(members)))
    payload = "|".join([battle_time, mode.lower(), map_name.lower(), *sorted(signatures)])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


RANK_TIER = {"bronze": 1, "silver": 2, "gold": 3, "diamond": 4, "mythic": 5, "legendary": 6, "masters": 7, "master": 7, "pro": 8}
RANK_NAMES = {1: "Bronze", 2: "Silver", 3: "Gold", 4: "Diamond", 5: "Mythic", 6: "Legendary", 7: "Masters", 8: "Pro"}
RANK_CACHE_HOURS = 12
RANKED_MODE_NAMES = {"gem grab", "brawl ball", "knockout", "bounty", "hot zone", "heist"}
# Season 51 (started 2026-11-19). Only these 24 maps are allowed into
# the general Ranked recommendation dataset. Update this list when the official
# Ranked season pool changes; the public Supercell API does not expose a Ranked-pool endpoint.
RANKED_SEASON_LABEL = "Season 51"
RANKED_MAP_POOL = {
    "gem grab": {"double swoosh", "gem fort", "hard rock mine", "undermine"},
    "heist": {"bridge too far", "hot potato", "kaboom canyon", "safe zone"},
    "bounty": {"dry season", "hideout", "layer cake", "shooting star"},
    "brawl ball": {"center stage", "pinball dreams", "sneaky fields", "triple dribble"},
    "hot zone": {"dueling beetles", "open business", "parallel plays", "ring of fire"},
    "knockout": {"belle's rock", "flaring phoenix", "new horizons", "out in the open"},
}
def _map_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())
RANKED_MAP_KEYS = {mode: {_map_key(name) for name in names} for mode, names in RANKED_MAP_POOL.items()}
def is_current_ranked_map(mode: str, map_name: str) -> bool:
    return _map_key(map_name) in RANKED_MAP_KEYS.get(str(mode or "").lower(), set())


def parse_rank_tier(profile: dict[str, Any]) -> tuple[str, int, int | None]:
    """Read the official profile's current Ranked tier/score; never infer from trophies."""
    raw_name = str(profile.get("rankedRankName") or profile.get("rankName") or "").strip()
    raw_elo = profile.get("rankedElo")
    try:
        elo = int(raw_elo) if raw_elo is not None else None
    except (TypeError, ValueError):
        elo = None
    key = re.sub(r"[^a-z]", "", raw_name.lower())
    tier = next((value for name, value in RANK_TIER.items() if key.startswith(name)), 0)
    if not tier and elo is not None:
        # Current season score bands; name takes precedence when supplied.
        if elo >= 11250: tier = 8
        elif elo >= 8500: tier = 7
        elif elo >= 6000: tier = 6
        elif elo >= 4500: tier = 5
        elif elo >= 3000: tier = 4
        elif elo >= 1500: tier = 3
        elif elo >= 750: tier = 2
        elif elo >= 0: tier = 1
    return (RANK_NAMES.get(tier, raw_name or "Unranked/unknown"), tier, elo)


def player_rank_info(tag: str, api_key: str, force: bool = False) -> dict[str, Any]:
    """Cache each player's official Ranked profile so six-player match medians are practical."""
    with DB_LOCK, database() as conn:
        row = conn.execute("SELECT * FROM player_rank_cache WHERE tag=?", (tag,)).fetchone()
    if row and not force:
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(str(row["fetched_at"]).replace("Z", "+00:00"))
            if age < timedelta(hours=RANK_CACHE_HOURS):
                with DB_LOCK, database() as conn:
                    conn.execute("UPDATE tracked_players SET rank_name=?,rank_tier=?,ranked_elo=? WHERE tag=?",
                                 (row["rank_name"], row["rank_tier"], row["ranked_elo"], tag))
                return {"tag": tag, "rankName": row["rank_name"], "rankTier": int(row["rank_tier"]), "rankedElo": row["ranked_elo"]}
        except ValueError:
            pass
    encoded = urllib.parse.quote("#" + tag, safe="")
    profile = official_get(f"/players/{encoded}", api_key)
    rank_name, rank_tier, elo = parse_rank_tier(profile if isinstance(profile, dict) else {})
    with DB_LOCK, database() as conn:
        conn.execute("""INSERT INTO player_rank_cache(tag,rank_name,rank_tier,ranked_elo,fetched_at)
                       VALUES(?,?,?,?,?) ON CONFLICT(tag) DO UPDATE SET rank_name=excluded.rank_name,
                       rank_tier=excluded.rank_tier,ranked_elo=excluded.ranked_elo,fetched_at=excluded.fetched_at""",
                     (tag, rank_name, rank_tier, elo, utc_now()))
        conn.execute("UPDATE tracked_players SET rank_name=?,rank_tier=?,ranked_elo=? WHERE tag=?",
                     (rank_name, rank_tier, elo, tag))
    time.sleep(0.12)
    return {"tag": tag, "rankName": rank_name, "rankTier": rank_tier, "rankedElo": elo}


def median_rank_tier(infos: list[dict[str, Any]]) -> int:
    tiers = sorted(int(x.get("rankTier") or 0) for x in infos)
    if len(tiers) != 6 or tiers[0] < 1:
        return 0
    return int((tiers[2] + tiers[3]) / 2)


def extract_match(item: dict[str, Any], source_tag: str) -> dict[str, Any] | None:
    """Return a completed 3v3 Ranked match, or None for ladder and every other battle type.

    Player ranking endpoints are used only as a source of starting player tags. They are
    not match data. Only entries whose battle.type explicitly contains "ranked" pass
    this gate; non-Ranked entries are discarded before discovery or database writes.
    """
    event = item.get("event") or {}
    battle = item.get("battle") or {}
    raw_type = str(battle.get("type") or battle.get("battleType") or "").strip()
    battle_type_key = re.sub(r"[^a-z]", "", raw_type.lower())
    if "ranked" not in battle_type_key:
        return None
    raw_teams = battle.get("teams")
    if not isinstance(raw_teams, list) or len(raw_teams) != 2:
        return None
    if not all(isinstance(team, list) and len(team) == 3 for team in raw_teams):
        return None

    teams: list[list[dict[str, Any]]] = []
    for raw_team in raw_teams:
        team: list[dict[str, Any]] = []
        for player in raw_team:
            if not isinstance(player, dict) or not player_brawler_name(player):
                return None
            try:
                tag = normalized_tag(str(player.get("tag") or ""))
            except ValueError:
                return None
            raw_brawler = player.get("brawler") or {}
            team.append({
                "tag": tag,
                "name": str(player.get("name") or tag),
                "brawler": player_brawler_name(player),
                "brawler_id": str(raw_brawler.get("id") or raw_brawler.get("name") or player_brawler_name(player) or ""),
            })
        teams.append(team)

    source = normalized_tag(source_tag)
    side = next((i for i, team in enumerate(teams) if any(p["tag"] == source for p in team)), None)
    if side is None:
        return None
    result = str(battle.get("result") or "").strip().lower()
    if result == "victory":
        winner = "A" if side == 0 else "B"
    elif result == "defeat":
        winner = "B" if side == 0 else "A"
    elif result == "draw":
        winner = "D"
    else:
        return None

    battle_time = str(item.get("battleTime") or "").strip()
    map_name = str(event.get("map") or battle.get("map") or "").strip()
    raw_mode = event.get("mode") or battle.get("mode") or ""
    if not battle_time or not map_name or not raw_mode:
        return None
    mode = display_mode(raw_mode)
    if mode.lower() not in RANKED_MODE_NAMES:
        return None
    if not is_current_ranked_map(mode, map_name):
        return None
    match_id = make_match_id(battle_time, mode, map_name, teams)
    return {
        "match_id": match_id,
        "battle_time": battle_time,
        "mode": mode,
        "map": map_name,
        "battle_type": raw_type or "ranked",
        "teams": teams,
        "team_a": [p["brawler"] for p in teams[0]],
        "team_b": [p["brawler"] for p in teams[1]],
        "winner": winner,
    }


def add_discovered_player(conn: sqlite3.Connection, player: dict[str, Any], parent_tag: str, depth: int) -> bool:
    try:
        tag = normalized_tag(str(player.get("tag") or ""))
    except ValueError:
        return False
    name = str(player.get("name") or tag).strip()[:80] or tag
    cur = conn.execute(
        """INSERT OR IGNORE INTO tracked_players
           (tag,name,added_at,discovery_depth,discovered_from,is_seed,rank_name,rank_tier,ranked_elo)
           VALUES(?,?,?,?,?,0,?,?,?)""",
        (tag, name, utc_now(), depth, parent_tag, player.get("rankName"), player.get("rankTier"), player.get("rankedElo")),
    )
    inserted = cur.rowcount > 0
    if not inserted:
        conn.execute(
            """UPDATE tracked_players
               SET name=CASE WHEN name='' OR name=tag THEN ? ELSE name END,
                   discovery_depth=MIN(discovery_depth, ?),
                   rank_name=COALESCE(?,rank_name),rank_tier=COALESCE(?,rank_tier),ranked_elo=COALESCE(?,ranked_elo)
               WHERE tag=?""",
            (name, depth, player.get("rankName"), player.get("rankTier"), player.get("rankedElo"), tag),
        )
    return inserted


def leaderboard_seed(api_key: str, force: bool = False) -> dict[str, Any]:
    config = load_config()
    last_seed = config.get("last_leaderboard_seed_at")
    if not force and last_seed:
        try:
            parsed = datetime.fromisoformat(str(last_seed).replace("Z", "+00:00"))
            if datetime.now(timezone.utc) - parsed < timedelta(hours=LEADERBOARD_REFRESH_HOURS):
                return {"seeded": 0, "skipped": True, "regions": config.get("seed_regions", CRAWL_REGIONS), "errors": []}
        except ValueError:
            pass

    regions = config.get("seed_regions") or CRAWL_REGIONS
    if not isinstance(regions, list) or not regions:
        regions = CRAWL_REGIONS
    regions = [str(region).strip().upper() if str(region).lower() != "global" else "global" for region in regions]
    total = 0
    errors = []
    succeeded = 0
    for region in regions:
        try:
            payload = official_get(f"/rankings/{urllib.parse.quote(region, safe='')}/players?limit=200", api_key)
            items = payload.get("items", []) if isinstance(payload, dict) else []
            if not isinstance(items, list):
                raise ApiError(f"The {region} leaderboard response had an unexpected format.", 502)
            with DB_LOCK, database() as conn:
                for player in items:
                    if not isinstance(player, dict):
                        continue
                    try:
                        tag = normalized_tag(str(player.get("tag") or ""))
                    except ValueError:
                        continue
                    name = str(player.get("name") or tag).strip()[:80] or tag
                    conn.execute(
                        """INSERT INTO tracked_players
                           (tag,name,trophies,added_at,discovery_depth,discovered_from,is_seed)
                           VALUES(?,?,?,?,0,?,1)
                           ON CONFLICT(tag) DO UPDATE SET
                             name=excluded.name,
                             trophies=excluded.trophies,
                             is_seed=1,
                             discovery_depth=0""",
                        (tag, name, player.get("trophies"), utc_now(), f"{region} leaderboard"),
                    )
                    total += 1
            succeeded += 1
            time.sleep(0.25)
        except ApiError as exc:
            errors.append({"region": region, "error": str(exc)})
            if exc.status in (401, 403, 429):
                break
    if succeeded:
        config["last_leaderboard_seed_at"] = utc_now()
        config["seed_regions"] = regions
        save_config(config)
    elif errors:
        raise ApiError("Could not seed leaderboard players: " + "; ".join(f"{e['region']}: {e['error']}" for e in errors), 502)
    with DB_LOCK, database() as conn:
        unique = conn.execute("SELECT COUNT(*) FROM tracked_players").fetchone()[0]
    return {"seeded": total, "uniquePlayers": unique, "regions": regions, "errors": errors, "skipped": False}


def sync_player_data(tag: str, api_key: str) -> dict[str, Any]:
    # Only crawl players whose current official Ranked profile is Mythic or higher.
    source_rank = player_rank_info(tag, api_key)
    if int(source_rank.get("rankTier") or 0) < 5:
        next_sync = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat(timespec="seconds").replace("+00:00", "Z")
        with DB_LOCK, database() as conn:
            conn.execute("UPDATE tracked_players SET rank_name=?,rank_tier=?,ranked_elo=?,last_sync=?,next_sync_at=?,last_error=NULL WHERE tag=?",
                         (source_rank.get("rankName"), source_rank.get("rankTier"), source_rank.get("rankedElo"), utc_now(), next_sync, tag))
        return {"tag": tag, "scanned": 0, "eligible": 0, "newMatches": 0, "discoveredPlayers": 0, "skippedTier": source_rank.get("rankName")}

    encoded_tag = urllib.parse.quote("#" + tag, safe="")
    payload = official_get(f"/players/{encoded_tag}/battlelog", api_key)
    items = payload.get("items", []) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ApiError("The battle-log response had an unexpected format.", 502)

    with DB_LOCK, database() as conn:
        row = conn.execute("SELECT discovery_depth FROM tracked_players WHERE tag=?", (tag,)).fetchone()
    parent_depth = int(row["discovery_depth"]) if row else 0
    new_count = eligible = discovered = scanned = 0
    for item in items:
        scanned += 1
        if not isinstance(item, dict):
            continue
        try:
            match = extract_match(item, tag)
        except ValueError:
            match = None
        if not match:
            continue
        # Get current official Ranked tier for all six participants. The cache avoids
        # repeated profile calls as the same players appear in multiple battle logs.
        rank_infos = []
        rank_by_tag = {}
        try:
            for team in match["teams"]:
                for player in team:
                    info = player_rank_info(player["tag"], api_key)
                    rank_infos.append(info)
                    rank_by_tag[player["tag"]] = info
        except ApiError as exc:
            # Missing rank metadata is not treated as elite evidence. Authentication
            # and rate-limit errors must escape so the crawler can pause/retry cleanly.
            if exc.status in (401, 403, 429):
                raise
            continue
        median_tier = median_rank_tier(rank_infos)
        if median_tier < 5:
            continue
        match["rank_tier"] = median_tier
        match["rank_bracket"] = RANK_NAMES.get(median_tier, "Mythic")
        eligible += 1
        with DB_LOCK, database() as conn:
            for team in match["teams"]:
                for player in team:
                    info = rank_by_tag[player["tag"]]
                    if int(info.get("rankTier") or 0) >= 5 and player["tag"] != tag:
                        player["rankName"] = info["rankName"]
                        player["rankTier"] = info["rankTier"]
                        player["rankedElo"] = info.get("rankedElo")
                        if add_discovered_player(conn, player, tag, parent_depth + 1):
                            discovered += 1
            cur = conn.execute(
                """INSERT OR IGNORE INTO matches
                   (match_id,battle_time,mode,map,battle_type,team_a_json,team_b_json,winner,source_tag,imported_at,rank_tier,rank_bracket)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (match["match_id"], match["battle_time"], match["mode"], match["map"], match["battle_type"],
                 json.dumps(match["team_a"]), json.dumps(match["team_b"]), match["winner"], tag, utc_now(),
                 median_tier, match["rank_bracket"]),
            )
            new_count += max(cur.rowcount, 0)

    now = datetime.now(timezone.utc)
    next_sync = (now + timedelta(hours=PLAYER_REFRESH_HOURS)).isoformat(timespec="seconds").replace("+00:00", "Z")
    with DB_LOCK, database() as conn:
        conn.execute("UPDATE tracked_players SET last_sync=?,next_sync_at=?,last_error=NULL,matches_added=matches_added+? WHERE tag=?",
                     (utc_now(), next_sync, new_count, tag))
    return {"tag": tag, "scanned": scanned, "eligible": eligible, "newMatches": new_count, "discoveredPlayers": discovered,
            "sourceRank": source_rank.get("rankName")}



def extract_pro_battle(item: dict[str, Any], source_tag: str, roster_tags: set[str]) -> dict[str, Any] | None:
    """Extract roster-member Ranked matches or 3v3 practice-room scrims from battle logs.

    Friendly and in-game tournament-room battles are included as scrim evidence only
    when at least one tracked roster player appears on each side. This does NOT label
    a battle as an official BSC match; BSC requires independent event verification.
    """
    event = item.get("event") or {}
    battle = item.get("battle") or {}
    raw_type = str(battle.get("type") or battle.get("battleType") or "").strip()
    type_key = re.sub(r"[^a-z]", "", raw_type.lower())
    is_ranked = "ranked" in type_key
    is_friendly = type_key in {"friendly", "friendlybattle", "friendlyroom", "tournament", "tournamentroom", "ingametournament"}
    if not (is_ranked or is_friendly):
        return None
    raw_teams = battle.get("teams")
    if not isinstance(raw_teams, list) or len(raw_teams) != 2 or not all(isinstance(t, list) and len(t) == 3 for t in raw_teams):
        return None
    teams = []
    for raw_team in raw_teams:
        team = []
        for player in raw_team:
            if not isinstance(player, dict) or not player_brawler_name(player):
                return None
            try: tag = normalized_tag(str(player.get("tag") or ""))
            except ValueError: return None
            rb = player.get("brawler") or {}
            team.append({"tag":tag,"name":str(player.get("name") or tag),"brawler":player_brawler_name(player),
                         "brawler_id":str(rb.get("id") or rb.get("name") or player_brawler_name(player))})
        teams.append(team)
    source = normalized_tag(source_tag)
    if not any(p["tag"] == source for t in teams for p in t):
        return None
    roster_a = sum(p["tag"] in roster_tags for p in teams[0])
    roster_b = sum(p["tag"] in roster_tags for p in teams[1])
    if is_friendly and (roster_a < 1 or roster_b < 1):
        return None
    result = str(battle.get("result") or "").lower()
    side = next((i for i,t in enumerate(teams) if any(p["tag"] == source for p in t)), None)
    if side is None: return None
    winner = ("A" if side == 0 else "B") if result == "victory" else ("B" if side == 0 else "A") if result == "defeat" else "D" if result == "draw" else None
    if not winner: return None
    battle_time = str(item.get("battleTime") or "").strip()
    map_name = str(event.get("map") or battle.get("map") or "").strip()
    raw_mode = event.get("mode") or battle.get("mode") or ""
    if not battle_time or not map_name or not raw_mode: return None
    mode = display_mode(raw_mode)
    if mode.lower() not in RANKED_MODE_NAMES: return None
    if is_ranked and not is_current_ranked_map(mode, map_name): return None
    match_id = make_match_id(battle_time, mode, map_name, teams)
    return {"match_id":match_id,"source_type":"ranked" if is_ranked else "scrim","battle_time":battle_time,
            "mode":mode,"map":map_name,"battle_type":raw_type or ("ranked" if is_ranked else "friendly"),
            "teams":teams,"winner":winner}


def run_pro_collection_cycle() -> dict[str, Any]:
    """Poll only the curated Pro roster; store scrims and Pro Ranked separately."""
    api_key = config_key()
    if not api_key:
        return {"ok":False,"message":"Connect the Supercell API key to collect Pro matches."}
    with DB_LOCK, database() as conn:
        roster = conn.execute("SELECT tag,name FROM pro_roster ORDER BY added_at").fetchall()
    tags = [str(r["tag"]) for r in roster]
    roster_tags = set(tags)
    if not tags:
        return {"ok":True,"players":0,"newScrims":0,"newRanked":0,"message":"Add players to the Pro roster to start automatic collection."}
    new_scrims = new_ranked = scanned = errors = 0
    for tag in tags:
        encoded = urllib.parse.quote("#" + tag, safe="")
        try:
            payload = official_get(f"/players/{encoded}/battlelog", api_key)
            items = payload.get("items", []) if isinstance(payload, dict) else payload
            if not isinstance(items, list): raise ApiError("Unexpected Pro battle-log response format.",502)
            for item in items:
                scanned += 1
                if not isinstance(item,dict): continue
                try: match = extract_pro_battle(item,tag,roster_tags)
                except ValueError: match = None
                if not match: continue
                a = [{"tag":p["tag"],"name":p["name"],"brawler":p["brawler"]} for p in match["teams"][0]]
                b = [{"tag":p["tag"],"name":p["name"],"brawler":p["brawler"]} for p in match["teams"][1]]
                with DB_LOCK, database() as conn:
                    cur = conn.execute("""INSERT OR IGNORE INTO pro_matches
                        (match_id,source_type,battle_time,mode,map,battle_type,team_a_json,team_b_json,winner,source_tag,imported_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (match["match_id"],match["source_type"],match["battle_time"],match["mode"],match["map"],match["battle_type"],
                         json.dumps(a),json.dumps(b),match["winner"],tag,utc_now()))
                if cur.rowcount > 0:
                    if match["source_type"] == "scrim": new_scrims += 1
                    else: new_ranked += 1
            with DB_LOCK, database() as conn:
                conn.execute("UPDATE pro_roster SET last_pro_sync=? WHERE tag=?",(utc_now(),tag))
        except ApiError as exc:
            errors += 1
            with DB_LOCK, database() as conn:
                conn.execute("UPDATE pro_roster SET last_pro_sync=? WHERE tag=?",(utc_now(),tag))
            if exc.status in (401,403,429): break
        time.sleep(0.25)
    with DB_LOCK, database() as conn:
        counts = {r["source_type"]:r["n"] for r in conn.execute("SELECT source_type,COUNT(*) n FROM pro_matches GROUP BY source_type").fetchall()}
    return {"ok":True,"players":len(tags),"scanned":scanned,"newScrims":new_scrims,"newRanked":new_ranked,
            "totalScrims":int(counts.get("scrim",0)),"totalRanked":int(counts.get("ranked",0)),"errors":errors,
            "message":f"Pro collection checked {len(tags)} roster players; added {new_scrims} scrims and {new_ranked} Pro Ranked matches."}



BSC_PUBLIC_URL = "https://event.supercell.com/brawlstars/en/live"

class _BscPageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.in_title = False
        self.links = set()
        self.json_blocks = []
        self.script_type = ""
        self.in_script = False
        self.script_data = []
    def handle_starttag(self, tag, attrs):
        attrs_d = dict(attrs)
        if tag.lower() == "title": self.in_title = True
        if tag.lower() == "a":
            href = attrs_d.get("href") or ""
            if href.startswith("/") or href.startswith(BSC_PUBLIC_URL):
                self.links.add(urllib.parse.urljoin(BSC_PUBLIC_URL, href))
        if tag.lower() == "script":
            self.in_script = True
            self.script_type = (attrs_d.get("type") or "").lower()
            self.script_data = []
    def handle_endtag(self, tag):
        if tag.lower() == "title": self.in_title = False
        if tag.lower() == "script":
            data = "".join(self.script_data).strip()
            if data and ("json" in self.script_type or data.startswith("{") or data.startswith("[")):
                self.json_blocks.append(data[:2_000_000])
            self.script_type = ""
            self.in_script = False
            self.script_data = []
    def handle_data(self, data):
        if self.in_title: self.title_parts.append(data)
        if self.in_script: self.script_data.append(data)

def run_bsc_public_collection():
    """Poll the official public BSC page and record only exposed public metadata."""
    req = urllib.request.Request(BSC_PUBLIC_URL, headers={
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "User-Agent": "BRAWL-IQ-public-event-index/1.0"
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            status = int(response.status)
            raw = response.read(4_000_000)
    except Exception as exc:
        with DB_LOCK, database() as conn:
            conn.execute("INSERT INTO bsc_public_crawls(source_url,fetched_at,http_status,note,page_hash) VALUES(?,?,?,?,?)",
                         (BSC_PUBLIC_URL,utc_now(),0,str(exc)[:500],""))
        return {"ok":False,"status":"unreachable","url":BSC_PUBLIC_URL,"message":f"Official BSC page could not be reached: {exc}"}
    html = raw.decode("utf-8", "replace")
    parser = _BscPageParser()
    try: parser.feed(html)
    except Exception: pass
    valid_blocks = 0
    for block in parser.json_blocks:
        try:
            obj = json.loads(block)
            if isinstance(obj, (dict, list)): valid_blocks += 1
        except (ValueError, TypeError):
            continue
    title = " ".join(" ".join(parser.title_parts).split())[:240]
    event_links = sorted(u for u in parser.links if u.startswith("https://event.supercell.com/brawlstars/"))[:500]
    digest = hashlib.sha256(raw).hexdigest()
    note = (f"Fetched public page; {len(event_links)} official event links and {valid_blocks} structured JSON blocks exposed. "
            "This page index does not claim game-level results unless those are independently parsed and verified.")
    with DB_LOCK, database() as conn:
        conn.execute("INSERT INTO bsc_public_crawls(source_url,fetched_at,http_status,page_title,event_links_json,structured_blocks,page_hash,note) VALUES(?,?,?,?,?,?,?,?)",
                     (BSC_PUBLIC_URL,utc_now(),status,title,json.dumps(event_links),valid_blocks,digest,note))
        conn.execute("DELETE FROM bsc_public_crawls WHERE id NOT IN (SELECT id FROM bsc_public_crawls ORDER BY id DESC LIMIT 120)")
    return {"ok":True,"status":"page-fetched","url":BSC_PUBLIC_URL,"title":title,"eventLinks":len(event_links),
            "structuredBlocks":valid_blocks,"gameRecords":0,"message":note}


def run_crawl_cycle() -> dict[str, Any]:
    if not SYNC_LOCK.acquire(blocking=False):
        return {"busy": True, "message": "A crawl is already running."}
    try:
        api_key = config_key()
        if not api_key:
            raise ApiError("Add your Supercell API key first.", 400)
        with SYNC_STATE_LOCK:
            SYNC_STATE.update({
                "running": True, "startedAt": utc_now(), "finishedAt": None,
                "currentPlayer": None, "playersDone": 0, "playersTotal": 0,
                "newMatches": 0, "scanned": 0, "discoveredPlayers": 0,
                "seededPlayers": 0, "phase": "leaderboard",
                "lastMessage": "Seeding from top global/US player leaderboards, then expanding through Ranked matches only…",
            })
        seed = leaderboard_seed(api_key)
        with SYNC_STATE_LOCK:
            SYNC_STATE["seededPlayers"] = seed.get("seeded", 0)
            SYNC_STATE["phase"] = "battlelogs"

        with DB_LOCK, database() as conn:
            total_players = conn.execute("SELECT COUNT(*) FROM tracked_players").fetchone()[0]
            queue_rows = conn.execute(
                """SELECT tag,discovery_depth FROM tracked_players
                   WHERE next_sync_at IS NULL OR next_sync_at <= ?
                   ORDER BY discovery_depth ASC, is_seed DESC,
                            CASE WHEN last_sync IS NULL THEN 0 ELSE 1 END ASC,
                            COALESCE(last_sync,'') ASC, added_at ASC
                   LIMIT ?""",
                (utc_now(), DEFAULT_PLAYERS_PER_CYCLE),
            ).fetchall()
            queue_total = conn.execute(
                "SELECT COUNT(*) FROM tracked_players WHERE next_sync_at IS NULL OR next_sync_at <= ?",
                (utc_now(),),
            ).fetchone()[0]
        tags = [(str(row["tag"]), int(row["discovery_depth"] or 0)) for row in queue_rows]
        with SYNC_STATE_LOCK:
            SYNC_STATE["playersTotal"] = len(tags)
            SYNC_STATE["queueSize"] = queue_total
            SYNC_STATE["lastMessage"] = f"Crawler found {total_players:,} starter/discovered tags; current Ranked profile tier is checked before battle logs. Processing up to {len(tags)} this cycle."

        total_new = total_scanned = total_discovered = 0
        errors = []
        for index, (tag, depth) in enumerate(tags):
            with SYNC_STATE_LOCK:
                SYNC_STATE["currentPlayer"] = tag
                SYNC_STATE["playersDone"] = index
                SYNC_STATE["lastMessage"] = f"Reading ranked battle log for #{tag} — {index + 1}/{len(tags)}"
            try:
                result = sync_player_data(tag, api_key)
                total_new += result["newMatches"]
                total_scanned += result["scanned"]
                total_discovered += result["discoveredPlayers"]
            except ApiError as exc:
                errors.append({"tag": tag, "error": str(exc)})
                retry_hours = 6 if exc.status in (401, 403, 429) else 24
                retry_at = (datetime.now(timezone.utc) + timedelta(hours=retry_hours)).isoformat(timespec="seconds").replace("+00:00", "Z")
                with DB_LOCK, database() as conn:
                    conn.execute("UPDATE tracked_players SET last_sync=?, next_sync_at=?, last_error=? WHERE tag=?", (utc_now(), retry_at, str(exc), tag))
                if exc.status in (401, 403, 429):
                    break
            with SYNC_STATE_LOCK:
                SYNC_STATE["playersDone"] = index + 1
                SYNC_STATE["newMatches"] = total_new
                SYNC_STATE["scanned"] = total_scanned
                SYNC_STATE["discoveredPlayers"] = total_discovered
            # Conservative pacing, below the API's published request-rate ceiling.
            if index < len(tags) - 1:
                time.sleep(0.28)

        with DB_LOCK, database() as conn:
            player_count = conn.execute("SELECT COUNT(*) FROM tracked_players").fetchone()[0]
            match_count = conn.execute("SELECT COUNT(*) FROM matches WHERE lower(battle_type) LIKE '%ranked%' AND rank_tier >= 5").fetchone()[0]
            due_count = conn.execute("SELECT COUNT(*) FROM tracked_players WHERE next_sync_at IS NULL OR next_sync_at <= ?", (utc_now(),)).fetchone()[0]
        summary = f"Elite Ranked crawl complete: {total_new:,} Mythic+ Ranked matches; discovered {total_discovered:,} Mythic+ players; {due_count:,} players remain due."
        if errors:
            summary += f" {len(errors)} player request(s) failed."
        with SYNC_STATE_LOCK:
            SYNC_STATE.update({
                "running": False, "finishedAt": utc_now(), "currentPlayer": None,
                "playersDone": len(tags), "newMatches": total_new, "scanned": total_scanned,
                "discoveredPlayers": total_discovered, "queueSize": due_count,
                "phase": "idle", "lastMessage": summary,
            })
        return {
            "seed": seed, "playersProcessed": len(tags), "players": player_count,
            "matches": match_count, "queueSize": due_count, "newMatches": total_new,
            "scanned": total_scanned, "discoveredPlayers": total_discovered, "errors": errors,
        }
    finally:
        with SYNC_STATE_LOCK:
            SYNC_STATE["running"] = False
            SYNC_STATE["phase"] = "idle"
            if not SYNC_STATE.get("finishedAt"):
                SYNC_STATE["finishedAt"] = utc_now()
        SYNC_LOCK.release()


def launch_crawl() -> bool:
    with SYNC_STATE_LOCK:
        if SYNC_STATE.get("running"):
            return False
    def worker() -> None:
        try:
            run_crawl_cycle()
        except Exception as exc:
            with SYNC_STATE_LOCK:
                SYNC_STATE.update({"running": False, "phase": "idle", "finishedAt": utc_now(), "lastMessage": f"Crawler failed: {exc}"})
    threading.Thread(target=worker, name="BRAWL-IQ-Crawler", daemon=True).start()
    return True


def auto_sync_worker() -> None:
    last_run = 0.0
    last_pro_run = 0.0
    last_bsc_run = 0.0
    while True:
        time.sleep(10)
        config = load_config()
        if config.get("api_key") and time.time() - last_pro_run >= 15 * 60:
            last_pro_run = time.time()
            try:
                run_pro_collection_cycle()
            except Exception as exc:
                print(f"Pro collection cycle failed: {exc}")
        if time.time() - last_bsc_run >= 30 * 60:
            last_bsc_run = time.time()
            try:
                run_bsc_public_collection()
            except Exception as exc:
                print(f"Public BSC page collection failed: {exc}")
        if not config.get("auto_sync", True) or not config.get("api_key"):
            continue
        try:
            interval = int(config.get("sync_interval_minutes", DEFAULT_INTERVAL_MINUTES))
        except (ValueError, TypeError):
            interval = DEFAULT_INTERVAL_MINUTES
        interval = max(15, min(interval, 240))
        if time.time() - last_run >= interval * 60:
            last_run = time.time()
            launch_crawl()


def json_safe_player(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "tag": row["tag"], "name": row["name"], "trophies": row["trophies"],
        "highestTrophies": row["highest_trophies"], "addedAt": row["added_at"],
        "lastSync": row["last_sync"], "lastError": row["last_error"],
        "matchesAdded": row["matches_added"], "discoveryDepth": row["discovery_depth"],
        "discoveredFrom": row["discovered_from"], "isSeed": bool(row["is_seed"]),
        "nextSyncAt": row["next_sync_at"],
        "rankName": row["rank_name"], "rankTier": row["rank_tier"], "rankedElo": row["ranked_elo"],
    }



class Handler(BaseHTTPRequestHandler):
    server_version = "BRAWLIQLocal/2.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print("[BRAWL IQ] " + (fmt % args))

    def _safe_host(self) -> bool:
        if PUBLIC_MODE:
            # The hosting provider terminates HTTPS and forwards requests to this process.
            return True
        host = (self.headers.get("Host") or "").split(":", 1)[0].lower()
        return host in {"127.0.0.1", "localhost"}

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, data: Any, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        data = path.read_text("utf-8")
        if path.suffix == ".html":
            base = json.dumps(BASE_PATH)
            try:
                app_version = (ROOT / "VERSION").read_text("utf-8").strip()
            except OSError:
                app_version = "dev"
            version = json.dumps(app_version)
            injected = f"<script>window.BRAWL_IQ_BASE_PATH={base};window.BRAWL_IQ_VERSION={version};</script>"
            data = data.replace("</head>", injected + "\n</head>", 1)
        encoded = data.encode("utf-8")
        content_type = "text/html; charset=utf-8" if path.suffix == ".html" else "text/plain; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(encoded)

    def _login_page(self, error: str = "") -> None:
        base = json.dumps(BASE_PATH)
        safe_error = json.dumps(error)
        html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow,noarchive"><meta name="referrer" content="no-referrer"><meta name="theme-color" content="#07111f"><title>BRAWL IQ — Private Access</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background:radial-gradient(800px 500px at 50% -10%,rgba(62,146,255,.19),transparent 65%),#070d18;color:#edf4ff;font:15px/1.45 Inter,system-ui,-apple-system,Segoe UI,sans-serif}}.card{{width:min(100%,420px);padding:32px;border:1px solid #263a56;border-radius:20px;background:linear-gradient(160deg,#121e31,#0c1524);box-shadow:0 24px 80px #0008}}.mark{{width:48px;height:48px;border-radius:14px;display:grid;place-items:center;background:linear-gradient(135deg,#56dff3,#668cff);color:#061221;font-size:22px;font-weight:1000}}h1{{margin:20px 0 4px;font-size:26px;letter-spacing:-.04em}}.sub{{margin:0 0 24px;color:#96a9c3;font-size:13px}}label{{display:block;margin:0 0 8px;color:#b6c7dc;font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase}}input{{width:100%;padding:13px 14px;border:1px solid #304761;border-radius:10px;background:#091321;color:#fff;font:inherit;outline:none}}input:focus{{border-color:#56dff3;box-shadow:0 0 0 3px #56dff322}}button{{width:100%;margin-top:14px;padding:13px;border:0;border-radius:10px;background:linear-gradient(120deg,#56dff3,#668cff);color:#061221;font-weight:900;cursor:pointer}}#message{{min-height:20px;margin-top:13px;color:#ff9aa9;font-size:12px}}.by{{margin-top:23px;text-align:center;color:#657b98;font-size:10px;letter-spacing:.13em;text-transform:uppercase}}
</style></head><body><main class="card"><div class="mark">B</div><h1>BRAWL IQ</h1><p class="sub">Private competitive draft intelligence. Enter the access password to continue.</p><form id="login"><label for="password">Access password</label><input id="password" name="password" type="password" autocomplete="current-password" required minlength="12" autofocus><button type="submit">UNLOCK BRAWL IQ</button><div id="message" role="status" aria-live="polite"></div></form><div class="by">Created by Greenminion</div></main>
<script>
const base={base};const form=document.getElementById('login');const message=document.getElementById('message');form.addEventListener('submit',async e=>{{e.preventDefault();message.textContent='Checking password…';const password=document.getElementById('password').value;try{{const r=await fetch(base+'/auth/login',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{password}}),credentials:'same-origin'}});const data=await r.json();if(!r.ok)throw new Error(data.error||'Access denied.');window.location.replace(base+'/app');}}catch(err){{message.textContent=err.message;document.getElementById('password').select();}}}});
</script></body></html>"""
        self._send_html(html)

    def _is_logged_in(self) -> bool:
        return _valid_session(self.headers.get("Cookie"))

    def _rewrite_public_path(self) -> str | None:
        """Validate the hidden invite path and rewrite /<invite>/api/... to /api/... ."""
        original = urllib.parse.urlparse(self.path)
        path = original.path
        if not PUBLIC_MODE:
            return path
        if path == "/robots.txt":
            self._send_html("User-agent: *\nDisallow: /\n", 200)
            return None
        if path in {BASE_PATH, BASE_PATH + "/"}:
            if self._is_logged_in():
                self.send_response(302)
                self.send_header("Location", BASE_PATH + "/app")
                self._security_headers()
                self.end_headers()
            else:
                self._login_page()
            return None
        if path == BASE_PATH + "/app":
            if not self._is_logged_in():
                self.send_response(302)
                self.send_header("Location", BASE_PATH + "/")
                self._security_headers()
                self.end_headers()
                return None
            self.path = "/" + (original.query and "?" + original.query or "")
            return "/"
        api_prefix = BASE_PATH + "/api/"
        if path.startswith(api_prefix):
            if not self._is_logged_in():
                self._send_json({"error": "Enter the BRAWL IQ access password first."}, 401)
                return None
            self.path = path[len(BASE_PATH):] + ("?" + original.query if original.query else "")
            return urllib.parse.urlparse(self.path).path
        return "__NOT_FOUND__"

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            raise ValueError("Invalid content length.")
        if length > 1_000_000:
            raise ValueError("Request is too large.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("Request body must be valid JSON.")
        if not isinstance(obj, dict):
            raise ValueError("Request body must be a JSON object.")
        return obj

    def _require_key(self) -> str:
        key = config_key()
        if not key:
            raise ApiError("Add your Supercell API key first.", 400)
        return key

    def do_GET(self) -> None:
        if not self._safe_host():
            self._send_json({"error": "Host not allowed."}, 403)
            return
        public_path = self._rewrite_public_path()
        if public_path is None:
            return
        if public_path == "__NOT_FOUND__":
            self._send_json({"error": "Not found."}, 404)
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/" or path == "/index.html":
            self._send_file(ROOT / "index.html")
            return
        if path == "/api/corestats/snapshots":
            self._send_json({"snapshots": load_corestats_snapshots(), "storage": "local-data-dir"})
            return
        if path == "/api/update/config":
            try:
                cfg = json.loads(UPDATE_CONFIG_PATH.read_text("utf-8"))
            except (OSError, json.JSONDecodeError):
                cfg = {"repository": "", "branch": "main"}
            self._send_json({"repository": str(cfg.get("repository", "")), "branch": str(cfg.get("branch", "main"))})
            return
        if path == "/api/update/check":
            try:
                from updater import check_for_updates
                self._send_json(check_for_updates())
            except Exception as exc:
                self._send_json({"configured": False, "available": False, "error": str(exc)}, 200)
            return
        if path == "/api/status":
            config = load_config()
            with DB_LOCK, database() as conn:
                player_count = conn.execute("SELECT COUNT(*) FROM tracked_players").fetchone()[0]
                seed_count = conn.execute("SELECT COUNT(*) FROM tracked_players WHERE is_seed=1").fetchone()[0]
                match_count = conn.execute("SELECT COUNT(*) FROM matches WHERE lower(battle_type) LIKE '%ranked%' AND rank_tier >= 5").fetchone()[0]
                latest = conn.execute("SELECT MAX(last_sync) FROM tracked_players").fetchone()[0]
                queue_count = conn.execute("SELECT COUNT(*) FROM tracked_players WHERE next_sync_at IS NULL OR next_sync_at <= ?", (utc_now(),)).fetchone()[0]
            with SYNC_STATE_LOCK:
                sync = dict(SYNC_STATE)
            self._send_json({
                "apiKeyConfigured": bool(config_key()),
                "apiKeyManaged": bool(os.environ.get("SUPERCELL_API_KEY")) or PUBLIC_MODE,
                "publicMode": PUBLIC_MODE,
                "players": player_count,
                "seedPlayers": seed_count,
                "queueSize": queue_count,
                "matches": match_count,
                "lastSync": latest,
                "autoSync": bool(config.get("auto_sync", True)),
                "syncIntervalMinutes": int(config.get("sync_interval_minutes", DEFAULT_INTERVAL_MINUTES)),
                "playersPerCycle": DEFAULT_PLAYERS_PER_CYCLE,
                "seedRegions": config.get("seed_regions", CRAWL_REGIONS),
                "sync": sync,
                "host": "hosted" if PUBLIC_MODE else "local",
            })
            return
        if path == "/api/player-brawlers":
            try:
                params = urllib.parse.parse_qs(parsed.query)
                tag = normalized_tag((params.get("tag") or [""])[0])
                key = self._require_key()
                encoded = urllib.parse.quote("#" + tag, safe="")
                profile = official_get(f"/players/{encoded}", key)
                if not isinstance(profile, dict):
                    raise ApiError("Supercell returned an invalid player profile.", 502)
                raw_brawlers = profile.get("brawlers", [])
                brawlers = []
                for item in raw_brawlers if isinstance(raw_brawlers, list) else []:
                    if not isinstance(item, dict) or not item.get("name"):
                        continue
                    try:
                        power = int(item.get("power") or 0)
                    except (TypeError, ValueError):
                        power = 0
                    brawlers.append({"name": str(item["name"]), "power": power})
                self._send_json({"player": {"name": str(profile.get("name") or "Player"), "tag": tag}, "brawlers": brawlers, "stored": False})
            except (ApiError, ValueError) as exc:
                self._send_json({"error": str(exc)}, getattr(exc, "status", 400))
            return
        if path == "/api/pro-roster":
            with DB_LOCK, database() as conn:
                rows = conn.execute("SELECT * FROM pro_roster ORDER BY team COLLATE NOCASE, name COLLATE NOCASE").fetchall()
            self._send_json({"players": [{"tag": r["tag"], "name": r["name"], "team": r["team"], "addedAt": r["added_at"], "lastProfileCheck": r["last_profile_check"], "lastProSync":r["last_pro_sync"]} for r in rows]})
            return
        if path == "/api/pro/status":
            with DB_LOCK, database() as conn:
                counts={r["source_type"]:r["n"] for r in conn.execute("SELECT source_type,COUNT(*) n FROM pro_matches GROUP BY source_type").fetchall()}
                players=conn.execute("SELECT COUNT(*) FROM pro_roster").fetchone()[0]
                latest=conn.execute("SELECT MAX(imported_at) FROM pro_matches").fetchone()[0]
                crawl=conn.execute("SELECT * FROM bsc_public_crawls ORDER BY id DESC LIMIT 1").fetchone()
            bsc_status=(f"Official public page checked {crawl['fetched_at']}: {len(json.loads(crawl['event_links_json']))} event links, {crawl['structured_blocks']} structured blocks. No game-level BSC records verified yet." if crawl and crawl['http_status']==200 else (crawl['note'] if crawl else "Not checked yet."))
            self._send_json({"players":players,"scrims":int(counts.get("scrim",0)),"ranked":int(counts.get("ranked",0)),"bsc":int(counts.get("bsc",0)),"lastImport":latest,"rankedSeason":RANKED_SEASON_LABEL,"bscStatus":bsc_status,"bscLastCrawl":crawl['fetched_at'] if crawl else None})
            return
        if path == "/api/pro/matches":
            params=urllib.parse.parse_qs(parsed.query); source=(params.get("source") or ["all"])[0]
            limit=max(1,min(2000,int((params.get("limit") or ["500"])[0])))
            with DB_LOCK, database() as conn:
                if source in ("scrim","ranked","bsc"):
                    rows=conn.execute("SELECT * FROM pro_matches WHERE source_type=? ORDER BY battle_time DESC LIMIT ?",(source,limit)).fetchall()
                else: rows=conn.execute("SELECT * FROM pro_matches ORDER BY battle_time DESC LIMIT ?",(limit,)).fetchall()
            self._send_json({"matches":[{"id":r["match_id"],"source":r["source_type"],"date":r["battle_time"],"mode":r["mode"],"map":r["map"],"battleType":r["battle_type"],"teamA":json.loads(r["team_a_json"]),"teamB":json.loads(r["team_b_json"]),"winner":r["winner"]} for r in rows]})
            return
        if path == "/api/players":
            with DB_LOCK, database() as conn:
                rows = conn.execute("SELECT * FROM tracked_players ORDER BY discovery_depth ASC, added_at DESC LIMIT 30").fetchall()
            self._send_json({"players": [json_safe_player(row) for row in rows]})
            return
        if path == "/api/matches":
            params = urllib.parse.parse_qs(parsed.query)
            try:
                limit = max(1, min(50000, int((params.get("limit") or ["5000"])[0])))
            except ValueError:
                limit = 5000
            with DB_LOCK, database() as conn:
                rows = conn.execute("SELECT * FROM matches WHERE lower(battle_type) LIKE '%ranked%' AND rank_tier >= 5 ORDER BY battle_time DESC LIMIT ?", (min(limit*3,50000),)).fetchall()
            rows = [r for r in rows if is_current_ranked_map(r["mode"],r["map"])][:limit]
            total = len(rows)
            matches = []
            for row in rows:
                matches.append({
                    "id": row["match_id"], "date": row["battle_time"], "battleTime": row["battle_time"],
                    "mode": row["mode"], "map": row["map"], "battleType": row["battle_type"],
                    "teamA": json.loads(row["team_a_json"]), "teamB": json.loads(row["team_b_json"]),
                    "winner": row["winner"], "source": "Supercell API", "sourceTag": row["source_tag"],
                    "rankTier": row["rank_tier"], "rankBracket": row["rank_bracket"],
                })
            self._send_json({"matches": matches, "total": total, "returned": len(matches)})
            return
        if path == "/api/export.csv":
            with DB_LOCK, database() as conn:
                rows = conn.execute("SELECT * FROM matches WHERE lower(battle_type) LIKE '%ranked%' AND rank_tier >= 5 ORDER BY battle_time DESC").fetchall()
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["mode", "map", "teamA", "teamB", "winner", "date", "battleType", "rankBracket", "rankTier", "sourceTag", "matchId"])
            for row in rows:
                writer.writerow([
                    row["mode"], row["map"], "|".join(json.loads(row["team_a_json"])),
                    "|".join(json.loads(row["team_b_json"])), row["winner"], row["battle_time"],
                    row["battle_type"], row["rank_bracket"], row["rank_tier"], row["source_tag"], row["match_id"],
                ])
            data = output.getvalue().encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=brawl-iq-api-matches.csv")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self._send_json({"error": "Not found."}, 404)

    def do_POST(self) -> None:
        if not self._safe_host():
            self._send_json({"error": "Host not allowed."}, 403)
            return
        original = urllib.parse.urlparse(self.path)
        path = original.path
        if PUBLIC_MODE:
            if path == BASE_PATH + "/auth/login":
                ip = self.client_address[0] if self.client_address else "unknown"
                if _login_limited(ip):
                    self._send_json({"error": "Too many attempts. Wait 15 minutes and try again."}, 429)
                    return
                try:
                    login_body = self._body()
                    supplied = str(login_body.get("password") or "")
                    if not hmac.compare_digest(supplied.encode("utf-8"), ACCESS_PASSWORD.encode("utf-8")):
                        _record_login_failure(ip)
                        self._send_json({"error": "Incorrect password. Try again."}, 401)
                        return
                    _clear_login_failures(ip)
                    token = _make_session()
                    secure = "; Secure" if (self.headers.get("X-Forwarded-Proto", "https").lower() == "https") else ""
                    cookie = f"{SESSION_COOKIE}={token}; Path={BASE_PATH}/; Max-Age={SESSION_SECONDS}; HttpOnly; SameSite=Strict{secure}"
                    self._send_json({"ok": True}, 200, {"Set-Cookie": cookie})
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return
            if path == BASE_PATH + "/auth/logout":
                if not self._is_logged_in():
                    self._send_json({"error": "Not authenticated."}, 401)
                    return
                cookie = f"{SESSION_COOKIE}=; Path={BASE_PATH}/; Max-Age=0; HttpOnly; SameSite=Strict; Secure"
                self._send_json({"ok": True}, 200, {"Set-Cookie": cookie})
                return
            api_prefix = BASE_PATH + "/api/"
            if not path.startswith(api_prefix):
                self._send_json({"error": "Not found."}, 404)
                return
            if not self._is_logged_in():
                self._send_json({"error": "Enter the BRAWL IQ access password first."}, 401)
                return
            self.path = path[len(BASE_PATH):] + ("?" + original.query if original.query else "")
            path = urllib.parse.urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/corestats/snapshots":
                cleaned = save_corestats_snapshots(body.get("snapshots", []))
                self._send_json({"ok": True, "snapshots": cleaned, "message": f"Saved {len(cleaned)} Corestats Pro map snapshots on this computer."})
                return
            if path == "/api/update/config":
                repository = str(body.get("repository") or "").strip()
                branch = str(body.get("branch") or "main").strip() or "main"
                if repository and not re.fullmatch(r"[A-Za-z0-9_.-]{1,39}/[A-Za-z0-9_.-]{1,100}", repository):
                    raise ValueError("Enter the repository as owner/repository, for example greenminion/brawl-iq.")
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", branch):
                    raise ValueError("Branch name contains unsupported characters.")
                cfg = {"repository": repository, "branch": branch, "manifest_path": "updates/manifest.json"}
                UPDATE_CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
                self._send_json({"ok": True, "configured": bool(repository), "message": "Update source saved." if repository else "Update source cleared."})
                return
            if path == "/api/update/apply":
                from updater import check_for_updates
                status = check_for_updates()
                if not status.get("available"):
                    self._send_json({"error": "BRAWL IQ is already up to date."}, 409)
                    return
                log_path = DATA_DIR / "brawl_iq_updater.log"
                log_handle = log_path.open("a", encoding="utf-8")
                try:
                    subprocess.Popen(
                        [sys.executable, str(ROOT / "updater.py"), "--apply-and-restart", "--parent-pid", str(os.getpid())],
                        cwd=str(ROOT), env=os.environ.copy(), stdin=subprocess.DEVNULL,
                        stdout=log_handle, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True,
                    )
                finally:
                    log_handle.close()
                self._send_json({"ok": True, "message": f"Installing BRAWL IQ {status.get('latestVersion')} and restarting."}, 202)
                def stop_for_update(server_obj):
                    time.sleep(1.0)
                    server_obj.shutdown()
                threading.Thread(target=stop_for_update, args=(self.server,), daemon=True).start()
                return
            if path == "/api/config/key":
                if PUBLIC_MODE or os.environ.get("SUPERCELL_API_KEY"):
                    raise ApiError("The Supercell API key is managed securely by the site owner in hosting settings.", 403)
                key = str(body.get("apiKey") or "").strip()
                if not key or len(key) < 12:
                    raise ValueError("Paste the API key from your Supercell developer account.")
                # Validate the key before persisting it. The call is made from this Mac,
                # so the key's allowed IP needs to match this network's public IP.
                official_get("/brawlers", key)
                config = load_config()
                config["api_key"] = key
                config.setdefault("auto_sync", True)
                config.setdefault("sync_interval_minutes", DEFAULT_INTERVAL_MINUTES)
                save_config(config)
                self._send_json({"ok": True, "message": "API key verified and saved securely on this computer."})
                return
            if path == "/api/pro/sync":
                self._require_key()
                result=run_pro_collection_cycle()
                self._send_json(result,200 if result.get("ok") else 400)
                return
            if path == "/api/pro/bsc-sync":
                result=run_bsc_public_collection()
                self._send_json(result,200 if result.get("ok") else 502)
                return
            if path == "/api/pro-roster":
                api_key = self._require_key()
                tag = normalized_tag(str(body.get("tag") or ""))
                team = str(body.get("team") or "").strip()[:80]
                encoded_tag = urllib.parse.quote("#" + tag, safe="")
                profile = official_get(f"/players/{encoded_tag}", api_key)
                if not isinstance(profile, dict) or not profile.get("name"):
                    raise ApiError("Supercell did not return a valid player profile for that tag.", 502)
                name = str(profile.get("name") or tag)[:80]
                with DB_LOCK, database() as conn:
                    conn.execute("""INSERT INTO pro_roster(tag,name,team,added_at,last_profile_check) VALUES(?,?,?,?,?)
                        ON CONFLICT(tag) DO UPDATE SET name=excluded.name,team=excluded.team,last_profile_check=excluded.last_profile_check""",
                        (tag, name, team, utc_now(), utc_now()))
                    count = conn.execute("SELECT COUNT(*) FROM pro_roster").fetchone()[0]
                self._send_json({"ok": True, "player": {"tag": tag, "name": name, "team": team}, "count": count, "message": f"Added {name} to the Pro roster."})
                return
            if path == "/api/players":
                api_key = self._require_key()
                tag = normalized_tag(str(body.get("tag") or ""))
                encoded_tag = urllib.parse.quote("#" + tag, safe="")
                profile = official_get(f"/players/{encoded_tag}", api_key)
                name = str(profile.get("name") or tag)
                trophies = profile.get("trophies")
                highest = profile.get("highestTrophies")
                with DB_LOCK, database() as conn:
                    conn.execute(
                        """INSERT INTO tracked_players(tag,name,trophies,highest_trophies,added_at,discovery_depth,is_seed)
                           VALUES(?,?,?,?,?,0,0)
                           ON CONFLICT(tag) DO UPDATE SET name=excluded.name,trophies=excluded.trophies,
                           highest_trophies=excluded.highest_trophies""",
                        (tag, name, trophies, highest, utc_now()),
                    )
                sync_result = None
                try:
                    sync_result = sync_player_data(tag, api_key)
                except ApiError as exc:
                    with DB_LOCK, database() as conn:
                        conn.execute("UPDATE tracked_players SET last_error=? WHERE tag=?", (str(exc), tag))
                self._send_json({"ok": True, "player": {"tag": tag, "name": name, "trophies": trophies}, "sync": sync_result, "message": f"Added {name}. This player will also help discover other players through ranked matches."})
                return
            player_sync = re.fullmatch(r"/api/players/([A-Za-z0-9#]+)/sync", path)
            if player_sync:
                tag = normalized_tag(player_sync.group(1))
                api_key = self._require_key()
                if not SYNC_LOCK.acquire(blocking=False):
                    self._send_json({"error": "A sync is already running."}, 409)
                    return
                try:
                    with SYNC_STATE_LOCK:
                        SYNC_STATE.update({"running": True, "startedAt": utc_now(), "finishedAt": None, "currentPlayer": tag, "playersDone": 0, "playersTotal": 1, "newMatches": 0, "scanned": 0, "lastMessage": f"Syncing #{tag}…"})
                    result = sync_player_data(tag, api_key)
                    with SYNC_STATE_LOCK:
                        SYNC_STATE.update({"running": False, "finishedAt": utc_now(), "currentPlayer": None, "playersDone": 1, "newMatches": result["newMatches"], "scanned": result["scanned"], "lastMessage": f"Sync complete for #{tag}: {result['newMatches']} new matches."})
                    self._send_json({"ok": True, **result})
                except ApiError as exc:
                    with DB_LOCK, database() as conn:
                        conn.execute("UPDATE tracked_players SET last_error=? WHERE tag=?", (str(exc), tag))
                    with SYNC_STATE_LOCK:
                        SYNC_STATE.update({"running": False, "finishedAt": utc_now(), "currentPlayer": None, "lastMessage": str(exc)})
                    raise
                except Exception as exc:
                    with SYNC_STATE_LOCK:
                        SYNC_STATE.update({"running": False, "finishedAt": utc_now(), "currentPlayer": None, "lastMessage": f"Sync failed: {exc}"})
                    raise
                finally:
                    SYNC_LOCK.release()
                return
            if path in ("/api/sync", "/api/crawl/start"):
                if not self._require_key():
                    raise ApiError("Add your Supercell API key first.", 400)
                if not launch_crawl():
                    self._send_json({"ok": True, "started": False, "message": "A crawl is already running."}, 409)
                else:
                    self._send_json({"ok": True, "started": True, "message": "Mythic+ Ranked scan started. Official player profiles are checked; non-Ranked, non-Ranked-mode, and below-Mythic records are excluded."}, 202)
                return
            if path == "/api/settings":
                config = load_config()
                interval = int(body.get("syncIntervalMinutes", config.get("sync_interval_minutes", DEFAULT_INTERVAL_MINUTES)))
                interval = max(15, min(interval, 240))
                config["auto_sync"] = bool(body.get("autoSync", True))
                config["sync_interval_minutes"] = interval
                if isinstance(body.get("seedRegions"), list):
                    allowed = {"global", "US", "GB", "CA", "AU", "BR", "JP", "KR", "DE", "FR", "ES", "IT"}
                    regions = []
                    for item in body["seedRegions"]:
                        value = str(item).strip()
                        value = "global" if value.lower() == "global" else value.upper()
                        if value in allowed and value not in regions:
                            regions.append(value)
                    new_regions = regions or ["global"]
                    if new_regions != config.get("seed_regions", CRAWL_REGIONS):
                        # Re-seed promptly when the user changes regions instead of waiting 24 hours.
                        config.pop("last_leaderboard_seed_at", None)
                    config["seed_regions"] = new_regions
                save_config(config)
                self._send_json({"ok": True, "autoSync": config["auto_sync"], "syncIntervalMinutes": interval, "seedRegions": config.get("seed_regions", CRAWL_REGIONS)})
                return
            self._send_json({"error": "Not found."}, 404)
        except ApiError as exc:
            self._send_json({"error": str(exc)}, exc.status)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
        except Exception as exc:
            self._send_json({"error": f"Unexpected local collector error: {exc}"}, 500)

    def do_DELETE(self) -> None:
        if not self._safe_host():
            self._send_json({"error": "Host not allowed."}, 403)
            return
        original = urllib.parse.urlparse(self.path)
        path = original.path
        if PUBLIC_MODE:
            api_prefix = BASE_PATH + "/api/"
            if not path.startswith(api_prefix):
                self._send_json({"error": "Not found."}, 404)
                return
            if not self._is_logged_in():
                self._send_json({"error": "Enter the BRAWL IQ access password first."}, 401)
                return
            self.path = path[len(BASE_PATH):] + ("?" + original.query if original.query else "")
            path = urllib.parse.urlparse(self.path).path
        if path == "/api/corestats/snapshots":
            with CORESTATS_LOCK:
                try:
                    CORESTATS_PATH.unlink()
                except FileNotFoundError:
                    pass
            self._send_json({"ok": True, "message": "Imported Corestats Pro snapshots cleared from this computer."})
            return
        pro_match = re.fullmatch(r"/api/pro-roster/([A-Za-z0-9#]+)", path)
        if pro_match:
            try:
                tag = normalized_tag(pro_match.group(1))
                with DB_LOCK, database() as conn:
                    conn.execute("DELETE FROM pro_roster WHERE tag=?", (tag,))
                self._send_json({"ok": True, "tag": tag})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, 400)
            return
        match = re.fullmatch(r"/api/players/([A-Za-z0-9#]+)", path)
        if not match:
            self._send_json({"error": "Not found."}, 404)
            return
        try:
            tag = normalized_tag(match.group(1))
            with DB_LOCK, database() as conn:
                conn.execute("DELETE FROM tracked_players WHERE tag=?", (tag,))
            self._send_json({"ok": True, "tag": tag})
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)


def main() -> None:
    init_db()
    worker = threading.Thread(target=auto_sync_worker, daemon=True)
    worker.start()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    if PUBLIC_MODE:
        print("\nBRAWL IQ hosted server is running.")
        print(f"Private invite path: {BASE_PATH}/")
        print("Access password is required after the invite link.")
        print(f"Persistent data directory: {DATA_DIR}\n")
    else:
        print("\nBRAWL IQ local collector is running.")
        print(f"Open http://{HOST}:{PORT} in your browser.")
        print("Keep this Terminal window open while automatic collection is running.")
        print("Your API key and match database stay in this brawl_iq folder.\n")
        threading.Timer(1.0, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping BRAWL IQ collector…")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
