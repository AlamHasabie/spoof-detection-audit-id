"""The shared intermediate representation (IR) every stage reads and writes.

One ClipRecord per audio file, stored as JSONL. Dataset loaders emit ClipRecords; every transform
reads ClipRecords and emits new ones; export projects the final ClipRecords onto
schema/manifest.schema.json.

The IR is a superset of the published manifest. What it adds is local and never published:
the file path, the full transform lineage, and dataset-specific extras.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

IR_VERSION = 1


@dataclass
class ClipRecord:
    # Identity
    clip_id: str
    path: str  # relative to the data root; local only, never exported
    label: str  # "bona_fide" | "spoof"

    # Provenance (bona fide: the source recording; spoof: the corpus supplying the transcript)
    corpus: str | None = None
    source_clip_id: str | None = None
    speaker_id: str | None = None
    gender: str | None = None  # "F" | "M" | "unknown"
    accent: str | None = None  # INDspeech: "B" | "J" | "S" | "U" | "unknown"
    content_stratum: str | None = None  # "dialogue" | "digits" | "news"
    transcript_id: str | None = None
    text: str | None = None

    # Generation (spoofed clips only)
    generator: str | None = None
    generator_version: str | None = None
    generator_voice_id: str | None = None
    generator_release_date: str | None = None
    access_date: str | None = None
    is_cloned: bool = False
    cloned_speaker_id: str | None = None

    # Audio facts, measured from the file at `path`
    sample_rate_hz: int | None = None
    num_channels: int | None = None
    sample_width_bytes: int | None = None
    duration_s: float | None = None
    sha256: str | None = None
    source_sha256: str | None = None  # sha256 of the file the loader first saw, carried forward

    # Channel condition; None until a transform names one
    channel: str | None = None
    channel_params: dict[str, Any] = field(default_factory=dict)

    # What produced this file, oldest step first: [{"op", "params", "tool"}]
    lineage: list[dict[str, Any]] = field(default_factory=list)
    parent_clip_id: str | None = None

    # 2AFC pairing
    pair_id: str | None = None
    pair_matched_on: list[str] | None = None

    # Dataset-specific metadata that has no manifest field (e.g. which official lists a clip is on)
    extra: dict[str, Any] = field(default_factory=dict)

    ir_version: int = IR_VERSION

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ClipRecord":
        known = {f.name for f in dataclasses.fields(cls)}
        unknown = set(d) - known
        if unknown:
            raise ValueError(f"unknown IR fields: {sorted(unknown)}")
        return cls(**d)

    def derive(self, **changes: Any) -> "ClipRecord":
        """A copy for a transform's output. Deep-copies the mutable fields."""
        base = json.loads(json.dumps(self.to_dict()))
        base.update(changes)
        return ClipRecord.from_dict(base)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_wav(path: Path) -> dict[str, Any]:
    """Audio facts for a PCM WAV file, from the header and the byte count."""
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        frames = w.getnframes()
        return {
            "sample_rate_hz": rate,
            "num_channels": w.getnchannels(),
            "sample_width_bytes": w.getsampwidth(),
            "duration_s": round(frames / rate, 4),
        }


def measure(record: ClipRecord, data_root: Path) -> ClipRecord:
    """Fill the audio facts and sha256 from the file on disk."""
    p = data_root / record.path
    for k, v in probe_wav(p).items():
        setattr(record, k, v)
    record.sha256 = sha256_file(p)
    return record


def read_jsonl(path: Path) -> Iterator[ClipRecord]:
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield ClipRecord.from_dict(json.loads(line))
            except Exception as e:  # noqa: BLE001 - report the line, then re-raise
                raise ValueError(f"{path}:{n}: {e}") from e


def write_jsonl(path: Path, records: Iterable[ClipRecord]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
            n += 1
    tmp.replace(path)
    return n
