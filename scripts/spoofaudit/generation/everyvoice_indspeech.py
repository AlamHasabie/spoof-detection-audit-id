"""EveryVoice INDspeech: FastSpeech2 + HiFi-GAN trained on the indsp_news_tts speaker.

https://huggingface.co/davidguzmanr/EveryVoice-INDspeech-Indonesian (CC BY-NC-SA 4.0).

Its one voice is the news_tts speaker (SPK00_F), so its clips are speaker-matched to that corpus:
the one matched-pair condition available without a cloning permission (docs/permissions.md).

Trained on the corpus's 120-minute list (Orig_trainset_120min, 1,972 utterances). The 40-sentence
MOS test list (Orig_testset_MOS) was held out, so MOS sentences are unseen text for this model.
Clips from training sentences are flagged in extra.in_generator_training_set.

Needs its own environment: everyvoice >=0.3.1,<0.5 (0.5 mis-converts these checkpoints), which
needs Python 3.10-3.12 and torch 2.7.1. See scripts/README.md.
"""

from __future__ import annotations

import shutil
import tempfile
from importlib.metadata import version as pkg_version
from pathlib import Path

from ..ir import ClipRecord
from .base import PresetVoiceGenerator, Synthesis

REPO_ID = "davidguzmanr/EveryVoice-INDspeech-Indonesian"
REVISION = "c9ace1ed87f8e31769d1676967cf496a62e65a8d"  # main as of 2026-12-03
TRAINING_LIST = "Orig_trainset_120min"
VOICE = "speaker_0"


def _front_end(text: str) -> str:
    # As the model card: training transcripts were used as written; only whitespace is collapsed
    return " ".join(text.split())


class EveryVoiceIndspeech(PresetVoiceGenerator):
    name = "everyvoice-indspeech"
    release_date = "2026-12-03"
    training_lists = (TRAINING_LIST,)

    def __init__(self) -> None:
        self._loaded = False

    def voices(self) -> list[str]:
        return [VOICE]

    def version(self) -> str:
        return (f"{REPO_ID}@{REVISION[:12]}; everyvoice {pkg_version('everyvoice')}; "
                f"torch {pkg_version('torch')}")

    def pair_matched_on(self, voice_id: str, source: ClipRecord) -> list[str]:
        same_speaker = source.corpus == "indsp_news_tts" and source.speaker_id == "SPK00_F"
        return ["content", "speaker"] if same_speaker else ["content"]

    def load(self) -> None:
        if self._loaded:
            return
        try:
            from packaging.version import Version

            ev = pkg_version("everyvoice")
        except (ImportError, Exception) as e:  # PackageNotFoundError is not an ImportError
            raise SystemExit(f"everyvoice is not installed in this environment ({e}). "
                             "Use the EveryVoice environment: see scripts/README.md") from None
        if not Version("0.3.1") <= Version(ev) < Version("0.5"):
            raise SystemExit(f"everyvoice {ev} installed; this model needs >=0.3.1,<0.5 "
                             "(0.5 mis-converts its checkpoints)")

        import torch
        from huggingface_hub import snapshot_download
        from everyvoice.model.feature_prediction.FastSpeech2_lightning.fs2.cli.synthesize import (
            get_global_step,
        )
        from everyvoice.model.feature_prediction.FastSpeech2_lightning.fs2.model import FastSpeech2
        from everyvoice.model.vocoder.HiFiGAN_iSTFT_lightning.hfgl.utils import (
            load_hifigan_from_checkpoint,
        )

        local = Path(snapshot_download(REPO_ID, revision=REVISION, allow_patterns=["*.ckpt"]))
        self._device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        fp = local / "feature_prediction.ckpt"
        self._model = FastSpeech2.load_from_checkpoint(str(fp), map_location=self._device)
        self._model = self._model.to(self._device).eval()
        self._model_step = get_global_step(fp)
        voc = torch.load(str(local / "vocoder.ckpt"), map_location=self._device, weights_only=True)
        self._vocoder, self._vocoder_config = load_hifigan_from_checkpoint(voc, self._device)
        self._vocoder_step = voc["global_step"]

        symbols = self._model.config.text.symbols.model_dump()
        self._trained = {s for k, v in symbols.items() if k.endswith("_characters") for s in v}
        self._trained |= set(",.?!-")
        self._loaded = True

    def synthesize(self, text: str, voice_id: str, out_wav: Path,
                   duration_control: float = 1.0) -> Synthesis:
        from everyvoice.config.type_definitions import DatasetTextRepresentation
        from everyvoice.model.feature_prediction.FastSpeech2_lightning.fs2.cli.synthesize import (
            synthesize_helper,
        )
        from everyvoice.model.feature_prediction.FastSpeech2_lightning.fs2.type_definitions import (
            SynthesizeOutputFormats,
        )

        model_text = _front_end(text)
        dropped = "".join(sorted({c for c in model_text if c not in self._trained and c != " "}))
        if dropped:
            model_text = "".join(c for c in model_text if c in self._trained or c == " ")
        cuda = self._device.type == "cuda"
        with tempfile.TemporaryDirectory() as tmp:
            synthesize_helper(
                model=self._model, texts=None, style_reference=None, language=None, speaker=None,
                duration_control=duration_control, global_step=self._model_step,
                output_type=[SynthesizeOutputFormats.wav],
                text_representation=DatasetTextRepresentation.characters,
                accelerator="gpu" if cuda else "cpu", devices=1, device=self._device,
                batch_size=1, num_workers=0, filelist=None,
                filelist_data=[dict(basename="utt", characters=model_text, language="und",
                                    speaker=voice_id, duration_control=duration_control,
                                    is_last_input_chunk=True)],
                output_dir=Path(tmp), teacher_forcing_directory=None, vocoder_model=self._vocoder,
                vocoder_config=self._vocoder_config, vocoder_global_step=self._vocoder_step,
            )
            (wav,) = Path(tmp).glob("**/*.wav")
            shutil.move(wav, out_wav)
        return Synthesis(model_text=model_text, dropped=dropped,
                         params={"duration_control": duration_control,
                                 "device": self._device.type})
