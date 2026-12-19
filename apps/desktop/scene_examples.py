"""Rebuild portable acceptance examples with the same path as the desktop."""
import argparse
from pathlib import Path
from time import monotonic
import json
import wave

import audio
import harness_replay
import midi_import
import projects
from file_menu import blank_score
from generation_engine import GenerationRequest, RuleEngine, ConcordeMidiEngine
from music_ir import MusicIR
from music_translator import translate
from scene_studio import STORIES, PRO_EXAMPLE
from session import ROLES, ROOT


SCENES = dict(zip(("A-drama", "B-comic", "C-brand", "D-game"), STORIES.values()))
TIDE = Path(__file__).with_name("assets") / "Tide-Line.concorde"


def tide_project():
    """Protect the two-bar opening on a fresh copy. Tempo belongs to each scene."""
    project = projects.read(TIDE)
    score = project["score"]
    score["locks"].extend(dict(id=n[0], field="pitch", value=n[3])
                          for n in score["upper"] if n[1] < 8)
    project["bpm"] = 108
    return project


def tide_source():
    return tide_project()["score"]


def confirmed(raw, source):
    ir = translate(raw, project=source)
    for key in ir.accepted_suggestions.copy():
        ir.select(key, True)
    return GenerationRequest.from_ir(source, ir)


def export(folder, stem, raw, source):
    request = confirmed(raw, source)
    result = RuleEngine().generate(request)
    save_result(folder, stem, request, result)
    return result.score


WAV_NAMES = {
    "B-comic-rules": "01-潮线-漫剧-主角觉醒-规则版.wav",
    "B-comic-7b": "02-潮线-漫剧-主角觉醒-7B变奏版.wav",
    "D-game-rules": "03-潮线-游戏PV-首领登场-规则版.wav",
    "D-game-7b": "04-潮线-游戏PV-首领登场-7B变奏版.wav",
}


def save_result(folder, stem, request, result):
    ir = request.music_ir
    assert result.run["input"]["intent"] == request.intent.packet()
    assert result.run["input"]["music_ir"] == ir.packet()
    assert result.run["input"]["doc"] == request.project
    assert result.score["lengthQN"] == request.intent.bars * 4
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / stem
    data = dict(schema=projects.SCHEMA, score=result.score, bpm=ir.bpm, control=0, modern=True,
                loop=False, mute=[False]*6, music_ir=ir.packet())
    projects.save(path.with_suffix(".concorde"), data)
    path.with_suffix(".music-ir.json").write_text(ir.to_json(), encoding="utf-8")
    compiled = dict(engine=result.engine_id, model_version=result.model_version,
                    applied=result.applied_constraints, unexecuted=result.unexecuted,
                    validation=result.validation, elapsed=result.elapsed_seconds,
                    conditions=ir.compile().conditions)
    path.with_suffix(".compiled.json").write_text(json.dumps(compiled, ensure_ascii=False, indent=2), encoding="utf-8")
    harness_replay.save(path.with_suffix(".concorde-run"), result.run)
    audio.midi(path.with_suffix(".mid"), result.score, ir.bpm)
    wav_path = folder / WAV_NAMES.get(stem, stem + ".wav")
    audio.render(wav_path, result.score, ir.bpm, data["mute"])
    assert projects.read(path.with_suffix(".concorde")) == data
    assert MusicIR.from_json(path.with_suffix(".music-ir.json").read_text(encoding="utf-8")) == ir
    assert harness_replay.replay(harness_replay.read(path.with_suffix(".concorde-run"))).score == result.score
    imported = midi_import.read(path.with_suffix(".mid"))
    assert imported["bpm"] == ir.bpm
    for e in result.applied_constraints["events"]:
        if e["actual_tick"] is not None:
            assert e["target_tick"] == e["actual_tick"]
            assert any(round(n[1]*480) == e["actual_tick"] for n in imported["score"][e["track"]])
    with wave.open(str(wav_path), "rb") as wav:
        assert abs(wav.getnframes()/wav.getframerate()-ir.seconds) < .001
        assert any(wav.readframes(wav.getnframes()))
    print(stem, ir.bpm, round(ir.seconds, 3), {r:len(result.score[r]) for r in ROLES}, flush=True)


class Progress:
    def __init__(self):
        self.start = monotonic()

    def put(self, message):
        print(f"{monotonic()-self.start:.1f}s  {message}", flush=True)


