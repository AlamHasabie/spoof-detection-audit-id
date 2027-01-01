"""Project final ClipRecords onto schema/manifest.schema.json: the published manifest.

Drops everything local (path, lineage, extras) and checks every record against the schema.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Iterable

from . import __version__
from .ir import ClipRecord

REPO = Path(__file__).resolve().parents[2]
SCHEMA = REPO / "schema" / "manifest.schema.json"

MANIFEST_FIELDS = [
    "clip_id", "label", "corpus", "source_clip_id", "speaker_id", "gender", "accent",
    "content_stratum", "transcript_id", "text", "generator", "generator_version",
    "generator_voice_id", "generator_release_date", "is_cloned", "cloned_speaker_id",
    "access_date", "channel", "channel_params", "duration_s", "sample_rate_hz", "sha256",
    "source_sha256", "pair_id", "pair_matched_on",
]


def code_version() -> str:
    """spoofaudit <version> at <commit>, marked dirty if scripts/ has uncommitted changes."""
    def git(*a: str) -> str:
        return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True).stdout.strip()
    sha = git("rev-parse", "--short=12", "HEAD") or "nogit"
    dirty = bool(git("status", "--porcelain", "--", "scripts"))
    return f"spoofaudit {__version__} {sha}{'-dirty' if dirty else ''}"


def to_manifest(rec: ClipRecord, pipeline_version: str, protocol_version: str | None) -> dict[str, Any]:
    d = rec.to_dict()
    out = {k: d[k] for k in MANIFEST_FIELDS if d.get(k) is not None}
    if not out.get("is_cloned"):
        out.pop("is_cloned", None)  # schema default is false
    tools = sorted({step["tool"] for step in rec.lineage})
    out["pipeline_version"] = "; ".join([pipeline_version, *tools])
    if protocol_version:
        out["protocol_version"] = protocol_version
    return out


def export(records: Iterable[ClipRecord], out_path: Path, protocol_version: str | None,
           allow_dirty: bool = False) -> int:
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        raise SystemExit("export needs jsonschema: pip install -e scripts") from None

    pv = code_version()
    if pv.endswith("-dirty") and not allow_dirty:
        raise SystemExit(f"{pv}: commit scripts/ first so the manifest names real code "
                         "(or pass --allow-dirty for a throwaway export)")
    validator = Draft202012Validator(
        json.loads(SCHEMA.read_text(encoding="utf-8")),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )

    rows, errors, seen = [], [], set()
    for rec in records:
        row = to_manifest(rec, pv, protocol_version)
        if row["clip_id"] in seen:
            errors.append(f"{row['clip_id']}: duplicate clip_id")
        seen.add(row["clip_id"])
        for e in validator.iter_errors(row):
            where = "/".join(map(str, e.absolute_path)) or "(record)"
            errors.append(f"{row['clip_id']}: {where}: {e.message}")
        rows.append(row)
    if errors:
        shown = "\n  ".join(errors[:20])
        raise SystemExit(f"{len(errors)} schema errors, nothing written:\n  {shown}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)
