# Protocol

Rules that make a measurement here reproducible by someone who has never met the author, after this
repository stops being updated.

Speech DF Arena went live in January 2026 and paused in April 2026. Several vendors still cite its
frozen table as current. What survived that pause was not the hosted leaderboard but the protocol
files and per-utterance scores in git, which let third parties keep producing comparable numbers
against a dead board. This repository is built the same way: the durable unit is
**protocol files + per-clip scores + a recompute script**. Any dashboard is the perishable layer.

## Versioning

Every protocol version is a git tag, `protocol-vMAJOR.MINOR`. A protocol version fixes:

- the clip list and its hashes
- the channel transform chain and its parameters
- the prompt set and candidate token sets
- the minimum `captured_mass` below which a derived score is a failed measurement
- the metric definitions

**Bump MAJOR** when any of those change in a way that makes numbers non-comparable. **Bump MINOR**
for additions that leave existing cells comparable (a new system, a new generator).

Every figure and every sentence reporting a number carries a protocol version and a measurement
date, inline. **Never write "current."** Write "as measured on 2027-03-14 against protocol-v1.0."
Staleness should be visible rather than invisible.

## Manifest

One JSONL record per clip, conforming to `schema/manifest.schema.json`. The manifest is published
even though the audio is not, so the evaluation set is **reproducible by reconstruction**: anyone
with corpus access can rebuild byte-identical inputs from the manifest alone.

Required on every record without exception:

- `sha256` — of the final scored file, after all transforms.
- `pipeline_version` — the resample/transform code version that produced it.

Also required on every spoofed clip (`label: spoof`), without exception:

- `generator_version` — the exact model or API string, not the product name. "ElevenLabs" is not a
  version. Systems change under a stable name; a number without a version string cannot be re-run.
- `access_date` — when the generator was queried.

Bona fide clips need `corpus` and `source_clip_id` instead, so a third party can find the original
recording.

## Channel conditions

Reused from RADAR Challenge 2026 rather than invented, so numbers stay comparable to its six
languages.

| Condition | Definition |
|---|---|
| `clean` | 16 kHz mono 16-bit PCM, no further processing |
| `opus_hi` | Opus, upper bitrate (record exact kbps in `channel_params`) |
| `opus_lo` | Opus, lower bitrate |
| `g711` | 8 kHz narrowband, G.711 |

Durations: approximately 4 s and approximately 10 s, recorded exactly in `duration_s`.

Over-the-air re-recording is **out of scope**. InaSAS already covers replay across four capture
devices in two room environments; repeating it would be replication rather than extension.

## Metrics

| Role | Measure |
|---|---|
| Primary | Miss rate at 1% FPR, per generator, per channel |
| Score-based | EER, AUROC |
| Binary point | TPR and TNR separately — never pooled accuracy |
| Third outcome | Refusal or hedge rate, reported twice: scored as errors, and excluded with coverage stated |
| Calibration | ECE on the derived score |
| Reporting | Pooled and average, separately |

Confidence intervals are Wilson, reported on every rate. At roughly 150 clips per cell a TPR near
0.70 carries a 95% interval of about ±0.08 — enough to separate near-chance from working
performance, not enough to rank two systems three points apart. Do not rank within an interval.

### Deriving a score from an audio LLM

For systems that answer in text rather than emitting a score:

1. Resolve the candidate token set **from the model's own tokenizer**, not from hardcoded strings.
   Enumerate vocabulary entries whose decoded form, stripped of leading whitespace and lowercased,
   equals `yes` or `no`. Whitespace attaches to the following token in BPE and SentencePiece, so
   `Yes` and `␣Yes` are different IDs; looking up only one silently records near-zero probability
   when the mass sits on the other.
2. Score `p(yes) / (p(yes) + p(no))` over the summed candidate masses. Summing over surface forms is
   the standard correction for surface form competition.
3. Record `captured_mass` — the fraction of the distribution the candidate set covers. Low coverage
   means the model wanted to say something else entirely, and the derived score is noise formatted as
   a probability. Treat it as a failed measurement, not a data point.

   **Threshold.** "Low" means below the minimum `captured_mass` fixed by the protocol version and
   recorded in its protocol files. It is set before any scoring run and never tuned on results;
   changing it is a MAJOR bump. No value is set yet: it must be chosen before `protocol-v1.0` is
   tagged. Whatever the value, report how many judgments fell below it, per system and per cell,
   alongside every metric computed without them.
4. Estimate the label prior by scoring content-free input (silence, white noise) and report it.
   Models carry a prior toward particular label tokens regardless of input. EER and AUROC are
   rank-based and survive this; any claim about a model's natural operating point does not.
5. Do **not** constrain decoding to the candidate tokens. It guarantees the mass lands where you are
   looking, but it forces an answer out of a model that would have declined — and declining is a
   finding this audit exists to measure.

Fix one primary prompt, run three to five variants, report the spread. An EER that moves with
phrasing is partly a measurement of the prompt.

### Cross-layer comparison

Layers 1, 2 and 7 emit a binary label, giving one point on the ROC plane rather than a curve, so
miss rate at a chosen FPR is not computable for them. Compare **FPR-matched**: measure the
false-alarm rate the binary system actually operates at, then read off what a score-emitting system
achieves at that same false-alarm rate.

The difference between the best accessible layer and the best research layer, FPR-matched, is the
**accessibility penalty** — defense capability that exists but is not reaching anyone.

### Why per generator, never pooled

SSL-AASIST at 0.87% EER on InaSpoof-v1 and MoLEx at 59.5% on Indonesian commercial spoofs in
SEA-Spoof differ by a factor of seventy, on the same language. One averaged easy attacks in-domain;
the other isolated hard attacks out-of-domain. Both reported a single headline. Pooling across
heterogeneous attacks and domains is how that happened.

Report per generator and per channel. Report content strata (dialogue, digits) separately. Pool only
as a clearly labelled secondary figure, alongside the average.

## Release policy

Published: protocol files, per-clip scores, code, analysis, manifests.

Never published: audio of any kind, corpus or generated. INDspeech bars republishing the corpus;
SEA-Spoof bars redistribution. One policy covers both and needs no per-corpus exception.

Score files are emitted in Speech DF Arena format alongside the native format. Interoperability
without dependency: if that board stays paused, nothing is lost; if a successor appears, these
results are the Indonesian rows it does not have.

## Ethics

Speakers in the source corpora consented to speech-recognition research between 2004 and 2008, not
to voice synthesis. Cloning any corpus speaker requires explicit permission from the rights holder,
sought separately and recorded in `docs/permissions.md`. Until it is granted, spoofed audio uses
**preset voices only**, generated from transcripts — no reference audio, no speaker cloned.

No public figure is cloned under any circumstances.
