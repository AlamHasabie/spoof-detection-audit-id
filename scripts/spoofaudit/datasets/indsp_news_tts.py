"""INDspeech_NEWS_TTS: one female speaker of standard Indonesian, about 2,000 sentences, 16 kHz.

https://github.com/s-sakti/data_indsp_news_tts (CC BY-NC-SA 4.0). This is the speaker the
EveryVoice INDspeech model was trained on.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from ..fetch import GitHubSource, fetch, safe_extract
from ..ir import ClipRecord, measure
from .base import Dataset

SOURCE = GitHubSource(
    owner="s-sakti",
    repo="data_indsp_news_tts",
    commit="f704939f1d67da33ce9b65f5a3c5328fab1c38ff",  # main as of 2022-09-17
    include=("README.md", "LICENSE_CC-BY-NC-SA-4.0.txt", "speech/*.zip", "text/*", "lst/*"),
)

UTT_ID = re.compile(r"SPK\d+_[FM]_\d{4}[A-Z]?")  # e.g. SPK00_F_1158A


class IndspNewsTts(Dataset):
    name = "indsp_news_tts"

    def fetch(self, data_root: Path, update_lock: bool = False) -> None:
        root = self.root(data_root)
        fetch(self.name, SOURCE, root / "raw", update_lock=update_lock)
        zips = sorted((root / "raw" / "speech").glob("*.zip"))
        n = sum(len(safe_extract(z, root / "wav")) for z in zips)
        print(f"extracted {n} files from {len(zips)} zips into {root / 'wav'}")

    def load(self, data_root: Path) -> Iterator[ClipRecord]:
        root = self.root(data_root)
        orig = _read_table(root / "raw" / "text" / "orig_transcript")
        norm = _read_table(root / "raw" / "text" / "norm_transcript")
        lists = _read_lists(root / "raw" / "lst")

        wavs = sorted((root / "wav").rglob("*.wav"))
        if not wavs:
            raise SystemExit(f"no wav files under {root / 'wav'}; run fetch first")
        for wav in wavs:
            utt = wav.stem  # SPK00_F_XXXX: speaker SPK00_F, sentence XXXX
            if utt not in orig:
                raise ValueError(f"{wav.name} has no transcript")
            rec = ClipRecord(
                clip_id=f"{self.name}.{utt}",
                path=wav.relative_to(data_root).as_posix(),
                label="bona_fide",
                corpus=self.name,
                source_clip_id=wav.name,
                speaker_id="SPK00_F",
                gender="F",
                accent="U",  # the README: standard Indonesian, no accent
                content_stratum="news",
                transcript_id=utt,
                text=orig[utt],
                extra={"norm_text": norm.get(utt), "lists": sorted(lists.get(utt, []))},
            )
            measure(rec, data_root)
            rec.source_sha256 = rec.sha256
            yield rec


def _read_table(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            key, _, text = line.partition("\t")
            out[key.strip()] = text.strip()
    return out


def _read_lists(lst_dir: Path) -> dict[str, list[str]]:
    """Which official train/test lists each utterance is on (Orig_* and ZRChallenge_*)."""
    member: dict[str, list[str]] = {}
    for p in sorted(lst_dir.glob("*.lst")):
        if not p.name.startswith(("Orig_", "ZRChallenge_")):
            continue  # word.lst and phoneme.lst are vocabularies, not utterance lists
        for line in p.read_text(encoding="utf-8").splitlines():
            # Orig_testset_SUS.lst holds text-only sentences ("SUS01: ..."), no recorded audio
            if UTT_ID.fullmatch(line.strip()):
                member.setdefault(line.strip(), []).append(p.stem)
    return member
