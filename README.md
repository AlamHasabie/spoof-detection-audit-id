# spoof-detection-audit-id

What a person in Indonesia actually gets when they try to check whether a voice is synthetic.

This is an **audit, not a leaderboard**. It measures the defense stack as *encountered* — the tools a
citizen, a fact-checker or a fraud analyst can actually reach — against Indonesian synthetic speech
delivered through Indonesian channels. It does not train or fine-tune a detector.

## Status

Phase 1, in progress. Open-weight audio LLMs, run locally, against Indonesian TTS from preset
voices. **No results yet.** Nothing in this repository should be cited as a measurement until a
tagged protocol version and a measurement date exist.

## The gap being measured

| Line | Source |
|---|---|
| Generation capability | Published. Indonesian zero-shot clones at or above parity with genuine speech (X-Voice: Indonesian intelligibility MOS 4.60 against ground truth 4.40). |
| Achievable defense | Published. In-language fine-tuning takes Indonesian commercial-spoof EER from 59.5% to 0.07% (SEA-Spoof), at the cost of catastrophic forgetting on the source benchmark. |
| **Deployed defense** | **Measured here.** |

The distance from deployed to achievable is the policy ask. The distance from generation to deployed
is the harm surface.

## Defense layers

Ordered by accessibility, from what someone in Indonesia can reach today to what needs a GPU and a
research background.

1. Consumer web detectors and vendor classifiers
2. General AI assistants
3. **Open-weight audio LLMs** ← phase 1
4. Commercial detectors
5. Watermark detectors
6. **Research countermeasures** ← phase 1 reference
7. Human listeners

Layers 1, 2, 5 and 7 are where the published literature is empty. They are deferred here only
because phase 1 is scoped to what runs locally and needs no permission or third-party upload.

## Prior work, and what each leaves open

| Work | Venue | Leaves open |
|---|---|---|
| InaSAS / InaSpoof-v1 | APSIPA TSIP 2025, vol. 14, e203 | No audio LLMs, no commercial detectors, no consumer tools, no watermarking, no codec degradation. Does cover replay across four capture devices in two rooms. |
| SEA-Spoof | Interspeech 2026 (arXiv 2509.19865) | Clean audio only. Gated, non-commercial, no redistribution. |
| SEA-CF | IJCAI 2026, pp. 7111–7119 | Spoofs are neural codec resynthesis, not TTS — the original speaker is preserved, so there is no impersonation capability. No channel degradation. |
| RADAR Challenge 2026 | APSIPA (arXiv 2605.09568) | Indonesian not among its six languages. Supplies the media-transformation chain this audit reuses. |
| Speech DF Arena | IEEE OJSP 2026, vol. 7, pp. 73–81 | No Indonesian data. Paused since 14 April 2026. Supplies the protocol-files-in-git pattern this audit reuses. |

On the two headline Indonesian numbers: SSL-AASIST reaches 0.87% EER on InaSpoof-v1 while MoLEx
reaches 59.5% EER on Indonesian commercial spoofs in SEA-Spoof. The difference is in-domain versus
zero-shot evaluation plus attack mix, and both papers carry their own evidence for it. They agree
that commercial TTS is where detection fails. See `PROTOCOL.md` for why this audit reports per
generator and never pools.

## Design constraints

Three confounds that invalidate results if missed, and one that invalidates them silently:

- **Sample rate.** Current TTS emits at 22.05 kHz or above; the INDspeech corpora are 16 kHz. Every
  clip, bona fide and spoofed, in every condition, goes through one identical resample to 16 kHz
  mono before scoring. Skip this and you measure spectral rolloff, not synthesis.
- **Language–channel matching.** Bona fide and spoofed audio must share language *and* channel.
  MLAAD supplies synthetic audio only, with bona fide drawn from European languages, so anything
  trained or calibrated on it learns "Indonesian equals fake."
- **Corpus overlap.** SEA-Spoof draws its bona fide from Common Voice and GigaSpeech 2. Keep speaker
  IDs disjoint from anything used here.
- **Negative-class purity.** GigaSpeech 2 is YouTube-crawled and may itself contain TTS. It is not
  used as a negative anywhere in this audit.

## Layout

```
schema/      manifest and score JSON Schemas (the contract)
protocol/    frozen clip lists, transform parameters, candidate token sets — versioned by tag
  sources/   per-corpus lock files: pinned upstream commit and sha256 of every file fetched
scores/      per-clip scores, one file per system × condition
scripts/     fetch, load, transform and export pipeline (see scripts/README.md); scoring; metrics
docs/        protocol notes

corpora/     downloaded corpora — local only, gitignored
work/        intermediate records and transformed audio — local only, gitignored
```

## Licences

The code in this repository is MIT (see `LICENSE`).

**Data and derived artifacts are not MIT.** The source corpora are CC BY-NC-SA 4.0 and carry
additional terms; SEA-Spoof is gated and non-redistributable. See `NOTICE` for the split and the
attribution each corpus requires.

No audio is published here, ever — neither corpus audio nor generated audio. Protocol files, per-clip
scores, code and analysis only. That single policy satisfies both the INDspeech terms and the
SEA-Spoof terms.

## Citing the corpora

INDspeech corpora are CC BY-NC-SA 4.0 and require citation:

```bibtex
@inproceedings{sakti-tcast-2008,
  title     = {Development of {I}ndonesian Large Vocabulary Continuous Speech Recognition System
               within {A-STAR} Project},
  author    = {Sakti, Sakriani and Kelana, Eka and Riza, Hammam and Sakai, Shinsuke and
               Markov, Konstantin and Nakamura, Satoshi},
  booktitle = {Proc. IJCNLP Workshop on Technologies and Corpora for Asia-Pacific Speech
               Translation (TCAST)},
  year      = {2008},
  pages     = {19--24},
  address   = {Hyderabad, India}
}

@inproceedings{sakti-icslp-2004,
  title     = {Indonesian Speech Recognition for Hearing and Speaking Impaired People},
  author    = {Sakti, Sakriani and Hutagaol, Paulus and Arman, Arry Akhmad and Nakamura, Satoshi},
  booktitle = {Proc. International Conference on Spoken Language Processing (INTERSPEECH - ICSLP)},
  year      = {2004},
  pages     = {1037--1040},
  address   = {Jeju Island, Korea}
}

@article{sakti-s2st-csl-2013,
  title     = {{A-STAR}: Toward Translating Asian Spoken Languages},
  author    = {Sakti, Sakriani and Paul, Michael and Finch, Andrew and Sakai, Shinsuke and others},
  journal   = {Computer Speech and Language, Special Issue on Speech-to-Speech Translation},
  volume    = {27},
  number    = {2},
  pages     = {509--527},
  year      = {2013},
  publisher = {Elsevier}
}
```
