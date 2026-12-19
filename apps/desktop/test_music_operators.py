"""P6/P7: exact note relations, atomic steps, keyword projection and process replay."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from arrangement import project
import music_keywords as kw
import music_program as mp
import program_keywords as keywords
import semantic_intent as sem
from session import RequestIssue, ROLES


THEME = dict(op="create_motif", id="m", length=48, notes=[
    [0, 12, 64, 71], [12, 12, 67, 82], [24, 12, 62, 93], [36, 12, 65, 64],
])
PLACE = dict(op="place", id="a", motif="m", track="upper", at=0)


def step(op, **params):
    return dict(op=op, id="b", fragment="a", **params)


# Operation, valid boundary, expected output notes, invalid field(s).
NOTES = tuple(map(tuple, THEME["notes"]))
CASES = (
    (step("repeat", count=1), NOTES, dict(count=0)),
    (step("transpose", at=48, semitones=17),
     tuple((t, d, p + 17, v) for t, d, p, v in NOTES), dict(semitones=18)),
    (step("invert", at=48, axis=64),
     tuple((t, d, p, v) for (t, d, _, v), p in zip(NOTES, [64, 61, 66, 63])), dict(axis=84)),
    (step("retrograde", at=48),
     tuple((t, d, p, v) for (t, d, _, v), p in zip(NOTES, [65, 62, 67, 64])), dict(at=-1)),
    (step("augment", at=48, factor=4),
     tuple((t * 4, d * 4, p, v) for t, d, p, v in NOTES), dict(factor=5)),
    (step("diminish", at=48, factor=4),
     tuple((t // 4, d // 4, p, v) for t, d, p, v in NOTES), dict(factor=True)),
    (step("imitate", track="lower", delay=1, semitones=-7),
     tuple((t, d, p - 7, v) for t, d, p, v in NOTES), dict(track="upper")),
    (step("fragment", at=48, offset=3, count=1), ((0, 12, 65, 64),), dict(count=2)),
    (step("velocity_curve", at=48, points=[1, 127]),
     tuple((t, d, p, v) for (t, d, p, _), v in zip(NOTES, [1, 43, 85, 127])), dict(points=[1, 128])),
    (step("rhythm_variation", at=48, pattern="long_short"),
     ((0, 18, 64, 71), (18, 6, 67, 82), (24, 18, 62, 93), (42, 6, 65, 64)),
     dict(pattern="unknown")),
)


def packet(text="8小节", **kwargs):
    return mp.compile_program(sem.analyze(text), project(), **kwargs)


class Operators(unittest.TestCase):
    def test_matrix(self):
        self.assertEqual(set(mp.OPERATIONS), {"create_motif", "place", *(s["op"] for s, _, _ in CASES)})
        for op, expected, bad in CASES:
            with self.subTest(op=op["op"]):
                vm = mp.Machine(project())
                self.assertEqual(vm.apply(THEME).notes, NOTES)
                source = vm.apply(PLACE)
                before = deepcopy(vars(vm))
                for args in (bad, dict(fragment="m"), dict(fragment="missing"), dict(extra=0)):
                    with self.assertRaisesRegex(RequestIssue, "第 3 步") as caught:
                        vm.apply(dict(op, **args))
                    self.assertEqual(vars(vm), before)
                    failed = caught.exception.trace[-1]
                    self.assertIn("fail", failed["checks"].values())
                    self.assertEqual(failed["events"], [])
                clip = vm.apply(op)
                self.assertEqual(clip.notes, expected)
                self.assertEqual(clip.start, op.get("delay", 48))
                self.assertEqual(clip.track, op.get("track", "upper"))
                self.assertEqual(clip.length, sum(d for _, d, _, _ in expected))
                self.assertEqual(source.notes, NOTES)
                echoed = vm.apply(dict(op="repeat", id="c", fragment="b", count=1))
                self.assertEqual(echoed.notes, expected)
                self.assertEqual(echoed.start, clip.start + clip.length)

    def test_lock_at_destination(self):
        for op in [PLACE] + [s for s, _, _ in CASES]:
            with self.subTest(op=op["op"]):
                doc = project()
                role = op.get("track", "upper")
                at = op.get("at", op.get("delay", 48))
                doc[role] = [["locked", at / 12, .25, 59, 72, 0]]
                doc["locks"] = [dict(id="locked", field="velocity", value=72)]
                original = deepcopy(doc)
                vm = mp.Machine(doc)
                vm.apply(THEME)  # no destination, never writes through a lock
                if op != PLACE:
                    vm.apply(PLACE)
                before = deepcopy(vars(vm))
                with self.assertRaisesRegex(RequestIssue, "锁定") as caught:
                    vm.apply(op)
                failed = caught.exception.trace[-1]
                self.assertEqual(failed["checks"]["emit"], "fail")
                self.assertEqual(failed["output"], op["id"])
                self.assertEqual(vars(vm), before)
                self.assertEqual(original, doc)

    def test_parameter_limits_and_final_failure_trace(self):
        vm = mp.Machine(project())
        vm.apply(THEME)
        vm.apply(PLACE)
        for invalid in (
            step("invert", at=48, axis=True),
            step("retrograde", at=721),
            step("augment", at=48, factor=1),
            step("diminish", at=48, factor=5),
            step("imitate", track="drums", delay=12, semitones=0),
            step("imitate", track="lower", delay=0, semitones=0),
            step("imitate", track="lower", delay=12, semitones=-30),
            step("fragment", at=48, offset=-1, count=1),
            step("fragment", at=48, offset=0, count=0),
            step("velocity_curve", at=48, points=[88]),
            step("velocity_curve", at=48, points=[1] * 66),
            step("velocity_curve", at=48, points=[True, 60]),
            step("rhythm_variation", at=48, pattern=[]),
        ):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(RequestIssue, "第 3 步"):
                vm.apply(invalid)
        one = vm.apply(step("fragment", at=48, offset=0, count=1))
        curved = vm.apply(dict(op="velocity_curve", id="c", fragment="b", at=60, points=[90] * 65))
        self.assertEqual(curved.notes[0][:3], one.notes[0][:3])
        self.assertEqual(curved.notes[0][3], 90)
        program = packet("8小节，禁用鼓组")
        program["operations"].append(dict(PLACE, id="kit", track="drums", motif="theme"))
        with self.assertRaisesRegex(RequestIssue, "kit") as rejected:
            mp.execute(program)
        self.assertEqual(rejected.exception.trace[-1]["output"], "kit")
        self.assertTrue(any(c.problem for c in rejected.exception.checks))

    def test_tick_boundaries_drums_and_rests(self):
        vm = mp.Machine(project())
        vm.apply(dict(THEME, notes=[[0, 1, 64, 82], [6, 11, 70, 65], [24, 6, 60, 66]]))
        vm.apply(PLACE)
        with self.assertRaisesRegex(RequestIssue, "一格"):
            vm.apply(step("diminish", at=48, factor=2))
        with self.assertRaisesRegex(RequestIssue, "终点"):
            vm.apply(step("augment", at=673, factor=2))
        varied = vm.apply(step("rhythm_variation", at=720, pattern="short_long"))
        self.assertEqual(varied.notes, ((0, 3, 64, 82), (8, 9, 70, 65), (24, 6, 60, 66)))
        vm.apply(dict(PLACE, track="drums", id="kit"))
        with self.assertRaisesRegex(RequestIssue, "鼓组"):
            vm.apply(dict(step("invert", at=48, axis=64), id="bad", fragment="kit"))
        vm.apply(dict(op="fragment", id="one", fragment="a", at=48, offset=0, count=1))
        with self.assertRaisesRegex(RequestIssue, "至少两个"):
            vm.apply(dict(op="rhythm_variation", id="pair", fragment="one", at=49, pattern="seeded"))


def examples():
    """Three executable programs covering every registered operation."""
    for chain in (
        [step("invert", at=48, axis=64),
         dict(op="retrograde", id="c", fragment="b", at=96),
         dict(op="transpose", id="d", fragment="c", at=144, semitones=3)],
        [step("augment", at=48, factor=2),
         dict(op="diminish", id="c", fragment="b", at=144, factor=2),
         dict(op="fragment", id="d", fragment="c", at=192, offset=1, count=2),
         dict(op="repeat", id="e", fragment="d", count=2)],
        [step("rhythm_variation", at=48, pattern="seeded"),
         dict(op="velocity_curve", id="c", fragment="b", at=96, points=[32, 108]),
         dict(op="imitate", id="d", fragment="c", track="lower", delay=12, semitones=-7)],
    ):
        yield dict(packet(seed=19), operations=deepcopy([THEME, PLACE, *chain]))


class ProgramEffects(unittest.TestCase):
    def test_fresh_process_scores(self):
        code = """import json, sys
