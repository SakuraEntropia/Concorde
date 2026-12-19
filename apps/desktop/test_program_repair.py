"""P8: compare real score execution (including compiler review) to the full oracle."""

from copy import deepcopy
from statistics import median
from time import perf_counter
import unittest
from unittest.mock import Mock, patch

import music_program as mp
import program_repair as repair
from session import RequestIssue
from test_music_program import program
from test_music_operators import examples

MIDDLE = repair.Selection("keys", (16, 32))


def song(bars=12):
    p = program(text=f"{bars}小节，速度96，钢琴开头，全程无鼓。")
    return repair.density(p, repair.Selection("keys", (0, bars * 4)), 2)


class Repair(unittest.TestCase):
    def setUp(self):
        self.project = object()
        self.packet = song()
        self.base = repair.execute(self.packet, project=self.project)
        self.live = self.base.result.score
        self.edit = repair.density(self.packet, MIDDLE, 4)

    def preview(self, selection=MIDDLE):
        return repair.preview(self.base.revision, self.edit, self.live, project=self.project,
                              selection=selection, bpm=96, modern=True)

    def test_exact_window_locks_crossing_notes_and_manual_edits(self):
        for key, _, _, pitch, *_ in self.live["upper"]:
            self.live["locks"].append(dict(id=key, field="pitch", value=pitch))
        self.live["keys"].extend([["left", 15, 2, 51, 76, 0], ["right", 31, 3, 55, 72, 0]])
        self.live["keys"].sort(key=lambda n: n[1])
        self.live["keys"][0][4] = 103
        self.live["keys"].insert(1, ["chord", 0, 1, 70, 80, 0])
        self.live["bass"].append(["manual", 16, 18, 45, 88, 0])
        self.live["harmony"][5] = "C:maj"
        self.live["automation"] = {"tension": dict(enabled=True, points=[[0, 0], [.5, 80], [1, 30]])}
        before = deepcopy(self.live)
        with patch.dict(mp.OPERATIONS, repeat=Mock(side_effect=AssertionError)):
            preview = self.preview()
        self.assertEqual(before, self.live)
        stats = preview.run.stats
        self.assertEqual(stats.affected, len(preview.changes))
        self.assertEqual(stats.affected, 12)
        self.assertEqual(stats.windows, tuple((f"p8_keys_bar{i}", "keys", (i-1)*48, i*48)
                                              for i in range(5, 9)))
        self.assertEqual(len(stats.hits), 14)
        self.assertIn("theme", stats.hits)
        self.assertEqual(stats.fallback, "")
        candidate = preview.result().score
        self.assertEqual({k: v for k, v in candidate.items() if k != "keys"},
                         {k: v for k, v in before.items() if k != "keys"})
        self.assertEqual([n for n in candidate["keys"] if not MIDDLE.contains(("keys", n))],
                         [n for n in before["keys"] if not MIDDLE.contains(("keys", n))])
        candidate["upper"].clear()
        args = dict(project=self.project, selection=MIDDLE, bpm=96, modern=True)
        self.assertEqual(preview.adopt(self.live, **args).score["upper"], before["upper"])
        self.live["bass"][0][4] += 1
        with self.assertRaisesRegex(RequestIssue, "重新预览"):
            preview.adopt(self.live, **args)

    def test_manual_conflict_lock_scope_and_collision(self):
        for scope in (repair.Selection("lower", MIDDLE.span), repair.Selection("keys", (16, 31)),
                      repair.Selection("keys", MIDDLE.span, "mp:p8_keys_bar5:2")):
            with self.assertRaisesRegex(RequestIssue, "选区"):
                self.preview(scope)
        note = self.live["keys"][9]
        self.live["locks"].append(dict(id=note[0], field="velocity", value=note[4]))
        with self.assertRaisesRegex(RequestIssue, "已锁定"):
            self.preview()
        self.live["locks"].clear()
        note[4] += 1
        with self.assertRaisesRegex(RequestIssue, "人工编辑"):
            self.preview()
        note[4] -= 1
        self.live["keys"].insert(8, ["cross", 15, 2, 60, 77, 0])
        with self.assertRaisesRegex(RequestIssue, "重叠"):
            self.preview()

    def test_old_and_new_event_extents(self):
        self.edit = deepcopy(self.packet)
        self.edit["operations"].append(dict(op="create_motif", id="held", length=48,
                                            notes=[[0, 48, 52, 77]]))
        self.edit["operations"].append(dict(op="place", id="long", track="keys", at=360, motif="held"))
        with self.assertRaisesRegex(RequestIssue, "跨越"):
            self.preview()
        self.base = repair.execute(self.edit, project=self.project)
        self.live = self.base.result.score
        self.edit = self.packet
        with self.assertRaisesRegex(RequestIssue, "跨越"):
            self.preview()

    def test_move_and_delete_and_detached_cache(self):
        args = dict(project=self.project, previous=self.base.revision)
        self.base.result.trace[-1]["events"].clear()
        self.base.result.score["upper"].clear()
        revised = self.base.revision.packet()
        revised["operations"].pop()
        revised["operations"][-1]["at"] += 12
        run = repair.execute(revised, **args)
        self.assertEqual(run.result, mp.execute(revised))
        self.assertEqual(run.stats.recomputed, ("p8_keys_bar11",))
        self.assertEqual(run.stats.affected, 4)
        self.assertIsNone(run.changes["mp:p8_keys_bar12:2"][1])
        old, new = run.changes["mp:p8_keys_bar11:1"]
        self.assertEqual((old[1][1], new[1][1]), (40, 41))
        replay = repair.execute(self.packet, **args)
        self.assertEqual(replay.result, mp.execute(self.packet))
        self.assertEqual(replay.stats.affected, 0)

    def test_hard_constraints_on_manual_overlay_and_no_op(self):
        self.edit = self.packet
        with self.assertRaisesRegex(RequestIssue, "没有可采纳"):
            self.preview().adopt(self.live, project=self.project, selection=MIDDLE, bpm=96, modern=True)
        self.live["drums"] = [["manual", 2, 1, 40, 72, 0]]
        with self.assertRaisesRegex(RequestIssue, "鼓"):
            self.preview()

    def test_shared_motif_and_clean_full_result(self):
        self.assertEqual(self.preview().result(), mp.execute(self.edit))
        self.edit = deepcopy(self.packet)
        theme = next(o for o in self.edit["operations"] if o["id"] == "theme")
        theme["notes"][0][2] += 1
        self.edit["operations"].append(dict(op="place", id="also", motif="theme", track="lower", at=0))
        base = deepcopy(self.edit)
        next(o for o in base["operations"] if o["id"] == "theme")["notes"][0][2] -= 1
        initial = repair.execute(base, project=self.project)
        run = repair.execute(self.edit, project=self.project, previous=initial.revision)
        self.assertEqual(run.result, mp.execute(self.edit))
        self.assertEqual(run.stats.recomputed, ("theme", "a", "a_echo", "b", "b_echo", "also"))
        self.assertEqual(run.stats.affected, 7)
        self.assertEqual(run.result.score["keys"], initial.result.score["keys"])
        with self.assertRaisesRegex(RequestIssue, "选区"):
            self.preview(repair.Selection("upper", (0, 48)))

    def test_all_operators_and_partial_reads(self):
        for packet in examples():
            first = repair.execute(packet, project=self.project)
            again = repair.execute(packet, project=self.project, previous=first.revision)
            self.assertEqual(again.result, mp.execute(packet))
            self.assertFalse(again.stats.recomputed)
            packet["operations"][0]["notes"][0][3] += 1
            run = repair.execute(packet, project=self.project, previous=first.revision)
            self.assertEqual(run.result, mp.execute(packet))
            if packet["operations"][2]["op"] in ("augment", "rhythm_variation"):
                self.assertEqual(run.stats.hits, ("d", "e") if len(packet["operations"]) == 6
                                 else ("c", "d"))

    def test_parameter_and_project_invalidation(self):
        for field, value, reason in (("seed", 5, "种子"), ("modern", False, "执行参数"),
                                     ("project", object(), "工程"), ("rules", "future", "规则"),
                                     ("curve", 99, "曲线")):
            pkt = deepcopy(self.packet)
            args = dict(project=self.project, previous=self.base.revision)
            if field == "seed":
                pkt["seed"] = value
            elif field == "modern":
                pkt["input"]["modern"] = value
            elif field == "curve":
                pkt["input"]["fixed"]["automation"] = {
                    "motif": dict(enabled=True, points=[[0, 0], [1, value]])}
            else:
                args[field] = value
            run = repair.execute(pkt, **args)
            self.assertFalse(run.stats.hits)
            self.assertIn(reason, run.stats.fallback)
            self.assertEqual(run.result, mp.execute(pkt))
        with patch.dict(mp.OPERATIONS, future=lambda: None):
            run = repair.execute(self.packet, project=self.project, previous=self.base.revision)
            self.assertIn("读取范围", run.stats.fallback)
            self.assertFalse(run.stats.hits)

    def test_reject_invalid_inputs_and_stale_global_checks(self):
        args = dict(project=self.project, previous=self.base.revision)
        for mutation in ("duplicate", "float", "forward", "collision", "forbidden"):
            p = deepcopy(self.packet)
            ops = p["operations"]
            if mutation == "duplicate":
                ops.append(ops[-1])
            elif mutation == "float":
                ops[-1]["at"] = float(ops[-1]["at"])
            elif mutation == "forward":
                ops.insert(0, ops.pop())
            elif mutation == "forbidden":
                ops[-1]["track"] = "drums"
            else:
                ops[6]["at"] = 48  # a new write collides with the following cached hit
            with self.assertRaises(RequestIssue, msg=mutation):
                repair.execute(p, **args)
        with patch("session.review", return_value=dict(schema="concorde.lmt/1", verdict="fail")):
            with self.assertRaisesRegex(RequestIssue, "编译器"):
                repair.execute(self.packet, **args)
        self.edit["input"]["intent"]["forbidden"] = []
        with self.assertRaisesRegex(RequestIssue, "意图"):
            self.preview()
        self.assertEqual(repair.execute(self.packet, **args).result, mp.execute(self.packet))


