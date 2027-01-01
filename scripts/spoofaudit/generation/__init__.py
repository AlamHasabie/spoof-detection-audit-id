"""Generator adapters. Each turns transcripts into spoofed clips in the shared ClipRecord IR.

Generators import their heavy dependencies only in load(), so this registry imports anywhere; each
generator's dependencies are a pip extra (see scripts/pyproject.toml).
"""

from __future__ import annotations

from .base import Generator, PresetVoiceGenerator, ReferenceVoiceGenerator, generate
from .everyvoice_indspeech import EveryVoiceIndspeech

REGISTRY: dict[str, PresetVoiceGenerator] = {g.name: g for g in (EveryVoiceIndspeech(),)}


def get(name: str) -> PresetVoiceGenerator:
    try:
        return REGISTRY[name]
    except KeyError:
        raise SystemExit(f"unknown generator {name!r}; known: {', '.join(sorted(REGISTRY))}") from None


__all__ = ["Generator", "PresetVoiceGenerator", "ReferenceVoiceGenerator", "generate", "REGISTRY", "get"]