import music_program as mp
result = mp.execute(mp.read(sys.argv[1]))
print(json.dumps([result.score, result.trace], sort_keys=True))
"""
        with TemporaryDirectory() as folder:
            for i, program in enumerate(examples()):
                with self.subTest(example=i + 1):
                    path = Path(folder) / f"{i}.json"
                    mp.save(path, program)
                    result = mp.execute(program)
                    expected = json.dumps([result.score, result.trace], sort_keys=True)
                    for seed in ("5", "181"):
                        actual = subprocess.check_output(
                            [sys.executable, "-c", code, str(path)], cwd=Path(__file__).parent,
                            env=dict(os.environ, PYTHONHASHSEED=seed), timeout=60, text=True)
                        self.assertEqual(actual.strip(), expected)

    def test_trace_and_isolated_parameter_edit(self):
        program = list(examples())[2]
        frozen = deepcopy(program)
        result = mp.execute(program)
        self.assertEqual(program, frozen)
        self.assertEqual(len(result.trace), len(program["operations"]))
        for i, (op, row) in enumerate(zip(program["operations"], result.trace), 1):
            self.assertEqual((row["step"], row["input"], row["output"]),
                             (i, op.get("motif", op.get("fragment")), op["id"]))
            self.assertEqual((row["schema"], row["runtime"], row["program"], row["seed"]),
                             (mp.TRACE, mp.RUNTIME, mp.SCHEMA, 19))
            self.assertEqual(row["params"], {k: v for k, v in op.items()
                                              if k not in ("op", "id", "motif", "fragment")})
            self.assertEqual(row["checks"]["emit"], "pass" if i > 1 else "skipped")
            self.assertEqual(row["events"], [n[0] for r in ROLES for n in result.score[r]
                                             if n[0].startswith("mp:" + op["id"] + ":")])
        program["operations"][3]["points"][0] = 42
        changed = mp.execute(program)
        self.assertEqual(result.trace[3]["params"]["points"], [32, 108])
        self.assertEqual(result.trace[:3] + result.trace[4:], changed.trace[:3] + changed.trace[4:])
        for role in ROLES:
            for old, new in zip(result.score[role], changed.score[role], strict=True):
                self.assertEqual(old[:4] + old[5:], new[:4] + new[5:])
                if old[0].startswith(("mp:a:", "mp:b:")):
                    self.assertEqual(old, new)
        self.assertNotEqual(result.score["lower"], changed.score["lower"])
        rhythms = {tuple(n[2] for n in mp.execute(dict(program, seed=s)).score["upper"])
                   for s in range(4)}
        self.assertGreater(len(rhythms), 1)

    def test_keyword_effects(self):
        for key, op in keywords.KEYWORDS.items():
            with self.subTest(key=key):
                word = kw.BY_ID[key]
                self.assertEqual(keywords.keyword_step(word.en, "b", "a")["op"], op)
                if op == "transpose":
                    item = keywords.keyword_step("移调", "b", "a", at=48, semitones=2)
                    p = dict(packet(), operations=[THEME, PLACE, item])
                else:
                    p = packet("8小节，" + word.zh)
                result = mp.execute(p)
                row = next(r for r in result.trace if r["op"] == op)
                self.assertTrue(row["events"])
                first = next(n for n in result.score[row["track"]] if n[0] == row["events"][0])
                if op == "velocity_curve":
                    self.assertEqual(first[4], kw.PRESETS[word.zh][0])
                if op == "transpose":
                    self.assertEqual(first[3], 66)
        for alias, expected in (("时值扩张", "augment"), ("时值缩减", "diminish"),
                                ("动机截取", "fragment"), ("节奏变奏", "rhythm_variation")):
            self.assertEqual(packet("8小节，" + alias)["operations"][-1]["op"], expected)
        for bad in ("水中倒影", "不要倒影", "三连音", ""):
            with self.assertRaises(RequestIssue):
                keywords.keyword_step(bad, "b", "a")
        with self.assertRaisesRegex(RequestIssue, "更多小节"):
            packet("4小节，扩展")
        draft = sem.analyze("8小节，倒影，渐强")
        item = next(i for i in draft.items if i.value.concept == "motif.inversion")
        rejected = mp.compile_program(draft.decide(item.ref, "reject"), project())
        self.assertNotIn("invert", [s["op"] for s in rejected["operations"]])
        self.assertIn("velocity_curve", [s["op"] for s in rejected["operations"]])


if __name__ == "__main__":
    unittest.main()