def benchmark(repeats=7):
    """Alternate order, same warm revision, real Node checks on every pass."""
    for bars in (8, 32, 64):
        project = object()
        packet = song(bars)
        edited = repair.density(packet, MIDDLE, 4)
        base = repair.execute(packet, project=project)
        timings = {"full": [], "incremental": []}
        reference = []
        stages = {"full": [], "incremental": []}
        for i in range(repeats):
            for mode in (("full", "incremental") if i % 2 else ("incremental", "full")):
                start = perf_counter()
                run = repair.execute(edited, project=project,
                                     previous=base.revision if mode == "incremental" else None)
                timings[mode].append((perf_counter() - start) * 1000)
                stages[mode].append(run.stats.steps_ms)
                if mode == "incremental":
                    inc = run
                else:
                    full = run
            start = perf_counter()
            expected = mp.execute(edited)
            reference.append((perf_counter() - start) * 1000)
            assert inc.result == full.result == expected
        print(f"{bars} bars  hits={len(inc.stats.hits)}  rerun={len(inc.stats.recomputed)}"
              f"  events={inc.stats.affected}  full/inc steps ms={median(stages['full']):.3f}/"
              f"{median(stages['incremental']):.3f}  total ms={median(timings['full']):.2f}/"
              f"{median(timings['incremental']):.2f}  original ms={median(reference):.2f}")


if __name__ == "__main__":
    benchmark()
