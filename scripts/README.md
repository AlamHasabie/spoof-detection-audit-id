# spoofaudit pipeline

```
fetch ──► load ──► select ──► transform ──► transform ... ──► export
corpus    IR        IR         IR + audio                     manifest (published)
```

Every stage after `fetch` reads and writes the same **IR**: one `ClipRecord` per audio file, as
JSONL (`spoofaudit/ir.py`). Only `load` knows a corpus's layout; only `export` knows the published
schema. Everything in between works on any dataset.

| Stage | Dataset-specific? | Writes |
|---|---|---|
| `fetch` | yes, one adapter per corpus | `corpora/<dataset>/` (gitignored), `protocol/sources/<dataset>.lock.json` (committed) |
| `load` | yes | `work/ir/<dataset>.jsonl` |
| `select` | no | a filtered IR file |
| `transform` | no | new IR file + audio under `work/audio/<tag>/` |
| `export` | no | a manifest conforming to `schema/manifest.schema.json` |

The IR carries local file paths, the full transform lineage and dataset extras. `export` drops all
of that and validates every row, so the published manifest never names a local path.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e scripts
```

Install it editable (`-e`): the package finds the repo root from its own location.

Transforms need **ffmpeg with libopus and libsoxr** on `PATH`. The full Windows build has both:

```powershell
winget install --id Gyan.FFmpeg -e
```

Open a new terminal afterwards so `PATH` picks it up. The ffmpeg version is recorded in every
transformed record, because a different build can give different bytes.

## Example: news_tts to the four channel conditions

```powershell
.venv\Scripts\python -m spoofaudit fetch indsp_news_tts
.venv\Scripts\python -m spoofaudit load indsp_news_tts
.venv\Scripts\python -m spoofaudit select -i work/ir/indsp_news_tts.jsonl -o work/ir/mos.jsonl --list Orig_testset_MOS
```

The single shared resample, then each channel from its output:

```powershell
.venv\Scripts\python -m spoofaudit transform -i work/ir/mos.jsonl -o work/ir/mos.16k.jsonl resample --sr 16000
```

```powershell
.venv\Scripts\python -m spoofaudit transform -i work/ir/mos.16k.jsonl -o work/ir/mos.clean.jsonl --channel clean resample --sr 16000
```

```powershell
.venv\Scripts\python -m spoofaudit transform -i work/ir/mos.16k.jsonl -o work/ir/mos.opus_hi.jsonl --channel opus_hi opus --bitrate-kbps 32
```

```powershell
.venv\Scripts\python -m spoofaudit transform -i work/ir/mos.16k.jsonl -o work/ir/mos.opus_lo.jsonl --channel opus_lo opus --bitrate-kbps 12
```

```powershell
.venv\Scripts\python -m spoofaudit transform -i work/ir/mos.16k.jsonl -o work/ir/mos.g711.jsonl --channel g711 g711 --law mu
```

The bitrates above are examples. The protocol's values are not fixed yet; whatever they become,
each record's `channel_params` holds the exact ones used.

Export needs committed code, so the manifest's `pipeline_version` names a real commit:

```powershell
.venv\Scripts\python -m spoofaudit export -i work/ir/mos.opus_lo.jsonl -o protocol/manifests/mos.opus_lo.jsonl --protocol-version protocol-v0.1
```

## Generation

`generate` turns the transcripts of a bona fide IR file into spoofed clips, written at the
generator's native rate under `work/generated/`. Run the shared resample on them afterwards,
exactly as for bona fide audio.

Generators live in `spoofaudit/generation/`:

| Class | Given | Status |
|---|---|---|
| `PresetVoiceGenerator` | text + a voice the system already has (a preset, or a model's single trained speaker) | phase 1 |
| `ReferenceVoiceGenerator` | text + reference audio of a real speaker (zero-shot cloning, fine-tuning) | not implemented: needs recorded permission |

Each record gets `generator`, the exact `generator_version` (model revision and library versions),
`generator_voice_id` and `access_date`. `extra` notes the source clip it pairs with, which
dimensions the pair controls, the text the model actually received, and whether the sentence was
in the model's own training data.

Each generator runs in its own environment, because their dependencies conflict.

### everyvoice-indspeech

The news_tts speaker's voice, so its clips are speaker-matched to news_tts. Trained on the
120-minute list; the 40 MOS sentences were held out. Needs Python 3.10–3.12, torch 2.7.1 and
everyvoice below 0.5 (0.5 mis-converts the checkpoints). First run downloads about 1.2 GB of
checkpoints from Hugging Face, pinned to one revision.

```powershell
uv venv --python 3.12 .venv-everyvoice
```

```powershell
uv pip install --python .venv-everyvoice torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cpu
```

```powershell
uv pip install --python .venv-everyvoice -e "scripts[everyvoice]"
```

```powershell
.venv-everyvoice\Scripts\python -m spoofaudit generate everyvoice-indspeech -i work/ir/news_tts.mos.jsonl -o work/ir/mos.everyvoice.jsonl
```

## Transforms

| Op | Args | What it does |
|---|---|---|
| `resample` | `--sr`, `--channels` | soxr resample to 16-bit PCM WAV |
| `opus` | `--bitrate-kbps`, `--vbr`, `--application`, `--complexity` | libopus encode, decode back to the input rate |
| `g711` | `--law mu\|a` | down to 8 kHz, G.711 encode, decode back to the input rate |

`--channel NAME` labels the output with a channel condition and is refused on a clip that already
has one. Without it, the output is an intermediate (e.g. the shared 16 kHz resample). Output clip
IDs append a tag: `indsp_news_tts.SPK00_F_1469~opus_lo`.

## Adding a dataset

Write an adapter in `spoofaudit/datasets/` subclassing `Dataset`, with `fetch` (download into
`corpora/<name>/`, ideally via `fetch.GitHubSource` so the files are locked by hash) and `load`
(yield `ClipRecord`s with `path` relative to the repo root). Register it in
`spoofaudit/datasets/__init__.py`. Nothing downstream changes.