def differences(rule, model):
    assert not rule.run["calls"] and model.run["calls"]
    assert model.validation["generation"]["jobs"] > 0
    assert rule.applied_constraints["events"] == model.applied_constraints["events"]
    stats = {}
    for role in ROLES:
        a, b = rule.score[role], model.score[role]
        assert [n[:3] for n in a] == [n[:3] for n in b], role
        assert all(x == y for x, y in zip(a, b) if x[0].startswith("spot:"))
        stats[role] = dict(notes=len(a), pitches=sum(x[3] != y[3] for x, y in zip(a, b)),
                           velocities=sum(x[4] != y[4] for x, y in zip(a, b)))
    return stats


def prepare_rules(folder, all_scenes=False):
    """Publish the two playable controls while waiting for the inference device."""
    folder.mkdir(parents=True, exist_ok=False)
    for stem in (SCENES if all_scenes else ("B-comic", "D-game")):
        request = confirmed(SCENES[stem], blank_score() if all_scenes else tide_source())
        save_result(folder, stem+"-rules", request, RuleEngine().generate(request))


def compare(folder, adapter=None, *, all_scenes=False):
    """Run the same confirmed requests through both engines. Never overwrite examples."""
    if not folder.exists():
        prepare_rules(folder, all_scenes)
    if any(folder.glob("*-7b.*")) or (folder / "comparison.json").exists():
        raise FileExistsError("请使用新的对照目录，保留先前的模型输出。")
    progress = Progress()
    model = ConcordeMidiEngine(adapter, cue_phrases=not all_scenes)
    report = {}
    try:
        for stem in (SCENES if all_scenes else ("B-comic", "D-game")):
            raw = SCENES[stem]
            progress.put(stem)
            request = confirmed(raw, blank_score() if all_scenes else tide_source())
            rule = RuleEngine().generate(request)
            recorded = harness_replay.read(folder/(stem+"-rules.concorde-run"))
            if (recorded["model"] is not None or recorded["input"]["music_ir"] != request.music_ir.packet()
                    or recorded["input"]["doc"] != request.project
                    or harness_replay.replay(recorded).score != rule.score):
                raise ValueError("规则底稿与当前确认请求不一致，请使用新的对照目录。")
            generated = model.generate(request, progress=progress)
            assert generated.validation["generation"]["runtime"] in ("cpu-bf16", "cpu-int8", "cuda-bf16")
            stats = differences(rule, generated)
            if not all_scenes:
                motif = [n for n in request.project["upper"] if n[1] < 8]
                assert len(motif) == 7
                for score in (rule.score, generated.score):
                    assert [n for n in score["upper"] if n[1] < 8] == motif
            hits = [e["actual_tick"] for e in generated.applied_constraints["events"]
                    if e["concept_id"] == "hit_point"]
            if stem == "A-drama":
                assert 12096 in hits
            if stem == "B-comic":
                assert 7680 in hits
            if stem == "D-game":
                assert sorted(hits) == [8640, 17280]
            if not all_scenes:
                assert generated.validation["generation"]["scope"] == "upper-at-cues"
                for role in ROLES:
                    for a, b in zip(rule.score[role], generated.score[role]):
                        if a != b:
                            assert role == "upper" and any(
                                h-960 <= round(a[1]*480) and round((a[1]+a[2])*480) <= h+2880
                                for h in hits)
            save_result(folder, stem+"-7b", request, generated)
            report[stem] = dict(source="blank" if all_scenes else TIDE.name,
                                bpm=request.bpm, seconds=request.music_ir.seconds,
                                hits=hits, changes=stats, rules=recorded["input"]["generation"],
                                model=generated.validation["generation"])
            (folder / "comparison.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        model.close()
    return report


def examples():
    folder = ROOT / "scene-examples"
    for stem, raw in SCENES.items():
        score = export(folder, stem, raw, blank_score())
        if stem == "A-drama":
            seed = score
    pro = export(folder, "E-pro", PRO_EXAMPLE, seed)
    assert seed["upper"] == pro["upper"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="New folder for comic and game 7B comparisons")
    parser.add_argument("--all-scenes", action="store_true", help="Compare all four scenes from blank scores")
    parser.add_argument("--adapter", help="Registered v3 adapter name")
    args = parser.parse_args()
    if args.compare:
        compare(args.compare, args.adapter, all_scenes=args.all_scenes)
    elif args.adapter or args.all_scenes:
        parser.error("--adapter and --all-scenes require --compare")
    else:
        examples()
