# Symbolic Music Dataset V1.0

Concorde can use this symbolic music corpus to test MIDI import, motif extraction and part completion. The dataset contains no explicit annotations for imitation, inversion or locked voices. Those constraints need separate evaluation.

## Download and use

Download the four ZIP files and extract them into the same destination. The archives contain 289 files with unique paths under one shared `Symbolic-Music-Dataset-V1.0/` directory. Extract each archive separately.

| Archive | Contents |
| --- | --- |
| [01-core.zip](01-core.zip) | Documentation, scripts, catalog, examples, validation and test sets, Groove MIDI, BabySlakh stems and POP909 structure annotations |
| [02-train.zip](02-train.zip) | Training windows and drum fills |
| [03-songs.zip](03-songs.zip) | Normalized source events in `data/songs.jsonl` |
| [04-pop909.zip](04-pop909.zip) | Original `raw/POP909.zip`. Leave this inner archive intact for the build script. |

Verify the extracted dataset and print one training example with Node.js 24.

```sh
cd Symbolic-Music-Dataset-V1.0
node scripts/check.cjs
node scripts/load.cjs train clips4 melody_to_keys
```

The 2,079 source records yielded 19,004 examples across training (15,367), validation (1,866) and test (1,771). Four-bar and sixteen-bar windows can overlap within the same split. The energy estimates use target notes. Evaluate curve control with independently drawn curves. See the extracted README for the schema and filtering criteria.

## Credits and licenses

- [POP909](https://github.com/music-x-lab/POP909-Dataset) by Music X Lab and [structure annotations](https://github.com/Dsqvival/hierarchical-structure-analysis) by Shuqi Dai and collaborators. Both repositories include MIT licenses.
- [BabySlakh](https://zenodo.org/records/4603844) by Ethan Manilow, Gordon Wichern, Prem Seetharaman and Jonathan Le Roux, and [Groove MIDI Dataset](https://magenta.tensorflow.org/datasets/groove) by Google Magenta. Both releases specify [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This edition adds role mapping, time alignment, segmentation, deduplication and energy estimates. Source notices are in `raw/`. Check applicable rights for the underlying works before reuse.

## SHA-256

```text
84ad9e23a0b24097a3c0cdf6b1ef3ac1c1c1c5def304ca0da10f452c0ebd8f38  01-core.zip
ccb87dba75776dc1ac77c9c37f2f841dabf96b0a8aa55be05cbc5bce6844be33  02-train.zip
59dd11676638dff723092122ac5deaf2068a0786a33f10e9caafbc388bd74e8a  03-songs.zip
df105b7488d67da64075bcb158f69471bd359e15c9e17fe4392463400083b890  04-pop909.zip
```
