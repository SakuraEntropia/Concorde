# Music Rule Compiler v0.1 test results

[Reproduction instructions](README.md) · [Sample index](examples/README.md) · [Test source](compiler.test.mjs)

**Run on 2026-12-18 with Node.js 24.24.0 on Windows.** The compiler checks passed. A repeat run from freshly extracted archives reproduced all 21 JSON files in [examples/run](examples/run/) byte for byte. The four archive checksums matched the dataset manifest.

## Verification summary

| Check | Result | What it tests |
| --- | ---: | --- |
| Automated tests | 13 passed, 0 failed, 0 skipped | Anchors, timing, voice movement, input isolation and patch validation |
| Dataset integrity | 19,004 unique clip hashes | Source identity, partition consistency and clip validity |
| Candidate replay | 19,004 identical rule reports | Replacing the hidden target with its serialized event list preserves diagnostics |
| Delayed transposition | 4,513 of 4,513 | The answer begins one quarter note later and seven semitones lower |
| Interval inversion | 4,513 of 4,513 | The second interval reverses direction while the first pitch stays fixed |
| Deliberate lock conflict | 2,592 of 2,592 blocked | Incompatible pitch locks return no edits |

The checks measure deterministic behavior. The examples use recorded parts or derived exercises. No model generated music, no LoRA training ran, and no listening study took place. Times in the following results use quarter notes (QN) from zero.

## Observations from the V1.0 corpus

[Summary](examples/run/summary.json) · [controlled experiments](examples/run/experiment.json) · [source archive hashes, credits and licenses](../datasets/symbolic-music-dataset-v1/README.md)

The supplied dataset checker found 2,079 source records, 2,091,884 source notes and 19,004 unique clip hashes from 1,660 sources. We scanned every train (15,367), validation (1,866) and test (1,771) clip. The 2,644,543 event rows include repeated material across short and long windows and notes clipped at boundaries. These are descriptive counts across splits. They cannot establish generalization or listening quality.

| Task | Clips | Measured features | Actual generation and review packets |
| --- | ---: | --- | --- |
| Melody to keys | 11,806 | 357,475 lead attacks, 1,045,279 keys attacks, 10,213 clips with a single key label | [Generate](examples/run/piano.generate.json) · [Review](examples/run/piano.review.json) |
| Band infill | 536 | Bass near a kick measurable in 508 clips. [Example](examples/run/band.features.json) has 66.67% of bass attacks within 1/16 QN of a kick | [Generate](examples/run/band.generate.json) · [Review](examples/run/band.review.json) |
| Drum groove | 6,015 | 757,035 attacks, pooled density 5.109 attacks/QN, [per-key counts and velocity statistics](examples/run/groove.features.json) | [Generate](examples/run/groove.generate.json) · [Review](examples/run/groove.review.json) |
| Drum fill | 647 | 12,426 attacks, pooled density 3.374 attacks/QN, [variable-length example](examples/run/fill.features.json) | [Generate](examples/run/fill.generate.json) · [Review](examples/run/fill.review.json) |

### What can be reliably extracted?

- All 11,806 lead clips have a first highest attack. Of these, 4,662 are strictly non-overlapping, 7,024 have overlaps but ordered attacks and 120 have simultaneous attacks. The compiler returns interval and contour sequences for the first two groups only. Attack order does not prove single-voice identity.
- The 102,811 chord segments consist of 102,810 recognized chord symbols and one no-chord label. The labels come from the corpus. Of 1,045,279 eligible keyboard attacks, 977,014 (93.47%) match their labeled chord's pitch classes. Passing tones, alignments and ornamentation can all affect this measure.
- In 36 band clips both guitar and bass form non-overlapping lines with at least one joint span. [Example S018](examples/run/observed-pair.json) records transitions. Neither an independent voice identity nor deliberate counterpoint can be inferred from a polyphonic keyboard track. No lead/keys pair met this strict filter.
- Boundary normalization adjusted 48 ends by at most 0.0000025 QN due to independent rounding. Incoming ties contribute occupancy without extra attacks. Chord intervals and note intervals are half-open.

### Which rules fired?

| Check on 11,806 melody/keys windows | Pass | Flagged | Unknown |
| --- | ---: | ---: | ---: |
| TEX-001 · keyboard stays at least one semitone below the lowest sounding lead pitch | 3,714 | 8,040 | 52 |
| HAR-001 · optional chord membership for keyboard attacks exactly at labeled segment starts | 7,898 | 3,130 | 778 |

These are **configurable musical preferences**, with TEX-001 enabled as a soft example by default. For TEX-001 the 52 unknowns had no joint span. For HAR-001 the 778 unknowns had no eligible attack. A global pass in the summary means no hard failure, unresolved hard condition or failed preference. Read each check to distinguish an unknown soft preference from a passed one.

The keyboard matched or exceeded the lead somewhere in 68.10% of windows. Of 92,679 flagged keyboard events, 25,371 reached their worst gap after their onset. Examining only simultaneous attacks would miss these relationships. Intentional doubling is a plausible choice. Do not train a blanket correction based on this flag.

The compiler produced a local pitch request in 7,934 clips. The other 106 flagged clips only offered tied targets. The offline trial lowered the first editable note by the fewest octaves needed to meet the target, skipping unavailable or colliding pitches. In 4,059 clips this removed one flag. In 465 of those, this also cleared the entire clip. The original performance was preserved. This experiment does not measure LLM repair quality.

### Read one packet

In validation clip **P565@1026.33333+64**, the lead has 14 events but only 13 attacks. The highest attack is MIDI 82 at 1.5 QN. The generation request exposes the lead, tempo, length and control policy. It excludes keyboard targets, bridge notes, annotated harmony, energy proxy and any hash of hidden notes. With the chord-entry profile, the supplied changes are C♯ major, F♯ major, E major.

The recorded keyboard candidate sustains B4 (71) from QN 12 to 15.2520825. At 13.5 QN the lead falls to B♭4 (70). The requested gap is at least 1 semitone and the observed gap is −1. This is the actual focus of the review message.

```json
{
  "id": "keys-30",
  "atQN": 13.5,
  "pitch": 71,
  "leadId": "lead-11",
  "leadPitch": 70,
  "actualGap": -1,
  "maxPitch": 69
}
```

The local edit restricts the model to one pitch field with a previous value and snapshot hash. The conditioned variant also lists pitch classes 4, 8 and 11. The deterministic baseline moves 71 to 59, keeping the same pitch class, onset, duration, velocity and all other notes. Rechecking the default profile returns pass. The packet contains a proposed edit domain, **not a model response**. No data was sent to a language model.

### Controlled exercises on real sources

For 4,513 strictly monophonic leads with two eligible attacks, the exercise generated a lower skeleton delayed by one QN. It checked 4,513 exact transpositions down seven semitones and 4,513 inversions around the first answer pitch. On the 2,592 non-unison openings, locking the transposed second pitch contradicted inversion. All 2,592 returned conflicts and empty patches. [Example](examples/run/derived-motif.json) uses real pitches 72 and 74 with derived answers 65, 67 and 65, 63. These synthetic relations are absent from the original labels.

All 19,004 recorded target sequences were round-tripped through the candidate reader with identical rule reports. [The peak fixture](examples/peak.json) separately tests the product's moving 1 → 3 semitone exception. [Its two results](examples/run/peak-results.json) differ only at lower beats 5, 7 and 8 and preserve the velocity lock.
