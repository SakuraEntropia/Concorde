# LLM packet examples

These are the exact JSON files emitted by the offline [Music Rule Compiler](../README.md). The four examples below come from the validation split of [Symbolic Music Dataset V1.0](../../datasets/symbolic-music-dataset-v1/README.md). No external model received the data. The recorded target stands in for a candidate during review.

## Choose a task

| Task and clip ID | Full analysis | Input to the LLM | Feedback to the LLM |
| --- | --- | --- | --- |
| Piano accompaniment · `P565@1026.33333+64` | [Features](run/piano.features.json) | [Lead only](run/piano.generate.json) | [Pitch repair](run/piano.review.json) |
| Same clip with [harmony policy](harmony.json) | [Same reference](run/piano.features.json) | [Lead and supplied changes](run/piano.conditioned.generate.json) | [Repair with chord tones](run/piano.conditioned.review.json) |
| Band infill · `S008@0+64` | [Features](run/band.features.json) | [Keys and guitar → bass and drums](run/band.generate.json) | [Review](run/band.review.json) |
| Drum groove · `G0041@0+64` | [Features](run/groove.features.json) | [Style, tempo and length](run/groove.generate.json) | [Review](run/groove.review.json) |
| Drum fill · `G0036@0+19.00833` | [Features](run/fill.features.json) | [Variable length](run/fill.generate.json) | [Review](run/fill.review.json) |

Full analysis files contain information from the reference score. Keep them out of blind prompts. The generation request exposes only the permitted inputs. The drum requests have an empty `visible` object because the task supplies no note sequence.

## Follow a repair

The default [piano review](run/piano.review.json) asks for a change to `keys-30`. A melody note drops to MIDI 70 while the keyboard sustains 71. The clearance preference gives the keyboard an upper limit of 69. The [chord-conditioned review](run/piano.conditioned.review.json) adds the E major pitch classes 4, 8 and 11.

A deterministic octave shift produced the [example patch](run/piano.patch.json). It changes 71 to 59 and carries the revision from the default review. The [second review](run/piano.after.json) passes. Applying that patch to a different revision or policy will be rejected.

```sh
node compiler/cli.mjs review P565@1026.33333+64
node compiler/cli.mjs review P565@1026.33333+64 --patch compiler/examples/run/piano.patch.json
```

Run these commands from the repository root after [extracting the dataset](../README.md).

## Other evidence

- [Observed guitar and bass](run/observed-pair.json) records the actual simultaneous pitches and voice motion in training clip `S018@1408+64`.
- [Derived motif](run/derived-motif.json) uses two real melody attacks. The answer and conflicting lock are synthetic.
- [Peak input](peak.json) and [before/after results](run/peak-results.json) exercise an authored two-voice relationship without a dataset.
- [Corpus summary](run/summary.json) and [experiment counts](run/experiment.json) support the [test report](../RESULTS.md).
