"""Audio transforms: ClipRecords in, new ClipRecords and files out.

Every op runs through ffmpeg, so the whole chain is one pinned tool whose version is recorded in
each record's lineage. Outputs are 16-bit PCM WAV written with bitexact flags, so the same input,
parameters and ffmpeg build give the same sha256.

Ops:
  resample  to a sample rate and channel count (the single shared resample in PROTOCOL.md)
  opus      encode with libopus at a bitrate, decode back to the input rate
  g711      downsample to 8 kHz, encode mu-law or A-law, decode back to the input rate

An op never names the channel condition on its own. Pass channel="opus_lo" etc. to label the
output; its exact parameters go into channel_params. See PROTOCOL.md, Channel conditions.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .ir import ClipRecord, measure

CHANNEL_OPS = {"opus", "g711"}  # ops that degrade the signal; their params become channel_params


@functools.cache
def ffmpeg_version() -> str:
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise SystemExit("ffmpeg not found on PATH. Install it (see scripts/README.md) and retry.")
    out = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True).stdout
    m = re.match(r"ffmpeg version (\S+)", out)
    if "--enable-libopus" not in out:
        raise SystemExit("this ffmpeg build has no libopus; install a full build")
    if "--enable-libsoxr" not in out:
        raise SystemExit("this ffmpeg build has no libsoxr; install a full build")
    return m.group(1) if m else "unknown"


def _ff(*args: str) -> None:
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd)}\n{r.stderr.strip()}")


# Bit-exact, metadata-free 16-bit PCM WAV: byte-identical output for identical input
_WAV_OUT = ["-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
            "-c:a", "pcm_s16le"]


def _resampler(rate: int) -> str:
    return f"aresample=resampler=soxr:precision=28:osr={rate}"


def op_resample(src: Path, dst: Path, rate: int, *, sr: int = 16000, channels: int = 1) -> dict:
    _ff("-i", str(src), "-ac", str(channels), "-af", _resampler(sr), *_WAV_OUT, str(dst))
    return {"sr": sr, "channels": channels, "resampler": "soxr", "precision": 28}


def op_opus(src: Path, dst: Path, rate: int, *, bitrate_kbps: float, vbr: str = "on",
            application: str = "voip", complexity: int = 10) -> dict:
    with tempfile.TemporaryDirectory() as td:
        enc = Path(td) / "enc.ogg"
        _ff("-i", str(src), "-c:a", "libopus", "-b:a", f"{bitrate_kbps:g}k", "-vbr", vbr,
            "-application", application, "-compression_level", str(complexity),
            "-map_metadata", "-1", "-fflags", "+bitexact", str(enc))
        _ff("-i", str(enc), "-af", _resampler(rate), *_WAV_OUT, str(dst))
    return {"codec": "opus", "bitrate_kbps": bitrate_kbps, "vbr": vbr,
            "application": application, "complexity": complexity, "decoded_sr": rate}


def op_g711(src: Path, dst: Path, rate: int, *, law: str = "mu") -> dict:
    codec = {"mu": "pcm_mulaw", "a": "pcm_alaw"}[law]
    with tempfile.TemporaryDirectory() as td:
        enc = Path(td) / "enc.wav"
        _ff("-i", str(src), "-af", _resampler(8000), "-c:a", codec,
            "-map_metadata", "-1", "-fflags", "+bitexact", str(enc))
        _ff("-i", str(enc), "-af", _resampler(rate), *_WAV_OUT, str(dst))
    return {"codec": "g711", "law": law, "narrowband_sr": 8000, "decoded_sr": rate}


OPS: dict[str, Callable[..., dict]] = {
    "resample": op_resample,
    "opus": op_opus,
    "g711": op_g711,
}


def _tag(op: str, params: dict) -> str:
    if op == "resample":
        return f"r{params.get('sr', 16000) // 1000}k"
    if op == "opus":
        return f"opus{params['bitrate_kbps']:g}k"
    if op == "g711":
        return f"g711{params.get('law', 'mu')}"
    return op


def _apply_one(rec: ClipRecord, op: str, params: dict, channel: str | None, data_root: Path,
               out_dir: Path, tool: str) -> ClipRecord:
    if channel and rec.channel:
        raise ValueError(f"{rec.clip_id} already has channel {rec.channel!r}; refusing to relabel")
    tag = channel or _tag(op, params)
    new_id = f"{rec.clip_id}~{tag}"
    dst = out_dir / tag / (re.sub(r"[^A-Za-z0-9._~-]", "_", new_id) + ".wav")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src = data_root / rec.path
    if rec.sample_rate_hz is None:
        measure(rec, data_root)

    actual = OPS[op](src, dst, rec.sample_rate_hz, **params)

    out = rec.derive(
        clip_id=new_id,
        path=dst.resolve().relative_to(data_root.resolve()).as_posix(),
        parent_clip_id=rec.clip_id,
        lineage=[*rec.lineage, {"op": op, "params": actual, "tool": f"ffmpeg {tool}"}],
    )
    if op in CHANNEL_OPS:
        out.channel_params = {**out.channel_params, **actual}
    if channel:
        out.channel = channel
    return measure(out, data_root)


def apply(records: Iterable[ClipRecord], op: str, params: dict[str, Any], *, data_root: Path,
          out_dir: Path, channel: str | None = None, jobs: int = 4) -> Iterator[ClipRecord]:
    """Apply one op to every record, in input order.

    Checks the op and ffmpeg before returning, so a missing tool fails before any output is opened.
    """
    if op not in OPS:
        raise SystemExit(f"unknown op {op!r}; known: {', '.join(OPS)}")
    tool = ffmpeg_version()
    fn = functools.partial(_apply_one, op=op, params=params, channel=channel,
                           data_root=data_root, out_dir=out_dir, tool=tool)

    def run() -> Iterator[ClipRecord]:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            yield from pool.map(fn, records)

    return run()
