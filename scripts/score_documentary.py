"""Reproduce the README motif continuation and local edit checks without a cloud service."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "apps/desktop"
sys.path.insert(0, str(DESKTOP))

import audio
import composer
import harness_replay as harness
import local_midi
import midi_composer
import midi_import
import phrase_plan
import projects
import score_agent
from session import ROLES, review
from song_form import AUTO


SCENE = ("人物在门口停下，认出旧友。写成 8 小节电影配乐，保留前两小节每个音，"
         "第 3 至 4 小节主旋律留白，第 5 小节低音进入，全程无鼓")


def require(value, reason):
    if not value:
        raise ValueError(reason)


def tide_variation(folder, client):
    """Re-run only the published pitch choices. Never feed back the published output."""
    source = DESKTOP / "assets/Tide-Line.concorde"
    data = projects.read(source)
    doc = data["score"]
    region = score_agent.select(doc, "upper", (36, 44), data.get("trackLocks", ()))
    rows = [n for n in doc["upper"] if n[0] in region.ids]
    packet = json.loads((ROOT / "docs/examples/Tide-Line-v3.json").read_bytes())["packet"]
    require(len(rows) == len(packet) == 8 and not region.blocked, "Selection changed")
    job = midi_composer.slot_job(doc, "upper", data["bpm"], 36*480, 44*480, rows,
                                 [slot[2] for slot in packet])
    require(job["slots"] == packet, "Reference timing or velocity changed")
    _, decoded = midi_composer.infer(client, [job], Event(), None, "Tide Line")[0]
    take = deepcopy(data)
    lead = {n[0]: n for n in take["score"]["upper"]}
    changes = []
    for n, row in zip(rows, decoded, strict=True):
        if row[2] != n[3]:
            changes.append([n[0], n[3], row[2]])
            lead[n[0]][3] = row[2]
    verdict = review(take["score"], True)["verdict"]
    require(verdict in ("pass", "advisory"), "Compiler rejected variation")
    path = folder / "Tide-Line-v3.concorde"
    projects.save(path, take)
    audio.midi(path.with_suffix(".mid"), take["score"], take["bpm"])
    evidence = dict(model=client.model, sha256=local_midi.checksum(client.model),
                    source=sha256(source.read_bytes()).hexdigest(),
                    variant=sha256(path.read_bytes()).hexdigest(),
                    scope="upper, bars 10-11, pitch only", changes=changes, verdict=verdict,
                    packet=packet, generated=decoded)
    path.with_suffix(".json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print("Tide Line", verdict, changes)


def write_take(folder, name, source, edit, run):
    path = folder / name
    harness.save(path.with_suffix(".concorde-run"), run)
    replay = harness.replay_project(path.with_suffix(".concorde-run"))
    require(edit.score == replay["score"], "Offline replay differs")
    verdict = review(edit.score, True)["verdict"]
    require(verdict in ("pass", "advisory"), "Compiler rejected take")
    projects.save(path.with_suffix(".concorde"), replay)
    require(projects.read(path.with_suffix(".concorde")) == replay, "Project round trip differs")
    audio.midi(path.with_suffix(".mid"), edit.score, replay["bpm"])
    changed = {}
    for role in ROLES:
        original = {n[0]: n for n in source[role]}
        rows = [n for n in edit.score[role] if n[0] in original]
        changed[role] = dict(duration=sum(n[2] != original[n[0]][2] for n in rows),
                             pitch=sum(n[3] != original[n[0]][3] for n in rows),
                             velocity=sum(n[4] != original[n[0]][4] for n in rows))
    print(name, verdict, changed["upper"], flush=True)
    return dict(name=name, model=run["model"], verdict=verdict,
                scoreSha256=run["result"]["scoreSha256"], differences=changed,
                jobs=sum(len(call["request"]["jobs"]) for call in run["calls"]))


def compose(folder, client):
    motif = midi_import.read(ROOT / "docs/examples/Tide-Line-Motif.mid")
    doc = motif["score"]
    args = (doc, SCENE, "upper", (0, doc["lengthQN"]), True, 0, AUTO, motif["bpm"])
    draft = composer.analyze(SCENE)
    reference, base_run = harness.record(None, *args, intent=draft)
    takes = []
    for engine in ([None, client] if client else [None]):
        name = "Doorway-v3" if engine else "Doorway-rules"
        edit, run = (harness.record(engine, *args, intent=draft) if engine
                     else (reference, base_run))
        score = edit.score
        require(score["lengthQN"] == 32 and run["input"]["bpm"] == 80, "Timing")
        require(not score["drums"] and score["bass"][0][1] == 16, "Instrument entry")
        require([n for n in score["upper"] if n[1] < 16] == doc["upper"], "Motif or speech")
        require(phrase_plan.inspect(score)[-1]["headRetained"], "Missing thematic return")
        takes.append(write_take(folder, name, reference.score, edit, run))
    return takes


def terms(folder, client):
    """Evaluate observable effects of the host + engine, not standalone text comprehension."""
    project = projects.read(DESKTOP / "assets/Tide-Line.concorde")
    doc = project["score"]
    region = score_agent.select(doc, "upper", (36, 44))
    before = [n for n in doc["upper"] if n[0] in region.ids]
    takes = []
    for name, request, field in (
        ("crescendo", "渐强，保留节奏和音高。", 4),
        ("diminuendo", "Diminuendo，保留节奏和音高。", 4),
        ("staccato", "断奏，保留音高和力度。", 2),
        ("motif", "发展动机，保留节奏和力度。", 3),
    ):
        edit, run = harness.record(client, doc, request, region.role, region.span,
                                   True, 0, AUTO, project["bpm"], block=region.ids)
        after = [n for n in edit.score["upper"] if n[0] in region.ids]
        expected = {n[0]: n[field] for n in after}
        require(len(before) == len(after), "Unexpected attack count")
        lead = [n.copy() for n in doc["upper"]]
        for n in lead:
            if n[0] in region.ids:
                n[field] = expected[n[0]]
        require(dict(doc, upper=lead) == edit.score and doc != edit.score, "Edit scope")
        if field == 4:
            levels = [n[4] for n in after]
            require(levels[0] != levels[-1] and levels == sorted(
                levels, reverse=name == "diminuendo"), name)
        elif field == 2:
            require(all(n[2] < old[2] for n, old in zip(after, before)), name)
        else:
            require(after[:2] == before[:2], name)
        takes.append(write_take(folder, name, doc, edit, run))
    return takes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for this run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rules-only", action="store_true", help="Only write the rule-based control")
    mode.add_argument("--tide", action="store_true", help="Only regenerate the two-bar Tide Line variation")
    parser.add_argument("--terms", action="store_true", help="Also test four v3 edits on Tide Line")
    args = parser.parse_args()
    if (args.rules_only or args.tide) and args.terms:
        parser.error("--terms accompanies v3 motif continuation")
    client = None if args.rules_only else local_midi.Client("v3")
    if client and not client.ready():
        parser.error(client.setup_hint())
    args.out.mkdir(parents=True, exist_ok=False)
    try:
        if args.tide:
            tide_variation(args.out, client)
            return
        takes = compose(args.out, client)
        if args.terms:
            takes.extend(terms(args.out, client))
        report = dict(adapterSha256=local_midi.checksum(client.model) if client else None,
                      takes=takes)
        (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    finally:
        if client:
            client.close()


if __name__ == "__main__":
    main()
