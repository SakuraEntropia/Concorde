"""Offline, synthetic ranking experiment. No text, labels or user scores go to v3."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
from threading import Event

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "apps/desktop"), str(ROOT / "ml/midi")]
import arrangement
import desktop_worker
import local_midi
import midi_composer as midi
from performance import PPQ


# Four attacks per cue. Values are BPM, bass pitch, bass velocity, melody,
# attack offsets (eighth notes), original velocities and a hand-specified rise.
# The fall is its mirror. Neither direction changes the pitches or the timing.
TRAIN = (
    (78, 38, 56, (62, 65, 69, 67), (0, 2, 4, 6), (68, 72, 64, 68), (52, 61, 74, 84)),
    (96, 43, 77, (67, 70, 69, 62), (0, 1, 3, 6), (62, 67, 63, 65), (55, 59, 67, 75)),
    (86, 45, 46, (69, 64, 65, 60), (0, 3, 5, 6), (62, 57, 69, 65), (47, 57, 66, 79)),
    (72, 41, 74, (65, 69, 72, 76), (0, 2, 5, 7), (68, 71, 68, 69), (50, 62, 72, 92)),
    (101, 48, 69, (72, 76, 74, 69), (0, 3, 4, 7), (67, 64, 70, 65), (58, 62, 69, 77)),
    (118, 40, 54, (64, 71, 69, 67), (0, 1, 4, 5), (73, 69, 73, 74), (54, 60, 79, 96)),
)
HOLDOUT = (
    (69, 46, 70, (70, 65, 62, 64), (0, 1, 5, 7), (73, 65, 76, 72), (57, 60, 76, 93)),
    (108, 42, 45, (66, 69, 73, 76), (0, 2, 3, 7), (59, 60, 57, 56), (48, 51, 55, 77)),
    (94, 36, 73, (72, 67, 69, 64), (0, 3, 6, 7), (70, 71, 68, 66), (60, 66, 72, 76)),
    (81, 39, 62, (63, 67, 65, 70), (0, 1, 2, 5), (62, 58, 61, 63), (39, 54, 67, 84)),
)
TERMS = {1: "渐强", -1: "渐弱"}
MAX_ROUNDS = 5
LEARNING_RATE = .16


@dataclass(frozen=True)
class Phrase:
    name: str
    # Candidate order is permuted independent of the requested term.
    labels: tuple
    curves: tuple
    job: dict


def phrase(name, index, row):
    bpm, bass, bass_v, pitches, attacks, source, rise = row
    variants = {0: source, 1: rise, -1: rise[::-1]}
    labels = ((0, 1, -1), (1, -1, 0), (-1, 0, 1), (0, -1, 1),
              (-1, 1, 0), (1, 0, -1))[index % 6]
    curves = tuple(variants[k] for k in labels)
    doc = arrangement.project()
    doc["bass"] = [["b", 0, 4, bass, bass_v, 0]]
    choices = []
    for velocity in curves:
        notes = [[str(i), a/2, .5, pitch, v, 0]
                 for i, (a, pitch, v) in enumerate(zip(attacks, pitches, velocity))]
        events = midi.events(notes, "upper", 0, 4*PPQ)
        choices.append(midi.pack(dict(op="add", notes=events)))
    job = dict(prompt=midi.prompt(doc, "upper", bpm, 0, 4*PPQ), choices=choices)
    return Phrase(name, labels, curves, job)


def corpus():
    train = [phrase(f"train-{i+1}", i, row) for i, row in enumerate(TRAIN)]
    holdout = [phrase(f"holdout-{i+1}", i+2, row) for i, row in enumerate(HOLDOUT)]
    # Validate exactly the format that the worker would see, even in simulation.
    packets = [midi.wire(p.job, local_midi.MODELS["v3"]) for p in train + holdout]
    desktop_worker.validate(packets)
    return train, holdout


def simulated_scores(p):
    # Deliberately simple test input: prefer ending near the backing level
    # and avoid large jumps. No real inference, tokenizer or model weights.
    bass_v = json.loads(p.job["prompt"])["notes"][0][-1]
    return [-.3 - abs(curve[-1] - bass_v)/64
            - sum(abs(x-y) for x, y in zip(curve, curve[1:]))/256
            for curve in p.curves]


def steps(curve):
    return [b-a for a, b in zip(curve, curve[1:])]


def features(curve, direction):
    """Requested direction times endpoint motion and signed step balance."""
    delta = steps(curve)
    return (direction * (curve[-1]-curve[0])/32,
            direction * sum((d > 0) - (d < 0) for d in delta)/len(delta))


def rank(p, scores, direction, weights):
    largest = max(scores)
    spread = max(.15, largest - min(scores))
    fields = [features(c, direction) for c in p.curves]
    # Max subtraction and positive scale leave the baseline ordering intact.
    combined = [(x-largest)/spread + sum(w*f for w, f in zip(weights, field))
                for x, field in zip(scores, fields)]
    return max(range(3), key=combined.__getitem__), combined


def train_weights(train, scores):
    """Re-evaluate all *training* tasks; update only on current top-1 errors."""
    weights = [0., 0.]
    trace = []
    for epoch in range(MAX_ROUNDS+1):
        errors = []
        gradients = []
        for p in train:
            for direction, term in TERMS.items():
                winner, _ = rank(p, scores[p.name], direction, weights)
                target = p.labels.index(direction)
                if winner == target:
                    continue
                errors.append([p.name, term, winner, target])
                good = features(p.curves[target], direction)
                bad = features(p.curves[winner], direction)
                gradients.append([a-b for a, b in zip(good, bad)])
        trace.append(dict(epoch=epoch, weights=weights, mistakes=errors))
        if not gradients or epoch == MAX_ROUNDS:
            break
        weights = [w + LEARNING_RATE*sum(g)/len(gradients)
                   for w, g in zip(weights, zip(*gradients))]
    return weights, trace


def evaluate(phrases, scores, weights):
    counts = dict(raw=0, rule=0, reranked=0)
    details = []
    for p in phrases:
        outputs = []
        raw = max(range(3), key=scores[p.name].__getitem__)
        for direction, term in TERMS.items():
            # Rule-only baseline is independent of model scores and learned weights.
            rule = max(range(3), key=lambda i: all(d*direction > 0 for d in steps(p.curves[i])))
            final, combined = rank(p, scores[p.name], direction, weights)
            winners = dict(raw=raw, rule=rule, reranked=final)
            target = p.labels.index(direction)
            for name, pick in winners.items():
                counts[name] += int(pick == target)
            outputs.append(dict(term=term, target=target, picks=winners, combined=combined))
        details.append(dict(id=p.name, velocities=p.curves, raw=scores[p.name], tasks=outputs))
    return dict(tasks=2*len(phrases), correct=counts, phrases=details)


def experiment(train, holdout, scores, *, adapter=None):
    for p in train + holdout:
        values = scores[p.name]
        if len(values) != 3 or not all(math.isfinite(x) for x in values):
            raise ValueError(f"Invalid scores for {p.name}")
    weights, trace = train_weights(train, scores)
    packets = [midi.wire(p.job, local_midi.MODELS["v3"]) for p in train + holdout]
    return dict(
        mode="SIMULATED — no model was run" if adapter is None else "offline Concorde MIDI v3 scoring",
        adapter=adapter,
        packetSha256=sha256(midi.pack(packets).encode()).hexdigest(),
        modelScoreCount=0 if adapter is None else len(packets)*3,
        protocol="Synthetic velocity curves only. The MIDI scorer never receives the term.",
        lr=LEARNING_RATE, maxUpdates=MAX_ROUNDS,
        weights=dict(endpoint=weights[0], consistency=weights[1]),
        stop="zero training errors" if not trace[-1]["mistakes"] else "update limit",
        trace=trace,
        train=evaluate(train, scores, weights),
        holdout=evaluate(holdout, scores, weights),
    )


def simulate():
    train, holdout = corpus()
    scores = {p.name: simulated_scores(p) for p in train + holdout}
    return experiment(train, holdout, scores)


def run_with_client(client):
    """Borrow the host's existing v3 worker. The caller owns its lifetime."""
    import midi_adapters

    if not isinstance(client, local_midi.Client) or not local_midi.is_v3(client.model) or not client.ready():
        raise RuntimeError("Verified local v3 installation required, no fallback")
    expected = local_midi.checksum(client.model)
    if midi_adapters.digest(client.adapter) != expected:
        raise RuntimeError("Incorrect v3 adapter")
    train, holdout = corpus()
    phrases = train + holdout
    # One request. The existing client verifies the worker's checksum and scores.
    result = midi.infer(client, [p.job for p in phrases], Event(), None, "力度对照")
    scores = {p.name: row[0] for p, row in zip(phrases, result, strict=True)}
    return experiment(train, holdout, scores, adapter=expected)


def save(report):
    if report["adapter"] is None:
        path = HERE / "simulated-report.json"
    else:
        path = ROOT / ".concorde-local" / "terms" / "v3-report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(report["mode"], report["stop"], report["weights"])
    for split in ("train", "holdout"):
        print(split, report[split]["correct"], "/", report[split]["tasks"])
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--real", action="store_true", help="Run the local v3 scorer once")
    parser.add_argument("--adapter", help="Registered local v3 LoRA name, only with --real")
    args = parser.parse_args()
    if args.simulate:
        if args.adapter is not None:
            parser.error("--adapter requires --real")
        save(simulate())
    else:
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        client = local_midi.Client("v3", adapter_name=args.adapter)
        try:
            save(run_with_client(client))
        finally:
            client.close()
