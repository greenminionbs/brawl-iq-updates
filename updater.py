#!/usr/bin/env python3
"""Safe in-place BRAWL IQ updater. Uses only Python's standard library."""
from __future__ import annotations
import hashlib, json, os, re, shutil, tempfile, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

TIMEOUT = 25

def _read_config(config_path: Path):
    try: cfg=json.loads(config_path.read_text('utf-8'))
    except (OSError, json.JSONDecodeError): cfg={}
    repo=str(cfg.get('repository') or '').strip()
    branch=str(cfg.get('branch') or 'main').strip()
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,39}/[A-Za-z0-9_.-]{1,100}', repo):
        raise ValueError('Set a valid public GitHub repository in Data Lab → App updates first.')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', branch): raise ValueError('Invalid update branch.')
    return repo, branch, str(cfg.get('manifest_path') or 'updates/manifest.json')

def _get(url: str) -> bytes:
    req=urllib.request.Request(url, headers={'User-Agent':'BRAWL-IQ-Updater/1.0','Accept':'application/vnd.github.raw+json'})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
        data=response.read(20*1024*1024+1)
    if len(data)>20*1024*1024: raise ValueError('Update file exceeds the 20 MB safety limit.')
    return data

def _manifest(root: Path, config_path: Path):
    repo,branch,manifest_path=_read_config(config_path)
    url=f'https://raw.githubusercontent.com/{repo}/{branch}/{manifest_path}'
    try: manifest=json.loads(_get(url).decode('utf-8'))
    except Exception as exc: raise RuntimeError(f'Could not read the GitHub update manifest: {exc}') from exc
    files=manifest.get('files')
    if not isinstance(files,dict) or not files: raise ValueError('The update manifest has no files to install.')
    return repo,branch,manifest

def _safe_target(root: Path, name: str) -> Path:
    p=PurePosixPath(name)
    if p.is_absolute() or not p.parts or any(x in ('..','.') or x.startswith('.') for x in p.parts):
        raise ValueError(f'Unsafe path in update manifest: {name}')
    if name.lower() in {'private_config.json','update_config.json','brawl_iq.sqlite3','corestats_snapshots.json'}:
        raise ValueError(f'Refusing to replace local data/configuration file: {name}')
    target=(root.joinpath(*p.parts)).resolve()
    if root.resolve() not in target.parents: raise ValueError(f'Update path escapes the app folder: {name}')
    return target

def check_for_updates():
    # updater.py is imported by server.py with its working directory set to the app root.
    root=Path(__file__).resolve().parent
    config=root/'update_config.json'
    try:
        repo,branch,manifest=_manifest(root,config)
        current=(root/'VERSION').read_text('utf-8').strip() if (root/'VERSION').exists() else 'UNKNOWN'
        changed=[]
        for name,entry in manifest['files'].items():
            target=_safe_target(root,name)
            expected=entry.get('sha256') if isinstance(entry,dict) else entry
            if not isinstance(expected,str) or not re.fullmatch(r'[a-fA-F0-9]{64}',expected): raise ValueError(f'Invalid SHA-256 in manifest for {name}.')
            actual=hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else None
            if actual!=expected.lower(): changed.append(name)
        latest=str(manifest.get('version') or 'UNKNOWN')
        return {'configured':True,'available':bool(changed) or current!=latest,'currentVersion':current,'latestVersion':latest,'changedCount':len(changed),'changedFiles':changed,'releaseNotes':str(manifest.get('notes') or ''),'repository':repo,'branch':branch}
    except Exception as exc:
        return {'configured':False,'available':False,'error':str(exc)}

def install_update(root: Path, config_path: Path):
    root=Path(root).resolve()
    repo,branch,manifest=_manifest(root,Path(config_path))
    files=manifest['files']
    stage=Path(tempfile.mkdtemp(prefix='.brawliq-update-',dir=str(root)))
    backup=root/'.brawliq-update-backups'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    prepared=[]
    try:
        # Download and validate every file before changing any installed file.
        for name,entry in files.items():
            target=_safe_target(root,name)
            expected=entry.get('sha256') if isinstance(entry,dict) else entry
            if not isinstance(expected,str) or not re.fullmatch(r'[a-fA-F0-9]{64}',expected): raise ValueError(f'Invalid SHA-256 for {name}.')
            url=f'https://raw.githubusercontent.com/{repo}/{branch}/{name}'
            data=_get(url)
            actual=hashlib.sha256(data).hexdigest()
            if actual.lower()!=expected.lower(): raise ValueError(f'SHA-256 verification failed for {name}; nothing was installed.')
            staged=stage.joinpath(*PurePosixPath(name).parts);staged.parent.mkdir(parents=True,exist_ok=True);staged.write_bytes(data)
            prepared.append((name,target,staged))
        backup.mkdir(parents=True,exist_ok=True)
        replaced=[]
        try:
            for name,target,staged in prepared:
                target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists():
                    b=backup.joinpath(*PurePosixPath(name).parts);b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,b)
                os.replace(staged,target);replaced.append(name)
        except Exception:
            # Roll back any partially replaced app files from the backup.
            for name,target,_ in reversed(prepared):
                b=backup.joinpath(*PurePosixPath(name).parts)
                if b.exists(): os.replace(b,target)
            raise
        version=str(manifest.get('version') or 'new version')
        return {'ok':True,'version':version,'installedFiles':replaced,'message':'BRAWL IQ alpha update installed and SHA-256 verified. Your local database and private configuration were not touched. Restart BRAWL IQ to finish.'}
    finally:
        shutil.rmtree(stage,ignore_errors=True)
