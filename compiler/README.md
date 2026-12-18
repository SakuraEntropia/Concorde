# Music Rule Compiler v0.1

[Results](RESULTS.md) · [LLM packets](examples/README.md) · [Architecture proposal](../music-rule-compiler.md)

This offline prototype works on two kinds of input. A **pair score** gives exact notes and explicit musical relationships. A **dataset clip** supplies events for analysis, a generation request or candidate review. Both paths use zero-based time in quarter notes (QN).

Use Node.js 24 and run commands from the Concorde root. The compiler uses only built-in modules.

## Run without the dataset

```sh
node --test compiler/compiler.test.mjs
node compiler/cli.mjs pair compiler/examples/peak.json
```

The second command reads [a two-voice score](examples/peak.json) and proposes a change to L5 from MIDI 64 to 71. To see how the exception follows the melody, compare the first and rebound outputs in [peak-results.json](examples/run/peak-results.json).

## Reproduce the dataset results

First check the [archive manifest and credits](../datasets/symbolic-music-dataset-v1/README.md). Extract 01, 02 and 03 into the same directory. Archive 04 is only needed to rebuild the source corpus. Keep the original archives intact. The following commands assume a fresh setup.

### Windows PowerShell

```powershell
$dir = 'datasets/symbolic-music-dataset-v1'
New-Item -ItemType Directory -Force .concorde-local | Out-Null
foreach ($zip in Get-ChildItem "$dir/*.zip") {
  $sha = (Get-FileHash $zip.FullName).Hash
  if (!(Select-String -SimpleMatch "$sha  $($zip.Name)" -Path "$dir/README.md")) { throw 'Hash mismatch' }
  if ($zip.Name -match '^0[123]') {
    tar -xf $zip.FullName -C .concorde-local
    if ($LASTEXITCODE) { throw 'Extraction failed' }
  }
}
```

### macOS or Linux

```sh
mkdir -p .concorde-local
for zip in datasets/symbolic-music-dataset-v1/0[123]-*.zip; do
  unzip -q "$zip" -d .concorde-local || exit 1
done
```

### Check, scan and run the experiments

```sh
node .concorde-local/Symbolic-Music-Dataset-V1.0/scripts/check.cjs
node compiler/cli.mjs scan
node compiler/experiment.mjs
```

The scan writes one record per clip to `.concorde-local/run/features.jsonl` and a compact summary to `.concorde-local/run/summary.json`. The experiment writes the remaining snapshots to the same local directory. Compare these with the published [run files](examples/run/). The full event-level output and extracted corpus are excluded from Git.

For a different extraction path use `node compiler/cli.mjs scan --data PATH --out DIR` and `node compiler/experiment.mjs PATH DIR`. PATH must contain the train, validation and test directories.

## Inspect one clip

```sh
node compiler/cli.mjs features P565@1026.33333+64
node compiler/cli.mjs generate P565@1026.33333+64
node compiler/cli.mjs review P565@1026.33333+64
node compiler/cli.mjs generate P565@1026.33333+64 --policy compiler/examples/harmony.json
node compiler/cli.mjs review P565@1026.33333+64 --patch compiler/examples/run/piano.patch.json
```

| Command | Input and output |
| --- | --- |
| `features ID` | Full analysis for inspection. Includes reference information that must stay outside a blind generation prompt. |
| `generate ID` | Model request with only the allowed roles, task, timing and controls. |
| `review ID` | Use the recorded target as a candidate. Return observations, check results and an edit request when a local pitch change is available. |
| `review ID --candidate FILE` | Substitute an external candidate for the recorded target. Supply a JSON object keyed by the requested output roles. |
| `review ID --patch FILE` | Replay a proposed pitch change against the same candidate, policy and revision. Recompute the rule report. |
| `pair FILE` | Check two monophonic voices and compile explicit relationships into a pitch patch. |

Use `--save FILE` to write the JSON output. To replay an external patch include both `--candidate` and `--patch`. The source score stays unchanged.

## Event format and controls

Each event is a six-element tuple. For example, `["keys-30", 12, 3.2520825, 71, 88, 0]` means a MIDI B4 starting at 12 QN with velocity 88 and no ties.

| Position | Field | Interpretation |
| ---: | --- | --- |
| 0 | id | Unique event identity within the score |
| 1–2 | start, duration | Local QN, positive duration, end excluded |
| 3 | pitch or drum key | MIDI 0–127 |
| 4 | velocity | Integer 1–127 |
| 5 | tie bits | 1 for carry-in, 2 for carry-out, 3 for both |

One QN is 1,200,000 internal ticks. The importer divides dataset time units by four. Grid phase counts bin attacks to the nearest sixteenth within each QN. Incoming ties count as occupancy without a new attack.

### Clip policies

The compiler checks event validity and required output attacks. Melody to keys also enables a soft clearance preference. A JSON policy replaces the optional preferences. Use `hard` or `soft` for severity. See [harmony.json](examples/harmony.json).

| Policy | Required settings besides severity | Evaluation |
| --- | --- | --- |
| `clearance` | `min` in semitones | Compare the lowest sounding lead and highest keyboard note throughout each overlap. |
| `chordEntry` | Supplied labels from a melody-to-keys clip | Test attacks exactly at segment starts against chord pitch classes. |
| `range` | Pitched output `role`, `min`, `max` | Inclusive MIDI pitch bounds. |
| `density` | Output `role`, `min`, `max` | Count attacks per QN over the clip. |

A hard failure blocks acceptance. A hard unknown requires more evidence. A failed soft preference yields an advisory. Inspect individual check statuses for unknown soft preferences. Automatic patch replay supports one pitch field at a time.

### Two-voice programs

Supply `lengthQN`, `upper` and `lower`. The lower part provides the timing. Locks name the lower event ID, field and value.

- `motif` takes `kind`, `count`, `delayQN` and optional `keepDuration`. Use `transpose` with `shift`, or `invert` with `first`.
- `forbid` accepts an array containing `fifth`, `octave` or `crossing`. The first two check parallel perfect intervals.
- `exception.anchor` supports `firstHighest`, `event` with an ID, or `beat` with `atQN`. The lower voice must sound one semitone below the upper voice once, then descend two semitones after `afterQN` while the upper pitch holds. Recompile from the underlying lower base when the melody changes.

## Code map and boundaries

[score.mjs](score.mjs) normalizes events. [features.mjs](features.mjs) extracts measurements. [rules.mjs](rules.mjs) builds packets and validates patches. [pair.mjs](pair.mjs) compiles two-voice relationships. [corpus.mjs](corpus.mjs) streams the dataset. [experiment.mjs](experiment.mjs) produces the controlled examples.

The prototype has no model endpoint, LoRA training, automatic voice separation, general free-counterpoint search, audio transcription or native playback. It cannot infer creative intent from unusual notes.
