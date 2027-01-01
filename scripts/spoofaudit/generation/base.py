"""Generators: text in, spoofed audio and ClipRecords out.

Class family, by what a generator is given about the target voice:

  Generator                 anything that turns text into speech
  ├── PresetVoiceGenerator  text + a voice the system already has (a preset, or the single speaker a
  │                         model was trained on). No reference audio is ever passed. Phase 1.
  └── ReferenceVoiceGenerator
                            text + reference audio of a real speaker (zero-shot cloning or
                            fine-tuning). Out of scope until permission is recorded in
                            docs/permissions.md; not implemented.

A generator writes audio at its native rate. The shared 16 kHz resample is a transform applied
afterwards, identically to bona fide and spoofed clips (PROTOCOL.md).
"""

from __future__ import annotations

import datetime as dt
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..ir import ClipRecord, measure


@dataclass
class Synthesis:
    """What one synthesize() call reports back, beyond the file it wrote."""
    model_text: str  # the text the model actually received, after its own front end
    dropped: str = ""  # characters the front end removed
    params: dict[str, Any] = field(default_factory=dict)


class Generator(ABC):
    #: Family name, goes to manifest.generator, e.g. "everyvoice-indspeech"
    name: str
    #: "preset" or "reference"; recorded in each clip's extra for filtering
    mode: str
    #: Public release date of the pinned version (ISO date), for the vintage axis
    release_date: str | None = None
    #: Official corpus lists (as in ClipRecord.extra["lists"]) the model was trained on, where known.
    #: Clips synthesized from those sentences are flagged: the model has seen that exact text.
    training_lists: tuple[str, ...] = ()

    @abstractmethod
    def version(self) -> str:
        """Exact version string for manifest.generator_version: model revision and library versions.

        A product name is not a version. Must be stable for a given install.
        """

    @abstractmethod
    def load(self) -> None:
        """Download and load the model. Called once before any synthesis."""


class PresetVoiceGenerator(Generator):
    mode = "preset"

    @abstractmethod
    def voices(self) -> list[str]:
        """Voice identifiers this generator offers."""

    @abstractmethod
    def synthesize(self, text: str, voice_id: str, out_wav: Path) -> Synthesis:
        """Write speech for `text` in `voice_id` to `out_wav` (WAV, native rate)."""

    def pair_matched_on(self, voice_id: str, source: ClipRecord) -> list[str]:
        """Which dimensions a clip from this voice controls against its bona fide source.

        Content always (same transcript). Speaker only where the voice is that speaker's.
        """
        return ["content"]


class ReferenceVoiceGenerator(Generator):
    """Cloning from reference audio of a real speaker. Deliberately not implemented.

    PROTOCOL.md (Ethics) and docs/permissions.md: no reference audio of a real speaker is submitted to
    any generator until the rights holder's permission is recorded.
    """
    mode = "reference"

    def load(self) -> None:
        raise NotImplementedError("cloning is out of scope until permission is recorded")


def generate(sources: Iterable[ClipRecord], gen: PresetVoiceGenerator, voice_id: str, *,
             data_root: Path, out_dir: Path) -> Iterator[ClipRecord]:
    """One spoofed clip per source record, from the source's transcript, in `voice_id`.

    Sources are bona fide records; their text drives generation and their clip_id is kept in
    extra.paired_with so a later pairing step can join the two.
    """
    if voice_id not in gen.voices():
        raise SystemExit(f"{gen.name} has no voice {voice_id!r}; voices: {', '.join(gen.voices())}")
    gen.load()  # before returning, so a missing model fails before any output is opened
    return _run(sources, gen, voice_id, data_root, out_dir)


def _run(sources: Iterable[ClipRecord], gen: PresetVoiceGenerator, voice_id: str, data_root: Path,
         out_dir: Path) -> Iterator[ClipRecord]:
    version = gen.version()
    today = dt.date.today().isoformat()
    for src in sources:
        if not src.text:
            raise ValueError(f"{src.clip_id} has no text to synthesize")
        clip_id = f"{gen.name}.{voice_id}.{src.transcript_id or src.clip_id}"
        dst = out_dir / gen.name / voice_id / (re.sub(r"[^A-Za-z0-9._~-]", "_", clip_id) + ".wav")
        dst.parent.mkdir(parents=True, exist_ok=True)
        s = gen.synthesize(src.text, voice_id, dst)
        if s.dropped:
            print(f"  {clip_id}: front end dropped {s.dropped!r}")
        rec = ClipRecord(
            clip_id=clip_id,
            path=dst.resolve().relative_to(data_root.resolve()).as_posix(),
            label="spoof",
            corpus=src.corpus,
            content_stratum=src.content_stratum,
            transcript_id=src.transcript_id,
            text=src.text,
            generator=gen.name,
            generator_version=version,
            generator_voice_id=voice_id,
            generator_release_date=gen.release_date,
            access_date=today,
            is_cloned=False,
            lineage=[{"op": "generate", "params": {"voice_id": voice_id, **s.params},
                      "tool": version}],
            extra={
                "generation_mode": gen.mode,
                "model_text": s.model_text,
                "dropped_chars": s.dropped,
                "paired_with": src.clip_id,
                "pair_matched_on": gen.pair_matched_on(voice_id, src),
                "source_lists": src.extra.get("lists", []),
                "in_generator_training_set": bool(
                    set(gen.training_lists) & set(src.extra.get("lists", []))),
            },
        )
        measure(rec, data_root)
        rec.source_sha256 = rec.sha256
        yield rec
