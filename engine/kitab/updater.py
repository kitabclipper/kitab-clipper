"""Updates from the project's GitHub releases.

Checks the latest release of kitabclipper/kitab-clipper, downloads its Setup
file into data\\updates, and makes sure it is the real thing before it is
run: the file must come from this repository's own release address, match
GitHub's SHA-256 checksum for it exactly, and be a Kitab Clipper Setup file.
Setup itself then replaces the program and keeps data\\.

Nothing is sent to GitHub except the request itself (no account, no key).
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from . import paths

REPO = "kitabclipper/kitab-clipper"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
ASSET = re.compile(r"^Kitab[. ]Clipper[. ]Setup[. ](\d+)\.(\d+)\.(\d+)\.exe$")
MAGIC = b"KCSETUP1"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "KitabClipper-updater"}


class UpdateError(ValueError):
    """A plain-language reason an update could not be checked or fetched."""


def version_tuple(text: str) -> tuple[int, int, int]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    if not m:
        raise UpdateError(f"{text!r} is not a version number.")
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def updates_dir() -> Path:
    return paths.DATA / "updates"


def installed() -> bool:
    """True for a copy installed by Setup (it has its remover beside it).
    A copy run from the project folder is updated by building it instead."""
    return (paths.ROOT / "Uninstall Kitab Clipper.exe").exists()


def _get_json(url: str, opener) -> dict:
    try:
        with opener(urllib.request.Request(url, headers=HEADERS), timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("No public release was found on GitHub (none published yet, or the repository is private).") from None
        if e.code in (403, 429):
            raise UpdateError("GitHub is limiting update checks right now. Try again in an hour.") from None
        raise UpdateError(f"GitHub answered with an error ({e.code}). Try again later.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise UpdateError("GitHub could not be reached. Check the internet connection.") from None
    except ValueError:
        raise UpdateError("GitHub sent back something unexpected. Try again later.") from None


def _pick_asset(release: dict) -> dict | None:
    for asset in release.get("assets") or []:
        if ASSET.match(asset.get("name", "")) and str(asset.get("browser_download_url", "")).startswith(DOWNLOAD_PREFIX):
            return asset
    return None


def check(current: str, opener=urllib.request.urlopen) -> dict:
    release = _get_json(LATEST, opener)
    asset = _pick_asset(release)
    if asset is None:
        raise UpdateError("The latest release on GitHub has no Setup file.")
    latest = ".".join(map(str, version_tuple(asset["name"])))
    digest = str(asset.get("digest") or "")
    return {
        "current": current,
        "latest": latest,
        "newer": version_tuple(latest) > version_tuple(current),
        "installed": installed(),
        "size_mb": round(int(asset.get("size", 0)) / 1_000_000),
        "notes": str(release.get("body") or "")[:4000],
        "published": str(release.get("published_at") or "")[:10],
        "checkable": digest.startswith("sha256:"),
    }


def download(current: str, on_progress=lambda s: None, opener=urllib.request.urlopen) -> dict:
    """Fetches the newer Setup and checks it. Returns its path."""
    release = _get_json(LATEST, opener)
    asset = _pick_asset(release)
    if asset is None:
        raise UpdateError("The latest release on GitHub has no Setup file.")
    latest = ".".join(map(str, version_tuple(asset["name"])))
    if version_tuple(latest) <= version_tuple(current):
        raise UpdateError(f"Kitab Clipper {current} is already the newest version.")
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise UpdateError("GitHub gave no checksum for this Setup file, so it was not downloaded. Get it from the GitHub page instead.")
    want_hash = digest.removeprefix("sha256:").lower()
    size = int(asset.get("size", 0))

    folder = updates_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*"):  # earlier downloads: keep only the one being made
        old.unlink(missing_ok=True)
    final = folder / f"Kitab Clipper Setup {latest}.exe"
    part = final.with_suffix(".part")

    sha = hashlib.sha256()
    got = 0
    shown = -1
    try:
        req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": HEADERS["User-Agent"]})
        with opener(req, timeout=60) as r, open(part, "wb") as out:
            while chunk := r.read(1 << 20):
                out.write(chunk)
                sha.update(chunk)
                got += len(chunk)
                pct = int(got * 100 / size) if size else 0
                if pct != shown:
                    on_progress(f"Downloading version {latest}: {got // 1_000_000} of {size // 1_000_000} MB ({pct}%)")
                    shown = pct
    except (urllib.error.URLError, TimeoutError, OSError):
        part.unlink(missing_ok=True)
        raise UpdateError("The download stopped. Check the internet connection and try again.") from None

    on_progress("Checking the download")
    problem = None
    if got != size:
        problem = "The download is incomplete."
    elif sha.hexdigest() != want_hash:
        problem = "The download does not match GitHub's checksum."
    else:
        with open(part, "rb") as f:
            f.seek(-8, 2)
            if f.read(8) != MAGIC:
                problem = "The download is not a Kitab Clipper Setup file."
    if problem:
        part.unlink(missing_ok=True)
        raise UpdateError(problem + " It was deleted and nothing was installed. Try again.")
    part.replace(final)
    return {"path": str(final), "version": latest}
