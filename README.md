# Concorde

Concorde explores how a musical idea can survive a change to the score. A composer can ask for a second voice to imitate a motif, keep a particular note fixed, or move a deliberate clash when the melody reaches a new high point.

The runnable component is the **Music Rule Compiler v0.1**, an offline Node.js prototype. It extracts musical features, applies explicit rules and prepares structured JSON for a language model. The desktop workstation is still in design.

[Compiler guide](compiler/README.md) · [Test results](compiler/RESULTS.md) · [LLM packet examples](compiler/examples/README.md) · [Dataset](datasets/symbolic-music-dataset-v1/README.md)

## Try the two-voice example

Run these commands from the repository root with Node.js 24. No package installation, dataset extraction or API key is required.

```sh
node --test compiler/compiler.test.mjs
node compiler/cli.mjs pair compiler/examples/peak.json
```

The [input score](compiler/examples/peak.json) asks for a one-semitone gap at the first highest note. One beat later the lower line must descend by two semitones while the upper pitch holds. The compiler returns a proposed patch and the evidence for each rule.

Change the last two upper pitches from 71 and 69 to 74 and 74 in a copy of the input. The clash moves from beat 5 to beat 7. The [recorded results](compiler/examples/run/peak-results.json) show both versions, including the preserved velocity of 47 on beat 3.

## Inspect the model interface

In [a real validation clip](compiler/examples/run/piano.features.json), the melody drops below a sustained keyboard note. This makes a useful test for a compiler that checks held notes as well as attacks.

1. Inspect the [generation request](compiler/examples/run/piano.generate.json). The reference keyboard part is hidden.
2. Read the [repair request](compiler/examples/run/piano.review.json). The compiler identifies the note, its worst overlap and the allowed pitch range.
3. Compare the [one-note patch](compiler/examples/run/piano.patch.json) with the [recheck](compiler/examples/run/piano.after.json).

The packets are actual compiler output. The review uses the recorded keyboard part as a candidate, and a deterministic rule supplies the example patch. No language model was called or trained.

## Reproduce the corpus run

The [compiler guide](compiler/README.md) covers data setup and CLI options. The [test report](compiler/RESULTS.md) separates observations across 19,004 clips from exercises constructed on real melodic material. The checked-in JSON files let you inspect the results without extracting the archives.

## Design documents

- [Music Rule Compiler and controllable generation](music-rule-compiler.md) describes the proposed architecture and future training pipeline.
- [Mission](mission.md), [product specification](spec.md), [technical design](tech-stack.md) and [roadmap](roadmap.md) describe the wider Concorde project in Chinese.
