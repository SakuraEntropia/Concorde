"""Build aggregate, provenance-aware diagnostics. Usage in datasets/README.md."""

import argparse, collections, hashlib, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(name):
    return json.loads((ROOT / "research" / "priors" / name).read_text(encoding="utf8"))


def percentile(hist, prob):
    target = math.ceil(sum(hist.values()) * prob)
    count = 0
    for k, v in sorted(hist.items()):
        count += v
        if count >= target:
            return k
    raise ValueError("no notes")


def profile(folder):
    import mido

    files = sorted(
        p
        for p in folder.rglob("*.mid")
        if p.stem.isdigit() and p.stem == p.parent.name and len(p.stem) == 3
    )
    if len({f.stem for f in files}) != len(files) or not files:
        raise ValueError("Expected one canonical NNN/NNN.mid per work")
    hist = collections.Counter()
    digest = hashlib.sha256()
    works = []
    for path in files:
        sequence = mido.MidiFile(str(path))
        mel = [t for t in sequence.tracks if t.name.upper().strip() == "MELODY"]
        if len(mel) != 1:
            raise ValueError(f"{path.name} expected one MELODY track")
        # Simultaneous onsets use the upper pitch. Do not concatenate songs.
        clock = 0
        onsets = {}
        for event in mel[0]:
            clock += event.time
            if event.type == "note_on" and event.velocity:
                onsets[clock] = max(onsets.get(clock, 0), event.note)
        pitches = list(onsets.values())
        if len(pitches) < 2:
            raise ValueError(f"Empty melody {path.name}")
        hist.update(abs(a - b) for a, b in zip(pitches, pitches[1:]))
        works.append(path.stem)
        digest.update(path.stem.encode() + hashlib.sha256(path.read_bytes()).digest())
    return dict(
        works=len(works),
        pairs=sum(hist.values()),
        p95=percentile(hist, 0.95),
        p99=percentile(hist, 0.99),
        intervalHistogram=dict(sorted(hist.items())),
        sourceDigest=digest.hexdigest(),
        complete=works == [f"{i:03}" for i in range(1, 910)],
    )


def compile_rules(pop=None):
    evidence = read("evidence.json")
    priors = read("priors.json")
    cases = {x["case"] for x in evidence["matches"]}
    sources = cases | set(priors["source_map"])
    ops = {o["op"]: o["evidence"] for o in priors["operators"]}
    if (
        len(cases) != 15
        or len(ops) != 9
        or any(not set(ids) <= sources for ids in ops.values())
    ):
        raise ValueError("incomplete evidence registry")
    held = set(ops.pop("hold_out"))
    if any(set(ids) & held for ids in ops.values()):
        raise ValueError("review-only case used as generation prior")
    return dict(
        version=1,
        evidence=ops,
        reviewOnly=sorted(held),
        policy=priors["policy"],
        pop909=profile(pop) if pop else None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pop909", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "datasets" / "rules.json")
    args = parser.parse_args()
    compiled = compile_rules(args.pop909)
    if (
        args.out.exists()
        and not args.pop909
        and json.loads(args.out.read_text()).get("pop909")
    ):
        raise SystemExit(
            "Provide --pop909 to refresh existing statistics or use another --out"
        )
    args.out.write_text(json.dumps(compiled, ensure_ascii=False, indent=2) + "\n")
    print(
        len(compiled["evidence"]),
        "operators, held out",
        compiled["reviewOnly"],
        "POP909",
        compiled["pop909"],
    )
