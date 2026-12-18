"""Offline tests for shared time, protected events, independent takes and mix validation."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest.mock import patch

from arrangement import demo, project
from audio_cache import RenderCache
from candidate_manager import CandidateManager, CombinationEngine, identity
from compatibility_checker import check, data_error
from session import ROLES, RequestIssue
from song_form import legacy
from variation_generator import interpret, protected_notes


def session(
    doc=None,
    text="让这段音乐更加震撼，但保留原来的旋律。",
    focus="drums",
    span=(32, 48),
    control=0,
    count=3,
    protected=(),
):
    return CandidateManager(
        doc or demo(), text, focus, span, True, control, 108, count, protected
    )


class Takes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = demo()
        cls.group = session(cls.original)

    def test_independent_versions_with_real_note_and_rhythm_changes(self):
        m = deepcopy(self.group)
        self.assertEqual(list(m.versions), "A B C D".split())
        self.assertEqual(len(m.identities()), 4)
        self.assertEqual(len({v.uid for v in m.versions.values()}), 4)
        for v in m.versions.values():
            self.assertEqual(v.base_id, m.base.uid)
            self.assertEqual(v.intent.span, (32, 48))
            self.assertEqual(v.intent.bpm, 108)
            self.assertEqual(v.score["upper"], self.original["upper"])
            if v.label != "A":
                self.assertTrue(v.validation.ok)
                self.assertTrue(v.diff.roles)
                for r in ROLES:
                    self.assertEqual(
                        protected_notes(v.score, v.intent, r),
                        protected_notes(self.original, v.intent, r),
                    )
        before = deepcopy(m.versions["C"].score)
        m.versions["B"].score["upper"][0][3] = 81
        m.versions["B"].score["sections"][0]["energy"] = 35
        self.assertEqual(m.base.score, self.original)
        self.assertEqual(before, m.versions["C"].score)
        self.assertEqual(self.original, demo())

    def test_real_density_and_dynamics(self):
        def hits(k, a, b):
            return [
                n[4] for n in self.group.versions[k].score["drums"] if a <= n[1] < b
            ]

        self.assertGreater(len(hits("B", 32, 48)), len(hits("C", 32, 48)))
        self.assertGreater(len(hits("D", 44, 48)), len(hits("D", 32, 36)))
        self.assertGreater(max(hits("D", 44, 48)), max(hits("D", 32, 36)))

    def test_single_regeneration_is_independent_and_old_mix_is_stable(self):
        m = deepcopy(self.group)
        old = m.versions["D"]
        m.bookmark(old)
        draft = m.mix.choose(old, "drums")
        saved = deepcopy(draft.score)
        m.bookmark(draft)
        ids = {k: v.uid for k, v in m.versions.items()}
        new = m.regenerate("D")
        self.assertEqual(ids, {k: v.uid for k, v in m.versions.items()})
        m.versions["D"] = new
        self.assertNotIn(
            identity(new.score),
            {identity(x.score) for x in self.group.versions.values()},
        )
        self.assertEqual(m.mix.current.score, saved)
        self.assertEqual(m.mix.current.params["sources"]["drums"], ("D", old.uid))
        self.assertFalse(new.favorite)
        m.mix.choose(new, "drums")
        m.mix.restore(m.saved[draft.uid])
        self.assertEqual(m.mix.current.score, saved)
        self.assertIsNot(m.mix.current.score, m.saved[draft.uid].score)
        self.assertEqual(m.saved[old.uid].score, old.score)
        self.assertEqual(json.loads(json.dumps(new.snapshot()))["original"], m.base.uid)

    def test_only_one_result_for_exact_operation(self):
        m = session(text="第 9–10 小节贝斯上移 2 半音", focus="bass")
        self.assertEqual(list(m.versions), ["A", "B"])
        self.assertIn("精确", m.notice)
        b = m.versions["B"]
        self.assertEqual(b.diff.roles, {"bass"})
        self.assertEqual(b.intent.span, (32, 40))
        for c in b.diff.by_role["bass"]:
            self.assertEqual(c.fields, ("pitch",))
            self.assertEqual(c.new[3] - c.old[3], 2)
        with self.assertRaises(RequestIssue):
            m.regenerate("B")

    def test_only_requested_tracks_and_count(self):
        for count in (1, 2):
            m = session(count=count, text="只改鼓组", protected={"upper", "keys"})
            self.assertEqual(len(m.versions), count + 1)
            self.assertTrue(
                all(t.diff.roles == {"drums"} for t in list(m.versions.values())[1:])
            )
        with self.assertRaises(RequestIssue):
            session(text="只改鼓组", protected={"drums"})
        with self.assertRaises(RequestIssue):
            session(span=(32, 32.25), control=100)
        with self.assertRaises(RequestIssue):
            session(text="第 1–2 小节让低音有力", span=(32, 48))

    def test_locks_include_entire_note_and_partial_boundaries(self):
        d = demo()
        event = next(n for n in d["bass"] if n[1] == 36)
        d["locks"].append(dict(id=event[0], field="velocity", value=event[4]))
        original = deepcopy(d)
        m = session(d, span=(32.25, 47.75), protected={"lower"})
        self.assertEqual(d, original)
        for take in m.versions.values():
            self.assertIn(event, take.score["bass"])
            self.assertEqual(take.score["lower"], d["lower"])
            self.assertEqual(take.score["locks"], d["locks"])
            self.assertFalse(data_error(d, take.score, take.intent))
        changed = deepcopy(d)
        next(n for n in changed["bass"] if n[1] == 36)[3] += 1
        self.assertTrue(data_error(d, changed, m.base.intent))

    def test_compatible_lengths_including_final_bar(self):
        for length in (16, 80, 256):
            d = project()
            d.update(legacy(length), lengthQN=length, harmony=["C:maj"] * (length // 4))
            m = session(d, span=(length - 4, length), control=100)
            for v in m.versions.values():
                self.assertEqual(v.score["lengthQN"], length)
                self.assertEqual(v.score["sections"], d["sections"])
                self.assertTrue(all(n[1] + n[2] <= length for n in v.score["drums"]))

    def test_dense_full_length_preserves_chord_groups_through_last_bar(self):
        d = project()
        d.update(legacy(256), lengthQN=256, harmony=["A:min7"] * 64)
        m = session(d, span=(0, 256))
        self.assertEqual(len(m.versions), 4)
        notes = m.versions["D"].score["keys"]
        from collections import Counter

        self.assertLessEqual(len(notes), 1024)
        self.assertEqual(set(Counter(n[1] for n in notes).values()), {4})
        self.assertGreaterEqual(notes[-1][1], 252)

    def test_harmony_regeneration_changes_attack_times(self):
        m = session(text="只改钢琴", focus="keys", control=100)
        newer = m.regenerate("C")
        self.assertNotIn(identity(newer.score), m.identities())
        self.assertEqual(newer.diff.roles, {"keys"})

    def test_matrix_single_source_per_role_and_undo(self):
        m = self.group
        engine = CombinationEngine(m.base)
        previous = None
        for r, k in zip(ROLES, "ACCBDB", strict=True):
            previous = engine.current
            draft = engine.choose(m.versions[k], r)
        self.assertEqual(len(draft.params["sources"]), 6)
        for r, k in zip(ROLES, "ACCBDB", strict=True):
            self.assertEqual(draft.score[r], m.versions[k].score[r])
            self.assertIsNot(draft.score[r], m.versions[k].score[r])
        self.assertTrue(check(m.base.score, draft.score, m.base.intent).ok)
        self.assertEqual(engine.undo().score, previous.score)
        self.assertEqual(engine.choose(m.base).score, m.base.score)
        self.assertEqual(engine.choose(m.versions["C"]).score, m.versions["C"].score)

    def test_incompatible_sources(self):
        m = self.group
        engine = CombinationEngine(m.base)
        for source in (
            replace(m.versions["B"], base_id="unknown"),
            replace(m.versions["C"], intent=replace(m.base.intent, bpm=126)),
            replace(m.versions["D"], intent=replace(m.base.intent, span=(16, 32))),
        ):
            with self.assertRaises(RequestIssue):
                engine.choose(source, "keys")
        self.assertFalse(engine.history)

    def test_stale_locks_range_and_structure_are_blocking(self):
        base = self.group.base
        for field in (
            "length",
            "time",
            "outside",
            "harmony",
            "locks",
            "track",
            "duplicate",
            "structure",
        ):
            d = deepcopy(base.score)
            if field == "length":
                d["lengthQN"] += 4
            if field == "time":
                d["drums"][-1][1] = 64
            if field == "outside":
                d["bass"][0][4] += 1
            if field == "harmony":
                d["harmony"][0] = "E:min"
            if field == "locks":
                d["locks"].clear()
            if field == "track":
                next(n for n in d["upper"] if n[1] == 32)[4] -= 1
            if field == "duplicate":
                d["bass"][0][0] = d["upper"][0][0]
            if field == "structure":
                d["sections"][0]["name"] = "新段落"
            validation = check(base.score, d, base.intent)
            self.assertFalse(validation.ok, field)
            self.assertTrue(validation.errors, field)

    def test_check_rejects_unknown_and_compiler_failure(self):
        base = self.group.base
        with patch("compatibility_checker.review", return_value={"verdict": "unknown"}):
            self.assertFalse(check(base.score, base.score, base.intent).ok)
        with patch("compatibility_checker.review", side_effect=TimeoutError):
            self.assertFalse(check(base.score, base.score, base.intent).ok)

    def test_collisions_and_chord_advice_are_optional(self):
        base = project()
        base["upper"] = [["u", 0, 3, 72, 84, 0]]
        base["lower"] = [["l", 0, 1, 60, 72, 0]]
        intent = interpret("保留主旋律", (0, 4), "keys", 0, (), True, 108)
        d = deepcopy(base)
        d["keys"] = [["p", 1, 1, 71, 64, 0], ["p2", 3, 1, 61, 64, 0]]
        d["bass"] = [["b", 0, 1, 62, 75, 0]]
        report = check(base, d, intent)
        self.assertTrue(report.ok)
        self.assertTrue({"p", "p2", "b"} <= {v.event for v in report.advice})

    def test_adjust_is_copy_on_write_and_reversible(self):
        m = deepcopy(self.group)
        take = m.mix.choose(m.versions["B"])
        issue = next(a for a in take.validation.advice if a.suggested is not None)
        adjusted = m.mix.adjust(issue)
        self.assertNotEqual(adjusted.score, take.score)
        self.assertEqual(take.score, m.versions["B"].score)
        self.assertTrue(check(m.base.score, adjusted.score, m.base.intent).ok)
        self.assertEqual(m.mix.undo().score, take.score)
        with self.assertRaises(RequestIssue):
            m.mix.adjust(replace(issue, suggested=90))

    def test_long_stereo_prewarm_limits_memory(self):
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            cache = RenderCache(pool, tmp, 4)
            rack = {"keys": {"instrument": {"bypass": False}}}
            scores = {letter: {"lengthQN": 256, "name": letter} for letter in "ABCD"}
            with patch.object(cache, "_render", return_value="ok"):
                jobs = cache.warm_set(scores, 50, [False] * 6, rack)
                self.assertEqual(list(jobs), ["A"])
                self.assertEqual(len(cache.jobs), 1)

    def test_prewarm_bounded_and_coalesced(self):
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            cache = RenderCache(pool, tmp, 4)
            scores = {k: v.score for k, v in self.group.versions.items()}
            flags = [False] * 6
            with patch.object(cache, "_render", return_value="ok"):
                first = cache.warm_set(scores, 108, flags, {})
                for job in first.values():
                    job.result()
                current = cache.warm_set({"M": project(), **scores}, 108, flags, {})
                self.assertEqual(len(cache.jobs), 4)
                self.assertIs(current["B"], first["B"])
                self.assertNotIn("D", current)
                flags[1] = True
                self.assertIsNot(
                    cache.warm_set(scores, 108, flags, {})["A"], first["A"]
                )


if __name__ == "__main__":
    unittest.main()
