"""Unit and PCM contract tests. No window, device, plugin or model required."""

import struct
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from arrangement import demo, project
from audio_cache import PCM, RenderCache
from change_summary import bars, summaries
from preview_engine import monitor_mutes, playlist, position_at
from projects import SCHEMA, validate
from score_diff import ScoreDiff, merge_ranges


def note(key, beat, pitch=60, duration=1, velocity=75):
    return [key, beat, duration, pitch, velocity, 0]


class MusicalChanges(TestCase):
    def test_legacy_projects_and_variable_length_at_last_sixteenth(self):
        for beats in (16, 40, 64, 96, 256):
            score = project()
            score.pop("sections")
            score.pop("genre")
            score["lengthQN"] = beats
            score["harmony"] = ["C:maj"] * (beats // 4)
            original = {
                "schema": SCHEMA,
                "bpm": 110,
                "control": 40,
                "modern": True,
                "loop": False,
                "mute": [False] * 6,
                "score": score,
            }
            validate(original)
            changed = deepcopy(original)
            changed["score"]["upper"].append(note("last", beats - 0.25, duration=0.25))
            validate(changed)
            diff = ScoreDiff(score, changed["score"])
            self.assertEqual(diff.ranges, ((beats - 0.25, beats),))
            self.assertEqual(bars(diff.bounds), f"第 {beats // 4} 小节")

    def test_partial_bar_does_not_claim_whole_bar_transposition(self):
        a = project()
        a["bass"] = [note("root", 0), note("pickup", 3)]
        b = deepcopy(a)
        b["bass"][1][3] += 2
        self.assertNotIn("整体", summaries(ScoreDiff(a, b), a, b)[3].detail)

    def test_match_by_identity_and_compare_all_musical_fields(self):
        a = project()
        a["upper"] = [note("u", 10)]
        b = deepcopy(a)
        b["upper"] = [note("u", 12, 62, 1.5, 90)]
        diff = ScoreDiff(a, b)
        (change,) = diff.by_role["upper"]
        self.assertEqual(change.fields, ("pitch", "start", "duration", "velocity"))
        self.assertEqual(diff.ranges, ((10, 11), (12, 13.5)))
        self.assertEqual(diff.targets, [(10, 0, 60), (12, 0, 62)])
        self.assertEqual(diff.ghosts["upper", True][0][0][1], 12)
        self.assertEqual(diff.ghosts["upper", False][0][0][1], 10)
        for before in (True, False):
            self.assertEqual(diff.marks["upper", before], {"u": "modified"})
        detail = summaries(diff, a, b)[0].detail
        for fact in ("升高 2 个半音", "起音", "长短", "力度增强"):
            self.assertIn(fact, detail)

    def test_regenerated_ids_are_compared_as_multisets(self):
        a, b = project(), project()
        a["keys"] = [note("a", 0), note("b", 0), note("c", 0, 63)]
        b["keys"] = [note("x", 0), note("z", 0, 63)]
        diff = ScoreDiff(a, b)
        (removed,) = diff.by_role["keys"]
        self.assertEqual(removed.kind, "removed")
        self.assertEqual(diff.ghosts["keys", False][0][1], "removed")
        self.assertEqual(len(diff.marks["keys", True]), 1)

    def test_deletions_and_additions_across_tracks_and_navigation_wrap(self):
        a, b = project(), project()
        a["lower"] = [note("gone", 0)]
        b["drums"] = [note("kick", 8, 36), note("hat", 8, 42)]
        d = ScoreDiff(a, b)
        self.assertEqual(d.roles, {"lower", "drums"})
        self.assertEqual(d.target(0, 1, 1), (8, 5, 36))
        self.assertEqual(d.target(0, 1, -1), (8, 5, 36))
        self.assertEqual(d.target(8, 5, 1), (0, 1, 60))
        self.assertEqual(d.marks["drums", False]["kick"], "added")
        self.assertEqual(len(d.ghosts["drums", True]), 2)
        self.assertIn("鼓点更密", summaries(d, a, b)[5].short)
        self.assertIn("减少了 1 个音符", summaries(d, a, b)[1].detail)

    def test_velocity_only_and_no_false_transposition_or_emotion(self):
        a = project()
        a["bass"] = [note("a", 32), note("b", 33), note("c", 34)]
        b = deepcopy(a)
        b["bass"][0][4] += 9
        d = ScoreDiff(a, b)
        self.assertEqual(d.by_role["bass"][0].fields, ("velocity",))
        self.assertFalse(d.ghosts["bass", False])
        self.assertIn("力度增强", summaries(d, a, b)[3].detail)
        b = deepcopy(a)
        for n in b["bass"]:
            n[3] -= 2
        text = summaries(ScoreDiff(a, b), a, b)[3].detail
        self.assertIn("第 9 小节", text)
        self.assertIn("整体降低 2 个半音", text)
        b["bass"][1][3] += 2
        self.assertNotIn("整体", summaries(ScoreDiff(a, b), a, b)[3].detail)

    def test_length_change_keeps_deletions_beyond_shorter_take(self):
        a, b = project(), project()
        b["lengthQN"] = 16
        a["lower"] = [note("tail", 60)]
        for old, new, kind in ((a, b, "removed"), (b, a, "added")):
            diff = ScoreDiff(old, new)
            self.assertEqual(diff.ranges, ((60, 61),))
            self.assertEqual(diff.by_role["lower"][0].kind, kind)
            self.assertEqual(diff.target(0, 0, 1), (60, 1, 60))

    def test_regeneration_only_pairs_exact_notes_after_stable_ids(self):
        a, b = project(), project()
        a["upper"] = [note("stay", 0), note("old", 1)]
        b["upper"] = [note("new", 0), note("stay", 1)]
        changes = ScoreDiff(a, b).by_role["upper"]
        self.assertCountEqual([c.kind for c in changes], ["added", "modified", "removed"])
        self.assertEqual(next(c.fields for c in changes if c.kind == "modified"), ("start",))

    def test_empty_and_unchanged(self):
        a = demo()
        d = ScoreDiff(a, deepcopy(a))
        self.assertFalse(d.roles)
        self.assertIsNone(d.bounds)
        self.assertIsNone(d.target(0, 0, 1))
        self.assertEqual(summaries(d, a, a)[0].detail, "主旋律保持不变。")
        self.assertEqual(bars((32, 48)), "第 9–12 小节")


class Transport(TestCase):
    def test_solo_changed_and_mute_are_non_destructive(self):
        mutes = [True, False, False, False, False, False]
        manual = {"upper", "bass", "drums"}
        self.assertEqual(
            monitor_mutes(mutes, manual), [True, True, True, False, True, False]
        )
        self.assertEqual(
            monitor_mutes(mutes, manual, {"lower"}),
            [True, False, True, True, True, True],
        )
        self.assertEqual(monitor_mutes(mutes, set()), mutes)
        self.assertEqual(mutes, [True] + [False] * 5)
        self.assertEqual(manual, {"upper", "bass", "drums"})

    def test_context_merges_overlaps_clips_edges_and_keeps_gaps(self):
        for size in [16, 40, 64, 96, 256]:
            parts = [(0, 1), (2, 3), (size - 1, size)]
            self.assertEqual(merge_ranges(parts, size, 1), ((0, 4), (size - 2, size)))
            self.assertEqual(merge_ranges(parts, size, 0), tuple(parts))

    def test_switch_in_disjoint_loop_keeps_fractional_position_and_phase(self):
        spans = ((1, 2), (5, 7))
        parts = playlist(spans, 5.375, True)
        self.assertEqual(parts, ((5.375, 7), (1, 2), (5, 5.375)))
        self.assertEqual(position_at(parts, 0, 120, True), 5.375)
        self.assertEqual(position_at(parts, 0.8125, 120, True), 1)
        self.assertEqual(position_at(parts, 1.5, 120, True), 5.375)
        for elapsed in [0.1, 0.33, 1.1, 1.5, 9.2]:
            head = position_at(parts, elapsed, 120, True)
            switched = playlist(spans, head, True)
            self.assertAlmostEqual(
                position_at(switched, 0.05, 120, True),
                position_at(parts, elapsed + 0.05, 120, True),
            )

    def test_stop_and_restart_outside_selection(self):
        self.assertEqual(playlist(((4, 8),), 9, True), ((4, 8),))
        self.assertEqual(playlist(((0, 16),), 5.25, False), ((5.25, 16),))
        self.assertIsNone(position_at(((5, 7),), 1, 120, False))
        self.assertEqual(position_at(((5, 7),), 1, 120, True), 5)

    def test_exact_pcm_boundaries_for_mono_and_stereo(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "preview.wav"
            for channels in (1, 2):
                values = [i for i in range(80) for _ in range(channels)]
                pcm = PCM(channels, 10, struct.pack("<" + "h" * len(values), *values))
                pcm.write(path, 60, playlist(((1, 2), (5, 7)), 5.5, True))
                result = PCM.load(path)
                self.assertEqual(result.channels, channels)
                expected = [*range(55, 70), *range(10, 20), *range(50, 55)]
                actual = struct.unpack("<" + "h" * (30 * channels), result.data)
                self.assertEqual(list(actual[::channels]), expected)
                with self.assertRaises(ValueError):
                    pcm.write(path, 60, [(0, 9)])

    def test_mix_key_changes_and_lru_eviction(self):
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            cache = RenderCache(pool, tmp, capacity=2)
            score, mute = project(), [False] * 6
            with patch.object(cache, "_render", return_value="ok") as render:
                a = cache.request(score, 108, mute, {})
                self.assertEqual(a.result(), "ok")
                self.assertIs(a, cache.request(deepcopy(score), 108, mute, {}))
                mute[0] = True
                new = deepcopy(score)
                new["upper"].append(note("u", 0))
                for doc, tempo, rack in [
                    (score, 108, {}),
                    (score, 110, {}),
                    (new, 110, {}),
                    (new, 110, {"keys": {"preset": 2}}),
                ]:
                    cache.request(doc, tempo, mute, rack).result()
                self.assertEqual(render.call_count, 5)
                self.assertEqual(len(cache.jobs), 2)
                self.assertNotIn(a, cache.jobs.values())
                cache.clear()
                self.assertFalse(cache.jobs)

    def test_inflight_requests_coalesce_and_failures_are_retryable(self):
        unblock = Event()
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            cache = RenderCache(pool, tmp)
            args = (demo(), 108, [False] * 6, {})
            with patch.object(cache, "_render", side_effect=lambda *a: unblock.wait(3)):
                job = cache.request(*args)
                self.assertIs(job, cache.request(*args))
                unblock.set()
                self.assertTrue(job.result())
            cache.clear()
            with patch.object(cache, "_render", side_effect=[ValueError(), "retry"]):
                with self.assertRaises(ValueError):
                    cache.request(*args).result()
                self.assertEqual(cache.request(*args).result(), "retry")

    def test_shorter_take_is_silent_past_end_including_disjoint_segments(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "tail.wav"
            pcm = PCM(2, 10, b"\x01\x00" * 40)
            pcm.write(path, 60, [(1.5, 2.5), (3, 4)], timeline=4)
            self.assertEqual(PCM.load(path).data, pcm.data[-20:] + bytes(60))
            with self.assertRaises(ValueError):
                pcm.write(path, 60, [(3, 5)], timeline=4)

    def test_cross_tempo_switch_uses_beat_not_elapsed_seconds(self):
        spans = ((0, 1), (4, 6))
        pos = position_at(spans, 1.25, 72, True)
        self.assertEqual(pos, 4.5)
        parts = playlist(spans, pos, True)
        self.assertEqual(position_at(parts, 0, 144, True), 4.5)
        self.assertAlmostEqual(position_at(parts, 0.25, 144, True), 5.1)

    def test_render_uses_snapshot_and_clear_drops_queued_jobs(self):
        gate = Event()
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            cache = RenderCache(pool, tmp)
            score, mute, rack = project(), [False] * 6, {"keys": {"preset": 2}}
            pool.submit(gate.wait, 5)
            with patch.object(cache, "_render", side_effect=lambda *args: args):
                future = cache.request(score, 100, mute, rack)
                score["upper"].append(note("later", 0))
                mute[0] = True
                rack["keys"]["preset"] = 3
                gate.set()
                doc, bpm, flags, slots = future.result()
                self.assertEqual((doc["upper"], bpm, flags[0], slots["keys"]["preset"]),
                                 ([], 100, False, 2))
                gate.clear()
                pool.submit(gate.wait, 5)
                later = cache.request(score, 100, mute, rack)
                cache.clear()
                gate.set()
                self.assertTrue(later.cancelled())
