"""Keeps today's pictures and video on a separate 'media' branch.

Instagram needs a public web link to the video, so the repo is public and the video
link is a raw.githubusercontent.com address pinned to one commit (never a stale copy).
The branch is wiped every morning, so old videos do not pile up.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests

from . import config

LOCAL = config.ROOT / "work" / "media_local"   # used when testing on a PC


def _git(*args, cwd):
    run = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if run.returncode != 0:                  # never show the token-bearing command line
        raise RuntimeError(config.scrub(f"git {args[0]} failed: {run.stderr.strip()[:300]}"))


def save(files: list[Path], fresh: bool) -> str:
    """Upload files. fresh=True starts the day's branch from empty. Returns the commit id."""
    if not config.GITHUB_REPOSITORY:
        LOCAL.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copy(f, LOCAL / f.name)
        return "local"
    url = f"https://x-access-token:{config.need('GITHUB_TOKEN')}@github.com/{config.GITHUB_REPOSITORY}.git"
    with tempfile.TemporaryDirectory() as tmp:
        _git("init", "-q", cwd=tmp)
        _git("config", "user.name", "tishzo-robot", cwd=tmp)
        _git("config", "user.email", "robot@users.noreply.github.com", cwd=tmp)
        _git("remote", "add", "origin", url, cwd=tmp)
        if fresh:
            _git("checkout", "-q", "--orphan", "media", cwd=tmp)
        else:
            _git("fetch", "-q", "--depth", "1", "origin", "media", cwd=tmp)
            _git("checkout", "-q", "-b", "media", "FETCH_HEAD", cwd=tmp)
        for f in files:
            shutil.copy(f, Path(tmp) / f.name)
        _git("add", "-A", cwd=tmp)
        _git("commit", "-q", "-m", f"media {config.today_str()}", cwd=tmp)
        _git("push", "-q", *(["-f"] if fresh else []), "origin", "media", cwd=tmp)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp, capture_output=True,
                             text=True, check=True).stdout.strip()
    return sha


def url(sha: str, name: str) -> str:
    if sha == "local":
        return str(LOCAL / name)
    return f"https://raw.githubusercontent.com/{config.GITHUB_REPOSITORY}/{sha}/{name}"


def fetch(sha: str, name: str, out: Path) -> Path:
    """Get a saved file back (a later run needs the morning's pictures)."""
    if sha == "local":
        shutil.copy(LOCAL / name, out)
        return out
    r = requests.get(url(sha, name), timeout=120)
    r.raise_for_status()
    out.write_bytes(r.content)
    return out
