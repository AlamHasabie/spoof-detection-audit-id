"""Dataset adapters. Each one knows a corpus's layout and emits the shared ClipRecord IR."""

from __future__ import annotations

from .base import Dataset
from .indsp_news_tts import IndspNewsTts

REGISTRY: dict[str, Dataset] = {d.name: d for d in (IndspNewsTts(),)}


def get(name: str) -> Dataset:
    try:
        return REGISTRY[name]
    except KeyError:
        raise SystemExit(f"unknown dataset {name!r}; known: {', '.join(sorted(REGISTRY))}") from None
