"""Download files from a GitHub repository pinned to one commit, checked against a lock file.

The lock file (protocol/sources/<dataset>.lock.json) records the commit and the sha256 of every
file fetched. It holds hashes only, no audio, so it is committed and published: anyone
reconstructing the evaluation set can verify they fetched the same bytes.
"""

from __future__ import annotations

import fnmatch
import json
import shutil
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .ir import sha256_file

USER_AGENT = "spoofaudit-fetch"
LOCK_DIR = Path(__file__).resolve().parents[2] / "protocol" / "sources"


@dataclass(frozen=True)
class GitHubSource:
    owner: str
    repo: str
    commit: str
    include: tuple[str, ...]  # glob patterns on repo paths; a file must match one

    def raw_url(self, path: str) -> str:
        return (
            f"https://raw.githubusercontent.com/{self.owner}/{self.repo}/{self.commit}/"
            + urllib.parse.quote(path)
        )


def _get(url: str, accept: str | None = None, attempts: int = 4):
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    for i in range(attempts):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
        except Exception as e:  # noqa: BLE001
            if i == attempts - 1:
                raise
            wait = 2 ** (i + 1)
            print(f"  retry in {wait}s after: {e}", file=sys.stderr)
            time.sleep(wait)


def list_files(src: GitHubSource) -> list[tuple[str, int]]:
    url = f"https://api.github.com/repos/{src.owner}/{src.repo}/git/trees/{src.commit}?recursive=1"
    with _get(url, accept="application/vnd.github+json") as r:
        tree = json.load(r)
    if tree.get("truncated"):
        raise RuntimeError("GitHub returned a truncated tree; list directories individually")
    out = [
        (e["path"], e["size"])
        for e in tree["tree"]
        if e["type"] == "blob" and any(fnmatch.fnmatchcase(e["path"], p) for p in src.include)
    ]
    return sorted(out)


def _lock_path(dataset: str) -> Path:
    return LOCK_DIR / f"{dataset}.lock.json"


def load_lock(dataset: str) -> dict | None:
    p = _lock_path(dataset)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def fetch(dataset: str, src: GitHubSource, dest: Path, update_lock: bool = False) -> dict:
    """Download every included file into dest, verifying against the lock.

    Without a lock, or with update_lock, writes a new lock from what was downloaded.
    With a lock, any hash mismatch is an error: the upstream bytes changed.
    """
    lock = None if update_lock else load_lock(dataset)
    if lock and lock["commit"] != src.commit:
        raise RuntimeError(
            f"lock pins commit {lock['commit']} but the dataset config pins {src.commit}; "
            "re-run with --update-lock if the change is intended"
        )
    locked = lock["files"] if lock else {}

    files = list_files(src)
    total = sum(s for _, s in files)
    print(f"{src.owner}/{src.repo}@{src.commit[:10]}: {len(files)} files, {total / 1e6:.1f} MB")

    record: dict[str, dict] = {}
    for i, (path, size) in enumerate(files, 1):
        out = dest / PurePosixPath(path)
        want = locked.get(path, {}).get("sha256")
        if out.exists() and out.stat().st_size == size:
            got = sha256_file(out)
            if want is None or got == want:
                record[path] = {"size": size, "sha256": got}
                continue
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.name + ".part")
        print(f"  [{i}/{len(files)}] {path} ({size / 1e6:.1f} MB)")
        with _get(src.raw_url(path)) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        if part.stat().st_size != size:
            part.unlink()
            raise RuntimeError(f"{path}: expected {size} bytes, got a different size")
        with open(part, "rb") as f:
            if f.read(40).startswith(b"version https://git-lfs"):
                part.unlink()
                raise RuntimeError(f"{path} is a Git LFS pointer; LFS download is not supported")
        got = sha256_file(part)
        if want is not None and got != want:
            part.unlink()
            raise RuntimeError(f"{path}: sha256 {got} does not match the lock ({want})")
        part.replace(out)
        record[path] = {"size": size, "sha256": got}

    missing = set(locked) - set(record)
    if missing:
        raise RuntimeError(f"files in the lock no longer upstream: {sorted(missing)[:5]}")

    if lock is None:
        LOCK_DIR.mkdir(parents=True, exist_ok=True)
        new_lock = {
            "dataset": dataset,
            "source": f"https://github.com/{src.owner}/{src.repo}",
            "commit": src.commit,
            "include": list(src.include),
            "files": record,
        }
        _lock_path(dataset).write_text(
            json.dumps(new_lock, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"wrote lock {_lock_path(dataset)}")
    else:
        print("all files match the lock")
    return record


def safe_extract(zip_path: Path, dest: Path) -> list[Path]:
    """Extract a zip, refusing any member that would land outside dest."""
    dest = dest.resolve()
    out: list[Path] = []
    with zipfile.ZipFile(zip_path) as z:
        for m in z.infolist():
            if m.is_dir():
                continue
            target = (dest / m.filename).resolve()
            if not target.is_relative_to(dest):
                raise RuntimeError(f"{zip_path.name}: member {m.filename!r} escapes the target")
            if target.exists() and target.stat().st_size == m.file_size:
                out.append(target)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as f:
                shutil.copyfileobj(src, f, 1 << 20)
            out.append(target)
    return out
