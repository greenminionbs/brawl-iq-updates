#!/usr/bin/env python3
"""Incremental updater for BRAWL IQ. Updates app code only; never touches user data."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("BRAWL_IQ_DATA_DIR", str(Path.home() / "Library/Application Support/BRAWL IQ"))).expanduser()
CONFIG_PATH = ROOT / "update_config.json"
VERSION_PATH = ROOT / "VERSION"
ALLOWED_FILES = {
    "server.py",
    "index.html",
    "START_BRAWL_IQ.command",
    "updater.py",
    "VERSION",
    "README-START-HERE.txt",
}
MAX_FILE_SIZE = 12 * 1024 * 1024
USER_AGENT = "BRAWL-IQ-Updater/1.0"


class UpdateError(RuntimeError):
    pass


def load_source() -> dict:
    try:
        config = json.loads(CONFIG_PATH.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UpdateError("The update configuration could not be read.") from exc
    if not isinstance(config, dict):
        raise UpdateError("The update configuration is invalid.")
    repo = str(config.get("repository", "")).strip()
    branch = str(config.get("branch", "main")).strip() or "main"
    manifest_path = str(config.get("manifest_path", "updates/manifest.json")).strip()
    if not repo:
        raise UpdateError("Automatic updates are not connected yet. Connect the GitHub repository once in Data Lab.")
    parts = repo.split("/")
    if len(parts) != 2 or not all(parts) or any(".." in p for p in parts):
        raise UpdateError("Repository must be written as owner/repository.")
    if any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for ch in parts[0] + parts[1]):
        raise UpdateError("Repository name contains unsupported characters.")
    if any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for ch in branch):
        raise UpdateError("Branch name contains unsupported characters.")
    mp = PurePosixPath(manifest_path)
    if mp.is_absolute() or ".." in mp.parts:
        raise UpdateError("Manifest path is invalid.")
    return {"repository": repo, "branch": branch, "manifest_path": str(mp)}


def _github_raw_url(source: dict, path: str) -> str:
    owner, repo = source["repository"].split("/", 1)
    quoted_branch = urllib.parse.quote(source["branch"], safe="")
    quoted_path = "/".join(urllib.parse.quote(part, safe="") for part in PurePosixPath(path).parts)
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{quoted_branch}/{quoted_path}"


def fetch_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = response.read(MAX_FILE_SIZE + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("Update manifest or file was not found. Check the repository and branch.") from exc
        raise UpdateError(f"Update server returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise UpdateError(f"Could not reach the update server: {exc}") from exc
    if len(data) > MAX_FILE_SIZE:
        raise UpdateError("An update file is larger than the allowed size.")
    return data


def read_manifest(source: dict) -> dict:
    raw = fetch_bytes(_github_raw_url(source, source["manifest_path"]))
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("The update manifest is not valid JSON.") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        raise UpdateError("The update manifest has an invalid structure.")
    version = str(manifest.get("version", "")).strip()
    if not version:
        raise UpdateError("The update manifest does not specify a version.")
    for relative, digest in manifest["files"].items():
        if relative not in ALLOWED_FILES:
            raise UpdateError(f"The manifest contains a blocked update path: {relative}")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest.lower()):
            raise UpdateError(f"The manifest contains an invalid checksum for {relative}.")
    return manifest


def file_hash(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except FileNotFoundError:
        return None


def current_version() -> str:
    try:
        return VERSION_PATH.read_text("utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def check_for_updates() -> dict:
    source = load_source()
    manifest = read_manifest(source)
    latest_files = manifest["files"]
    changed = [name for name, digest in latest_files.items() if file_hash(ROOT / name) != digest.lower()]
    return {
        "configured": True,
        "repository": source["repository"],
        "currentVersion": current_version(),
        "latestVersion": manifest["version"],
        "available": bool(changed) or manifest["version"] != current_version(),
        "changedFiles": changed,
        "changedCount": len(changed),
        "releaseNotes": str(manifest.get("notes", ""))[:1500],
    }


def _wait_for_parent_exit(pid: int, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            raise UpdateError("Could not confirm that BRAWL IQ has stopped. Close it and try again.")
        time.sleep(0.25)
    raise UpdateError("BRAWL IQ did not stop in time. Close it and run the update again.")


def apply_update(restart: bool = False) -> dict:
    source = load_source()
    manifest = read_manifest(source)
    changed = [name for name, digest in manifest["files"].items() if file_hash(ROOT / name) != digest.lower()]
    if not changed:
        return {"updated": False, "message": "BRAWL IQ is already up to date.", "version": current_version()}

    # Download and verify every changed file before replacing anything.
    staged: dict[str, bytes] = {}
    for relative in changed:
        data = fetch_bytes(_github_raw_url(source, relative))
        actual = hashlib.sha256(data).hexdigest()
        expected = manifest["files"][relative].lower()
        if actual != expected:
            raise UpdateError(f"Checksum verification failed for {relative}. No files were changed.")
        staged[relative] = data

    backup_root = DATA_DIR / "update-backups" / datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root.mkdir(parents=True, exist_ok=True)
    replaced: list[str] = []
    try:
        # Replace VERSION last so it always reflects a fully applied update.
        ordered = sorted(staged, key=lambda x: (x == "VERSION", x))
        for relative in ordered:
            target = ROOT / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                backup = backup_root / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)
            fd, temp_name = tempfile.mkstemp(prefix=".brawliq-update-", dir=str(target.parent))
            try:
                with os.fdopen(fd, "wb") as out:
                    out.write(staged[relative])
                    out.flush()
                    os.fsync(out.fileno())
                os.chmod(temp_name, 0o755 if relative.endswith(".command") else 0o644)
                os.replace(temp_name, target)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
            replaced.append(relative)
    except Exception:
        # Restore every file already replaced, in reverse order.
        for relative in reversed(replaced):
            backup = backup_root / relative
            target = ROOT / relative
            if backup.exists():
                shutil.copy2(backup, target)
            elif target.exists():
                target.unlink()
        raise

    result = {"updated": True, "version": str(manifest["version"]), "changedFiles": replaced, "backup": str(backup_root)}
    if restart:
        log_path = DATA_DIR / "brawl_iq.log"
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("a", encoding="utf-8")
        env = os.environ.copy()
        env["BRAWL_IQ_DATA_DIR"] = str(DATA_DIR)
        subprocess.Popen(
            [sys.executable, str(ROOT / "server.py")],
            cwd=str(ROOT), env=env,
            stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True,
        )
        log_handle.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="BRAWL IQ incremental updater")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--apply-and-restart", action="store_true")
    parser.add_argument("--parent-pid", type=int)
    args = parser.parse_args()
    try:
        if args.check:
            print(json.dumps(check_for_updates(), indent=2))
            return 0
        if args.apply_and_restart and args.parent_pid:
            _wait_for_parent_exit(args.parent_pid)
            result = apply_update(restart=True)
        else:
            result = apply_update(restart=False)
        print(json.dumps(result, indent=2))
        return 0
    except UpdateError as exc:
        print(f"Update error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
