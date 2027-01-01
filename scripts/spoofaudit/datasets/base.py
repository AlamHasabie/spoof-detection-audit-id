"""What every dataset adapter provides. Everything downstream sees only ClipRecords."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterator

from ..ir import ClipRecord


class Dataset(ABC):
    #: Registry key and directory name under corpora/, e.g. "indsp_news_tts"
    name: str

    def root(self, data_root: Path) -> Path:
        """Where this corpus lives: <data_root>/corpora/<name>. corpora/ is gitignored."""
        return data_root / "corpora" / self.name

    @abstractmethod
    def fetch(self, data_root: Path, update_lock: bool = False) -> None:
        """Download (and unpack) the raw corpus into root(data_root)."""

    @abstractmethod
    def load(self, data_root: Path) -> Iterator[ClipRecord]:
        """Yield one ClipRecord per audio file, with `path` relative to data_root.

        Records carry the audio facts and sha256 of the file as found; no audio is modified here.
        """
