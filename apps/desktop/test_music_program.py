"""Executable examples of the bounded program format and desktop boundary."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arrangement import project
import harness_replay
import music_program as mp
import projects
import semantic_intent as sem
from session import RequestIssue, ROLES
from song_form import legacy


PROMPT = "8小节，速度96，钢琴开头，全程无鼓。"


def program(doc=None, text=PROMPT, **kwargs):
    return mp.compile_program(sem.analyze(text), doc or project(), **kwargs)


class Operations(unittest.TestCase):
    def setUp(self):
        self.vm = mp.Machine(project())
        self.theme, self.a, self.echo, self.b, _ = program()["operations"]

    def invalid(self, step, message):
        before = deepcopy(self.vm.score), self.vm.clips.copy(), self.vm.ids.copy()
        with self.assertRaisesRegex(RequestIssue, message):
            self.vm.apply(step)
        self.assertEqual(before, (self.vm.score, self.vm.clips, self.vm.ids))

    def test_create_motif_is_detached_and_bounded(self):
        for row in ([0, 1, 35, 90], [0, 0, 60, 70], [95, 2, 70, 90],
                    [True, 1, 60, 90], [0, 2, 60, 128], [0, 1.0, 60, 80]):
            self.invalid(dict(self.theme, notes=[row]), "第 1 步.*theme.*第 1 音")
        self.invalid(dict(self.theme, notes=[]), "1–128")
        self.invalid(dict(self.theme, notes=[[0, 6, 60, 90]] * 2), "重叠")
        motif = self.vm.apply(self.theme)
        self.theme["notes"][0][2] = 42
        self.assertEqual(motif.notes[0][2], 64)
        self.assertFalse(any(self.vm.score[r] for r in ROLES))
        self.invalid(self.theme, "ID 重复")

    def test_place_reference_timing_and_tracks(self):
        self.invalid(self.a, "前面定义")
        self.vm.apply(self.theme)
        self.invalid(dict(self.a, track="piano"), "未知轨道")
        self.invalid(dict(self.a, at=-1), "起点")
        self.invalid(dict(self.a, at=64 * 12 - 95), "终点")
        self.vm.apply(dict(self.a, at=4))
        self.assertEqual(self.vm.score["upper"][0], ["mp:a:1", 1/3, .75, 64, 88, 0])
        self.invalid(dict(self.a, id="other", motif="a"), "引用.*动机")
        self.invalid(dict(self.a, id="other"), "重叠")

    def test_repeat_count_limits_and_fragment_span(self):
        self.vm.apply(self.theme)
        self.invalid(dict(self.echo, fragment="theme"), "已放置片段")
        self.vm.apply(self.a)
        for count in (-1, 0, 33, True, 1.5):
            self.invalid(dict(self.echo, count=count), "重复次数")
        self.invalid(dict(self.echo, count=8), "终点")
        clip = self.vm.apply(dict(self.echo, count=2))
        self.assertEqual((clip.start, clip.length, len(clip.notes)), (96, 192, 14))
        self.assertEqual(self.vm.score["upper"][14][1], 16)

    def test_transpose_preserves_source_and_checks_range(self):
        self.vm.apply(self.theme)
        self.vm.apply(self.a)
        self.invalid(dict(self.b, semitones=14), "第 3 步.*transpose.*音高")
        self.invalid(dict(self.b, semitones=-15), "音高")
        self.invalid(dict(self.b, semitones=True), "半音数")
        self.vm.apply(dict(self.b, semitones=-7))
        self.assertEqual([n[3] for n in self.vm.score["upper"][::7]], [64, 57])
        self.vm.apply(dict(self.a, id="kit", track="drums"))
        self.invalid(dict(self.b, id="bad", fragment="kit"), "鼓组")

    def test_dispatch_and_expansion_budget(self):
        self.invalid(dict(self.theme, op="exec"), "未登记")
        self.invalid(dict(self.theme, script="pass"), "字段")
        # Leave enough room to hit the event budget before the song boundary.
        self.vm = mp.Machine(dict(project(), **legacy(128), lengthQN=128, harmony=["N"] * 32))
        self.vm.apply(dict(self.theme, length=64, notes=[[i, 1, 66, 80] for i in range(64)]))
        self.vm.apply(self.a)
        self.invalid(dict(self.echo, count=17), "展开")
        self.invalid(dict(self.echo, count=16), "单轨")
        self.vm.apply(dict(self.echo, count=15))
        self.assertEqual(len(self.vm.score["upper"]), 1024)

    def test_polyphony_and_same_key_overlap(self):
        for i in range(9):
            self.vm.apply(dict(self.theme, id=f"m{i}", notes=[[0, 6, 60 + i, 90]]))
            step = dict(self.a, id=f"chord{i}", track="keys", motif=f"m{i}")
            if i == 8:
                self.invalid(step, "复音上限")
            else:
                self.vm.apply(step)
                self.invalid(dict(step, id="duplicate"), "重叠")


class Program(unittest.TestCase):
    def test_two_bars_to_eight_every_event(self):
        packet = program()
        frozen = deepcopy(packet)
        result = mp.execute(packet)
        self.assertEqual(frozen, packet)
        self.assertEqual(result.bpm, 96)
        self.assertEqual(result.score["lengthQN"], 32)
        self.assertFalse(any(result.score[r] for r in ROLES[1:]))
        self.assertEqual([check.status for check in result.checks], ["已满足"] * 4)
        notes = result.score["upper"]
        self.assertEqual(len(notes), 28)
        motif = packet["operations"][0]
        self.assertEqual(motif["length"], 96)
        for block, name in enumerate(("a", "a_echo", "b", "b_echo")):
            for i, (t, d, pitch, velocity) in enumerate(motif["notes"]):
                self.assertEqual(notes[block * 7 + i], [
                    f"mp:{name}:{i+1}", 8 * block + t / 12, d / 12,
                    pitch + (5 if block >= 2 else 0), velocity, 0])
        self.assertEqual(len({n[0] for n in notes}), 28)

    def test_frozen_seed_and_score_digest_in_fresh_processes(self):
        packet = program(seed=3, modern=False)
        expected = harness_replay._digest(mp.execute(packet).score)
        self.assertNotEqual(expected, harness_replay._digest(mp.execute(program()).score))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "music.program.json"
            mp.save(path, packet)
            self.assertEqual(mp.read(path), packet)
            code = ("import sys, music_program as m, harness_replay as h; "
                    "print(h._digest(m.execute(m.read(sys.argv[1])).score))")
            for seed in ("7", "219"):
                digest = subprocess.check_output(
                    [sys.executable, "-c", code, str(path)], cwd=Path(__file__).parent,
                    env=dict(os.environ, PYTHONHASHSEED=seed), text=True, timeout=55)
                self.assertEqual(digest.strip(), expected)

    def test_only_confirmed_requirements_and_explicit_limits(self):
        for text, reason in (("8小节，密度60", "density"), ("8小节，雨夜", "雨夜"),
                             ("8小节，第3小节进入弦乐", "轨道"), ("5小节", "偶数"),
                             ("速度96", "偶数"), ("8小节，保留前2小节", "preserveFirstBars")):
            with self.assertRaisesRegex(RequestIssue, reason):
                program(text=text)
        draft = sem.analyze("8小节，雨夜", suggestions=["分解和弦"])
        ref = next(i.ref for i in draft.items if i.value.text == "雨夜")
        packet = mp.compile_program(draft.decide(ref, "reject"), project())
        encoded = json.dumps(packet, ensure_ascii=False)
        self.assertNotIn("雨夜", encoded)
        self.assertNotIn("分解和弦", encoded)
        for bars in (4, 6, 64):
            result = mp.execute(program(text=f"{bars}小节，全曲单声部，写满末小节"))
            self.assertEqual(result.score["lengthQN"], bars * 4)
            self.assertEqual(len(result.score["upper"]), 7 * bars // 2)

    def test_lock_snapshots_and_failure_leave_project_untouched(self):
        doc = project()
        doc["lower"] = [["held", 2, 3, 55, 80, 0], ["unused", 7, 1, 60, 85, 0]]
        doc["locks"] = [dict(id="held", field="velocity", value=80)]
        before = deepcopy(doc)
        packet = program(doc)
        self.assertNotIn("unused", json.dumps(packet))
        result = mp.execute(packet, doc)
        self.assertEqual(result.score["lower"], [doc["lower"][0]])
        self.assertEqual(result.score["locks"], doc["locks"])
        result.score["lower"][0][3] += 1
        self.assertEqual(before, doc)
        with self.assertRaisesRegex(RequestIssue, "工程锁定"):
            mp.execute(packet, project())
        doc["upper"], doc["lower"] = doc["lower"], []
        before = deepcopy(doc)
        with self.assertRaisesRegex(RequestIssue, "第 2 步.*place.*锁定"):
            mp.execute(program(doc), doc)
        self.assertEqual(before, doc)
        doc["upper"][0][1] = 40
        with self.assertRaisesRegex(RequestIssue, "锁定音超出"):
            program(doc)

    def test_bad_packets_and_late_failures_are_atomic(self):
        doc = project()
        packet = program(doc)
        before = deepcopy(doc)
        for change in (dict(schema="v0"), dict(runtime="other"), dict(ticksPerQN=24),
                       dict(seed=False), dict(operations=[]), dict(operations=[{}] * 129),
                       dict(input=None), dict(path="ignored"), dict(operations=[None])):
            with self.assertRaises(RequestIssue):
                mp.execute(dict(packet, **change), doc)
        packet["operations"][-1]["fragment"] = "later"
        with self.assertRaisesRegex(RequestIssue, "第 5 步.*repeat.*b_echo.*later"):
            mp.execute(packet, doc)
        packet = program(doc)
        packet["operations"].append(dict(packet["operations"][1], id="bad", track="drums"))
        with self.assertRaisesRegex(RequestIssue, "第 6 步.*bad.*鼓组") as error:
            mp.execute(packet, doc)
        self.assertTrue(any(c.problem for c in error.exception.checks))
        with patch("session.review", return_value=dict(schema="concorde.lmt/1", verdict="fail")):
            with self.assertRaisesRegex(RequestIssue, "编译器"):
                mp.execute(program(doc), doc)
        self.assertEqual(doc, before)

    def test_snapshot_validates_tempo_curves_and_locked_ids(self):
        doc = project()
        doc["automation"] = {"motif": {"enabled": False, "points": [[0, 50], [1, 60]]}}
        packet = program(doc)
        self.assertEqual(mp.execute(packet, doc).score["automation"], doc["automation"])
        doc["automation"]["motif"]["enabled"] = True
        with self.assertRaisesRegex(RequestIssue, "曲线"):
            mp.execute(packet, doc)
        packet["input"]["bpm"] = 122
        with self.assertRaisesRegex(RequestIssue, "速度"):
            mp.execute(packet)
        doc["keys"] = [["mp:a:1", 8, 1, 60, 90, 0]]
        doc["locks"] = [dict(id="mp:a:1", field="pitch", value=60)]
        with self.assertRaisesRegex(RequestIssue, "第 2 步.*ID 冲突"):
            mp.execute(program(doc), doc)

    def test_bounded_json_and_project_roundtrip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "data.json"
            for raw in ('{"seed":1,"seed":2}', "not JSON", "[NaN]", "[" * 2000, " " * (mp.LIMIT+1)):
                path.write_text(raw, encoding="utf-8")
                with self.assertRaises(RequestIssue):
                    mp.read(path)
            out = mp.execute(program())
            data = dict(schema=projects.SCHEMA, score=out.score, bpm=out.bpm, modern=True,
                        control=0, mute=[False] * 6, loop=False)
            projects.save(path, data)
            self.assertEqual(projects.read(path), data)


if __name__ == "__main__":
    unittest.main()
