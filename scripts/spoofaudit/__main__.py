"""Command line: python -m spoofaudit <fetch|load|select|transform|export> ...

Every command after fetch reads and/or writes ClipRecord JSONL (see ir.py).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import datasets, transforms
from .export import export
from .ir import read_jsonl, write_jsonl

REPO = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="spoofaudit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=REPO,
                    help="data root; IR paths are relative to it (default: the repo root)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fetch", help="download and unpack a corpus into corpora/<dataset>")
    p.add_argument("dataset", choices=sorted(datasets.REGISTRY))
    p.add_argument("--update-lock", action="store_true",
                   help="rewrite protocol/sources/<dataset>.lock.json instead of verifying against it")

    p = sub.add_parser("load", help="scan a fetched corpus and write its IR")
    p.add_argument("dataset", choices=sorted(datasets.REGISTRY))
    p.add_argument("-o", "--out", type=Path, help="default: work/ir/<dataset>.jsonl")

    p = sub.add_parser("select", help="filter an IR file")
    p.add_argument("-i", "--in", dest="inp", type=Path, required=True)
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--list", action="append", default=[],
                   help="keep clips on this official list (extra.lists); repeatable, any match")
    p.add_argument("--min-duration", type=float)
    p.add_argument("--max-duration", type=float)
    p.add_argument("--limit", type=int, help="keep the first N after filtering")

    p = sub.add_parser("generate", help="synthesize one spoofed clip per record, from its transcript")
    p.add_argument("generator", help="generator name, e.g. everyvoice-indspeech")
    p.add_argument("-i", "--in", dest="inp", type=Path, required=True,
                   help="bona fide IR whose transcripts drive generation")
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--voice", help="voice id (default: the generator's first voice)")
    p.add_argument("--audio-dir", type=Path, default=Path("work/generated"),
                   help="where generated audio goes, relative to --root (default: work/generated)")

    p = sub.add_parser("transform", help="apply one op to every clip in an IR file")
    p.add_argument("-i", "--in", dest="inp", type=Path, required=True)
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--channel", help="label outputs with this channel condition (clean, opus_hi, ...)")
    p.add_argument("--audio-dir", type=Path, default=Path("work/audio"),
                   help="where output audio goes, relative to --root (default: work/audio)")
    p.add_argument("--jobs", type=int, default=4)
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("resample")
    o.add_argument("--sr", type=int, default=16000)
    o.add_argument("--channels", type=int, default=1)
    o = ops.add_parser("opus")
    o.add_argument("--bitrate-kbps", type=float, required=True)
    o.add_argument("--vbr", choices=["on", "off", "constrained"], default="on")
    o.add_argument("--application", choices=["voip", "audio", "lowdelay"], default="voip")
    o.add_argument("--complexity", type=int, default=10)
    o = ops.add_parser("g711")
    o.add_argument("--law", choices=["mu", "a"], default="mu")

    p = sub.add_parser("export", help="write the published manifest, validated against the schema")
    p.add_argument("-i", "--in", dest="inp", type=Path, required=True)
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--protocol-version", help="e.g. protocol-v0.1")
    p.add_argument("--allow-dirty", action="store_true",
                   help="allow exporting with uncommitted changes under scripts/")

    a = ap.parse_args(argv)
    root = a.root.resolve()

    if a.cmd == "fetch":
        datasets.get(a.dataset).fetch(root, update_lock=a.update_lock)

    elif a.cmd == "load":
        out = a.out or root / "work" / "ir" / f"{a.dataset}.jsonl"
        n = write_jsonl(out, datasets.get(a.dataset).load(root))
        print(f"wrote {n} records to {out}")

    elif a.cmd == "select":
        def keep(r):
            if a.list and not set(a.list) & set(r.extra.get("lists", [])):
                return False
            if a.min_duration is not None and r.duration_s < a.min_duration:
                return False
            if a.max_duration is not None and r.duration_s > a.max_duration:
                return False
            return True
        recs = [r for r in read_jsonl(a.inp) if keep(r)]
        if a.limit is not None:
            recs = recs[: a.limit]
        print(f"kept {write_jsonl(a.out, recs)} records in {a.out}")

    elif a.cmd == "generate":
        from . import generation

        gen = generation.get(a.generator)
        voice = a.voice or gen.voices()[0]
        recs = generation.generate(read_jsonl(a.inp), gen, voice, data_root=root,
                                   out_dir=root / a.audio_dir)
        print(f"wrote {write_jsonl(a.out, recs)} records to {a.out}")

    elif a.cmd == "transform":
        params = {k: v for k, v in vars(a).items()
                  if k in {"sr", "channels", "bitrate_kbps", "vbr", "application", "complexity", "law"}}
        recs = transforms.apply(read_jsonl(a.inp), a.op, params, data_root=root,
                                out_dir=root / a.audio_dir, channel=a.channel, jobs=a.jobs)
        print(f"wrote {write_jsonl(a.out, recs)} records to {a.out}")

    elif a.cmd == "export":
        n = export(read_jsonl(a.inp), a.out, a.protocol_version, allow_dirty=a.allow_dirty)
        print(f"wrote {n} manifest records to {a.out}")


if __name__ == "__main__":
    sys.exit(main())
