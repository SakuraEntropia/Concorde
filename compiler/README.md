# Music Rule Compiler v0.1

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
[Results](RESULTS.md) · [LLM packets](examples/README.md) · [Architecture proposal](../music-rule-compiler.md)

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
This offline prototype works on two kinds of input. A **pair score** gives exact notes and explicit musical relationships. A **dataset clip** supplies events for analysis, a generation request or candidate review. Both paths use zero-based time in quarter notes (QN).

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
Use Node.js 24 and run commands from the Concorde root. The compiler uses only built-in modules.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
## Run without the dataset

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```sh

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node --test compiler/compiler.test.mjs

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs pair compiler/examples/peak.json

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
The second command reads [a two-voice score](examples/peak.json) and proposes a change to L5 from MIDI 64 to 71. To see how the exception follows the melody, compare the first and rebound outputs in [peak-results.json](examples/run/peak-results.json).

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
## Reproduce the dataset results

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
First check the [archive manifest and credits](../datasets/symbolic-music-dataset-v1/README.md). Extract 01, 02 and 03 into the same directory. Archive 04 is only needed to rebuild the source corpus. Keep the original archives intact. The following commands assume a fresh setup.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
### Windows PowerShell

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```powershell

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
$dir = 'datasets/symbolic-music-dataset-v1'

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
New-Item -ItemType Directory -Force .concorde-local | Out-Null

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
foreach ($zip in Get-ChildItem "$dir/*.zip") {

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
  $sha = (Get-FileHash $zip.FullName).Hash

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
  if (!(Select-String -SimpleMatch "$sha  $($zip.Name)" -Path "$dir/README.md")) { throw 'Hash mismatch' }

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
  if ($zip.Name -match '^0[123]') {

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
    tar -xf $zip.FullName -C .concorde-local

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
    if ($LASTEXITCODE) { throw 'Extraction failed' }

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
  }

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
}

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
### macOS or Linux

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```sh

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
mkdir -p .concorde-local

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
for zip in datasets/symbolic-music-dataset-v1/0[123]-*.zip; do

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
  unzip -q "$zip" -d .concorde-local || exit 1

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
done

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
### Check, scan and run the experiments

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```sh

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node .concorde-local/Symbolic-Music-Dataset-V1.0/scripts/check.cjs

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs scan

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/experiment.mjs

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
The scan writes one record per clip to `.concorde-local/run/features.jsonl` and a compact summary to `.concorde-local/run/summary.json`. The experiment writes the remaining snapshots to the same local directory. Compare these with the published [run files](examples/run/). The full event-level output and extracted corpus are excluded from Git.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
For a different extraction path use `node compiler/cli.mjs scan --data PATH --out DIR` and `node compiler/experiment.mjs PATH DIR`. PATH must contain the train, validation and test directories.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
## Inspect one clip

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```sh

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs features P565@1026.33333+64

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs generate P565@1026.33333+64

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs review P565@1026.33333+64

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs generate P565@1026.33333+64 --policy compiler/examples/harmony.json

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
node compiler/cli.mjs review P565@1026.33333+64 --patch compiler/examples/run/piano.patch.json

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
```

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| Command | Input and output |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| --- | --- |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `features ID` | Full analysis for inspection. Includes reference information that must stay outside a blind generation prompt. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `generate ID` | Model request with only the allowed roles, task, timing and controls. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `review ID` | Use the recorded target as a candidate. Return observations, check results and an edit request when a local pitch change is available. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `review ID --candidate FILE` | Substitute an external candidate for the recorded target. Supply a JSON object keyed by the requested output roles. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `review ID --patch FILE` | Replay a proposed pitch change against the same candidate, policy and revision. Recompute the rule report. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `pair FILE` | Check two monophonic voices and compile explicit relationships into a pitch patch. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
Use `--save FILE` to write the JSON output. To replay an external patch include both `--candidate` and `--patch`. The source score stays unchanged.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
## Event format and controls

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
Each event is a six-element tuple. For example, `["keys-30", 12, 3.2520825, 71, 88, 0]` means a MIDI B4 starting at 12 QN with velocity 88 and no ties.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| Position | Field | Interpretation |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| ---: | --- | --- |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| 0 | id | Unique event identity within the score |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| 1–2 | start, duration | Local QN, positive duration, end excluded |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| 3 | pitch or drum key | MIDI 0–127 |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| 4 | velocity | Integer 1–127 |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| 5 | tie bits | 1 for carry-in, 2 for carry-out, 3 for both |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
One QN is 1,200,000 internal ticks. The importer divides dataset time units by four. Grid phase counts bin attacks to the nearest sixteenth within each QN. Incoming ties count as occupancy without a new attack.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
### Clip policies

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
The compiler checks event validity and required output attacks. Melody to keys also enables a soft clearance preference. A JSON policy replaces the optional preferences. Use `hard` or `soft` for severity. See [harmony.json](examples/harmony.json).

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| Policy | Required settings besides severity | Evaluation |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| --- | --- | --- |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `clearance` | `min` in semitones | Compare the lowest sounding lead and highest keyboard note throughout each overlap. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `chordEntry` | Supplied labels from a melody-to-keys clip | Test attacks exactly at segment starts against chord pitch classes. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `range` | Pitched output `role`, `min`, `max` | Inclusive MIDI pitch bounds. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
| `density` | Output `role`, `min`, `max` | Count attacks per QN over the clip. |

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
A hard failure blocks acceptance. A hard unknown requires more evidence. A failed soft preference yields an advisory. Inspect individual check statuses for unknown soft preferences. Automatic patch replay supports one pitch field at a time.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
### Two-voice programs

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
Supply `lengthQN`, `upper` and `lower`. The lower part provides the timing. Locks name the lower event ID, field and value.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
- `motif` takes `kind`, `count`, `delayQN` and optional `keepDuration`. Use `transpose` with `shift`, or `invert` with `first`.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
- `forbid` accepts an array containing `fifth`, `octave` or `crossing`. The first two check parallel perfect intervals.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
- `exception.anchor` supports `firstHighest`, `event` with an ID, or `beat` with `atQN`. The lower voice must sound one semitone below the upper voice once, then descend two semitones after `afterQN` while the upper pitch holds. Recompile from the underlying lower base when the melody changes.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
## Code map and boundaries

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
[score.mjs](score.mjs) normalizes events. [features.mjs](features.mjs) extracts measurements. [rules.mjs](rules.mjs) builds packets and validates patches. [pair.mjs](pair.mjs) compiles two-voice relationships. [corpus.mjs](corpus.mjs) streams the dataset. [experiment.mjs](experiment.mjs) produces the controlled examples.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)


[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
The prototype has no model endpoint, LoRA training, automatic voice separation, general free-counterpoint search, audio transcription or native playback. It cannot infer creative intent from unusual notes.

[0.2 理论模块与反馈协议](THEORY.md) · [跨平台桌面应用](../apps/desktop/README.md)
