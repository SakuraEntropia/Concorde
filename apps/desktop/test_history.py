"""Invariant tests for saved and temporary histories. No GUI or network."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import projects
from arrangement import demo, project
from candidate_manager import CandidateManager
from history_session import HistorySession
from music_comparison import Comparison
from recommendation_engine import measures, recommendations
from region_merge import describe_splice, merge, seam_warning
from session import ROLES, RequestIssue
from snapshot_store import SnapshotStore
from song_form import legacy
from version_manager import VersionGraph, encode


def state(score=None):
    return dict(
        schema=projects.SCHEMA,
        score=score or demo(),
        bpm=108,
        modern=True,
        loop=False,
        mute=[False] * 6,
        rack={},
        control=20,
    )


def plugin():
    return {
        "keys": {
            "instrument": dict(
                path="test.vst3", name="Piano", state="AA==", bypass=False
            )
        }
    }


class History(unittest.TestCase):
    def test_scene_cards_survive_compaction_without_changing_earlier_versions(self):
        from music_translator import translate
        original = state()
        graph = VersionGraph.open(original)
        root = graph.head
        plan = translate("纪录片，第12秒开始旁白，第24秒进鼓。", project=original["score"])
        current = dict(original, music_ir=plan.packet())
        leaf = graph.ensure(current)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "scene.concorde"
            projects.save(path, graph.document(current))
            restored = projects.read(path)
        self.assertEqual(restored["music_ir"], plan.packet())
        reopened = VersionGraph.open(restored)
        self.assertNotIn("music_ir", reopened.state(root))
        self.assertEqual(reopened.state(leaf)["music_ir"], plan.packet())

    def test_recovery_notice_leaves_copies_unopened(self):
        for count in (0, 2):
            desk = HistorySession()
            desk.root = Mock()
            desk.status = "模型状态"
            desk.snapshot = state
            with patch("history_session.recoveries", return_value=[Path("copy")] * count), \
                    patch("projects.read", side_effect=AssertionError):
                desk.init_versions()
                self.addCleanup(desk.recovery.close)
                if count:
                    self.assertIn("2 份恢复副本", desk.status)
                else:
                    self.assertEqual(desk.status, "模型状态")

    def test_restore_retains_each_child_and_creates_siblings(self):
        data = state()
        graph = VersionGraph.open(data)
        base = graph.head
        left = graph.capture(dict(data, bpm=102), "温柔钢琴")
        first = graph.capture(dict(data, bpm=92), "慢一点")
        current = graph.checkout(left)
        right = graph.capture(dict(current, bpm=124), "另一条路")
        self.assertEqual(graph.nodes[first]["parent"], left)
        self.assertEqual(graph.nodes[right]["parent"], left)
        self.assertEqual(graph.state(first)["bpm"], 92)
        self.assertEqual(graph.state(base)["bpm"], 108)
        self.assertEqual(len(graph.nodes), 4)

    def test_state_and_metadata_are_independent(self):
        data = state()
        graph = VersionGraph.open(data)
        data["score"]["upper"][0][3] += 5
        changed = graph.state(graph.head)
        changed["score"]["upper"].clear()
        self.assertEqual(graph.state(graph.head)["score"], demo())
        graph.edit(graph.head, name="方向", memo="动机", favorite=True)
        payload = graph.document(data)
        payload["history"]["nodes"][0]["memo"] = "覆盖"
        self.assertEqual(graph.nodes[graph.head]["memo"], "动机")

    def test_old_project_and_round_trip(self):
        old = state()
        old["score"].pop("sections")
        old["score"].pop("genre")
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "old.concorde"
            p.write_bytes(encode(old))
            opened = projects.read(p)
            graph = VersionGraph.open(opened)
            self.assertEqual(len(graph.nodes), 1)
            self.assertNotIn("history", json.loads(p.read_bytes()))
            newer = dict(opened, rack=plugin(), trackLocks=["keys"], bpm=128, loop=True)
            leaf = graph.capture(
                newer,
                "收藏的开头",
                favorite=True,
                memo="喜欢这个音色。",
            )
            projects.save(p, graph.document(newer))
            with patch("plugin_host.run") as run:
                reopened = VersionGraph.open(projects.read(p))
                run.assert_not_called()
            self.assertEqual(reopened.nodes, graph.nodes)
            self.assertEqual(reopened.head, leaf)
            self.assertEqual(reopened.state(leaf), newer)
            self.assertEqual(reopened.ensure(newer), leaf)
            self.assertEqual(len(reopened.nodes), 2)

    def test_current_parts_are_stored_once_and_requests_are_excluded(self):
        data = dict(state(), rack=plugin(), prompt="test-private-request",
                    last_run={"turns": ["test-private-request"]})
        data["score"].update(
            performance={"timing": 6, "legato": False, "pedal": True},
            mix={"keys": [-3, .1, .2]}, automation={}, keyAreas=[[0, 4, "G:maj"]],
        )
        graph = VersionGraph.open(data)
        parent = graph.head
        child = graph.capture(dict(data, bpm=111), "已收藏", favorite=True)
        graph.checkout(parent)
        self.assertEqual(graph.ensure(dict(data, bpm=111)), child)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "private.concorde"
            projects.save(path, graph.document(dict(data, bpm=111)))
            raw = path.read_text(encoding="utf8")
            self.assertNotIn("test-private-request", raw)
            self.assertEqual(raw.count("test.vst3"), 1)
            self.assertEqual(len(json.loads(raw)["history"]["objects"]), 1)
            restored = VersionGraph.open(projects.read(path))
            self.assertEqual(restored.state(child)["score"], data["score"])
            self.assertEqual(restored.nodes, graph.nodes)

    def test_preview_migration_drops_request_and_nested_params(self):
        data = state()
        graph = VersionGraph.open(data)
        legacy = graph.document(data)
        legacy["history"]["schema"] = "concorde.history/1"
        legacy["history"]["nodes"][0].update(
            name="版本 · fake-private", prompt="fake-private", memo="保留备注",
            params={"request": {"turns": ["fake-private"]}},
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "preview.concorde"
            path.write_bytes(encode(legacy))
            opened = projects.read(path)
            self.assertEqual(path.read_bytes(), encode(legacy))
            graph = VersionGraph.open(opened)
            self.assertEqual(graph.nodes[graph.head]["memo"], "保留备注")
            projects.save(path, graph.document(opened))
            self.assertNotIn(b"fake-private", path.read_bytes())

    def test_corrupt_compact_reference_and_hidden_plugin_are_rejected(self):
        data = state()
        graph = VersionGraph.open(data)
        root = graph.head
        graph.capture(dict(data, rack=plugin()), "带插件")
        graph.checkout(root)
        with TemporaryDirectory() as folder, patch("plugin_host.run") as host:
            path = Path(folder) / "damaged.concorde"
            projects.save(path, graph.document(data))
            raw = json.loads(path.read_bytes())
            raw["score"]["upper"][0][4] -= 1
            path.write_bytes(encode(raw))
            with self.assertRaises(ValueError):
                projects.read(path)
            doc = graph.document(data)
            history = doc["history"]
            refs = history["nodes"][1]["refs"]
            rack = history["objects"].pop(refs["rack"])
            rack["keys"]["instrument"]["path"] = "unknown.exe"
            from version_manager import digest
            refs["rack"] = digest(rack)
            history["objects"][refs["rack"]] = rack
            with self.assertRaises(ValueError):
                projects.validate(doc)
            host.assert_not_called()

    def test_failed_checkpoint_retries_same_token_and_freezes_score(self):
        with TemporaryDirectory() as folder:
            data = state()
            graph = VersionGraph.open(data)
            store = SnapshotStore(folder)
            with patch("snapshot_store.write", side_effect=OSError("disk")):
                store.checkpoint(data, graph, 1)
                with self.assertRaises(OSError):
                    store.job.result(timeout=10)
            store.checkpoint(data, graph, 1)
            data["score"]["drums"].clear()
            graph.edit(graph.head, memo="稍后")
            store.close()
            restored = projects.read(store.path)
            self.assertEqual(restored["score"], demo())
            self.assertFalse(restored["history"]["nodes"][0]["memo"])

    def test_plugin_trust_is_explicit(self):
        s = HistorySession()
        s.root = None
        data = dict(state(), rack=plugin())
        with patch(
            "history_session.confirm_rack", side_effect=[None, False, True]
        ) as ask:
            self.assertIsNone(s.trusted(data))
            self.assertEqual(s.trusted(data)["rack"], {})
            self.assertEqual(s.trusted(data)["rack"], plugin())
            self.assertEqual(ask.call_count, 3)

    def test_corruption_fails_closed(self):
        data = state()
        g = VersionGraph.open(data)
        g.capture(dict(data, bpm=129), "新方向")
        for problem in (
            "head",
            "schema",
            "cycle",
            "orphan",
            "id",
            "content",
            "missing",
            "extra",
            "fields",
            "date",
        ):
            doc = g.document(data)
            graph = doc["history"]
            root, child = graph["nodes"]
            if problem == "head":
                graph["head"] = "missing"
            if problem == "schema":
                graph["schema"] = "concorde.history/5"
            if problem == "cycle":
                child["parent"] = child["id"]
            if problem == "orphan":
                child["parent"] = "unknown"
            if problem == "id":
                child["id"] = root["id"]
            if problem == "content":
                graph["objects"][root["refs"]["upper"]][0][3] += 1
            if problem == "missing":
                graph["objects"].pop(child["refs"]["settings"])
            if problem == "extra":
                graph["objects"]["extra"] = []
            if problem == "fields":
                child["name"] = 45
            if problem == "date":
                child["created"] = "???"
            with self.assertRaises(ValueError, msg=problem):
                projects.validate(doc)

    def test_atomic_save_failure_keeps_file(self):
        data = state()
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "song.concorde"
            projects.save(p, data)
            initial = p.read_bytes()
            with patch("projects.os.replace", side_effect=OSError("storage")):
                with self.assertRaises(OSError):
                    projects.save(p, dict(data, bpm=113))
            self.assertEqual(p.read_bytes(), initial)
            self.assertEqual(list(p.parent.iterdir()), [p])

    def test_recovery_retains_working_edits_without_new_node(self):
        with TemporaryDirectory() as tmp:
            s = SnapshotStore(tmp)
            data = state()
            g = VersionGraph.open(data)
            changed = deepcopy(data)
            changed["score"]["upper"][0][3] += 2
            s.checkpoint(changed, g, 1)
            s.close()
            reopened = projects.read(s.path)
            self.assertEqual(reopened["score"], changed["score"])
            graph = VersionGraph.open(reopened)
            self.assertEqual(graph.state(graph.head)["score"], data["score"])
            self.assertEqual(len(graph.nodes), 1)
            graph.ensure(reopened)
            self.assertEqual(len(graph.nodes), 2)

    def test_abrupt_process_exit_leaves_valid_recovery(self):
        import subprocess
        import sys

        script = """
import os,sys
from version_manager import VersionGraph
from snapshot_store import SnapshotStore
from test_history import state
g=VersionGraph.open(state())
g.capture(dict(state(),bpm=92),"Slower")
store=SnapshotStore(sys.argv[1])
store.checkpoint(dict(state(),bpm=95),g,1)
store.job.result(timeout=15)
os._exit(23)
"""
        with TemporaryDirectory() as folder:
            run = subprocess.run(
                [sys.executable, "-c", script, folder],
                cwd=Path(__file__).parent,
                timeout=25,
            )
            self.assertEqual(run.returncode, 23)
            recovered = projects.read(next(Path(folder).glob("*.concorde")))
            graph = VersionGraph.open(recovered)
            self.assertEqual(graph.state(graph.head)["bpm"], 92)
            self.assertEqual(recovered["bpm"], 95)
            self.assertEqual(len(graph.nodes), 2)

    def test_recovery_retire_is_ordered(self):
        with TemporaryDirectory() as tmp:
            s = SnapshotStore(tmp)
            data = state()
            g = VersionGraph.open(data)
            s.checkpoint(data, g, 1)
            path = s.path
            s.retire()
            s.checkpoint(data, g, 1)
            s.close()
            self.assertFalse(path.exists())
            self.assertTrue(s.path.exists())

    def test_leaf_deletion_collects_only_unused_objects(self):
        data = state()
        g = VersionGraph.open(data)
        root = g.head
        initial = len(g.objects)
        leaf = g.capture(dict(data, bpm=99), "另一版")
        for uid in (root, leaf):
            with self.assertRaises(ValueError):
                g.remove_leaf(uid)
        g.checkout(root)
        g.remove_leaf(leaf)
        self.assertEqual(len(g.objects), initial)
        self.assertEqual(g.state(root)["score"], data["score"])

    def test_shared_track_storage(self):
        data = state()
        g = VersionGraph.open(data)
        for i in range(100):
            g.capture(dict(data, bpm=80 + i), "速度")
        self.assertLess(len(encode(g.payload())), len(encode(data)) * 101 * 0.3)
        self.assertEqual(len({n["refs"]["upper"] for n in g.nodes.values()}), 1)

    def test_compare_different_lengths_and_configs(self):
        left = state()
        short = project()
        short.update(legacy(16), lengthQN=16, harmony=["C:maj"] * 4)
        right = dict(state(short), bpm=96, rack=plugin())
        c = Comparison(left, right)
        self.assertEqual(c.length, 16)
        self.assertTrue(all(b <= 16 for a, b in c.ranges))
        self.assertTrue(any("Piano" in x for x in c.lines))
        self.assertTrue(any("段落不同" in x for x in c.lines))


class Regions(unittest.TestCase):
    def test_boundaries_sustains_locks_and_other_roles(self):
        target = project()
        target["upper"] = [
            ["lead", 3, 2, 70, 80, 0],
            ["a", 5, 1, 65, 95, 0],
            ["L", 6, 1, 68, 83, 0],
            ["tail", 7, 2, 69, 76, 0],
        ]
        target["locks"] = [dict(id="L", field="pitch", value=68)]
        original = deepcopy(target)
        source = project()
        source["upper"] = [
            ["u", 4, 1, 55, 60, 0],
            ["a", 5, 1, 66, 95, 0],
            ["v", 6, 1, 73, 83, 0],
            ["w", 7, 1, 73, 83, 0],
        ]
        source["lower"] = [["lo", 4, 1, 44, 95, 0]]
        result, intent, skipped = merge(
            target, source, (4, 8), ("upper", "lower"), protected={"lower"}
        )
        report = " ".join(describe_splice(original, result, source, intent, skipped))
        self.assertIn("保留锁定 1、跨界 2", report)
        self.assertIn("跳过 3", report)
        self.assertEqual(skipped, 3)
        self.assertEqual(result["upper"][1][3], 66)
        result["upper"][1][3] = 65
        self.assertEqual(result, original)
        self.assertEqual(target, original)

    def test_crossing_source_does_not_erase_existing_short_notes(self):
        old = project()
        old["upper"] = [["a", 4, 1, 68, 92, 0], ["b", 6, 1, 72, 90, 0]]
        source = project()
        source["upper"] = [["c", 3, 2, 60, 80, 0], ["d", 6, 1, 71, 82, 0]]
        changed, _, skipped = merge(old, source, (4, 8), ("upper",))
        self.assertEqual(skipped, 1)
        self.assertEqual(changed["upper"][0], old["upper"][0])
        self.assertEqual(changed["upper"][1][3], 71)
        source["keys"] = [["tail", 3, 2, 61, 64, 0]]
        self.assertIn("延音", seam_warning(source, (4, 8)))

    def test_region_rest_does_not_touch_unselected_tracks(self):
        old = demo()
        source = deepcopy(old)
        source["drums"] = []
        result, _, _ = merge(old, source, (32, 40), ("drums",))
        self.assertEqual(
            result["drums"], [n for n in old["drums"] if not 32 <= n[1] < 40]
        )
        self.assertEqual(result["keys"], old["keys"])

    def test_duplicate_ids_outside_and_partial_chord_plan(self):
        old = project()
        old["upper"] = [["same", 0, 1, 67, 85, 0]]
        source = project()
        source["keys"] = [["same", 5, 1, 63, 93, 0]]
        source["harmony"][1] = "F:maj"
        partial, _, _ = merge(old, source, (5, 7), ("keys",))
        self.assertNotEqual(partial["keys"][0][0], "same")
        self.assertEqual(merge(old, source, (5, 7), ("keys",))[0], partial)
        self.assertEqual(partial["harmony"], old["harmony"])
        whole, _, _ = merge(old, source, (4, 8), ("keys",))
        self.assertEqual(whole["harmony"], old["harmony"])
        projects.validate(state(whole))

    def test_selected_notes_keep_every_other_note(self):
        old = demo()
        source = deepcopy(old)
        wanted = set()
        for n in source["upper"]:
            if 32 <= n[1] < 36:
                n[3] -= 2
                if len(wanted) < 2:
                    wanted.add(n[0])
        merged, _, _ = merge(old, source, (32, 36), ["upper"], note_ids=wanted)
        changes = Comparison(state(old), state(merged)).diff.by_role["upper"]
        self.assertEqual({c.new[0] for c in changes}, wanted)
        self.assertEqual(len(changes), 2)

    def test_unselected_note_cannot_be_erased(self):
        old = project()
        old["bass"] = [["a", 4, 1, 46, 90, 0], ["b", 5, 1, 42, 85, 0]]
        source = deepcopy(old)
        source["bass"] = [["a", 5, 1, 50, 88, 0]]
        with self.assertRaises(RequestIssue):
            merge(old, source, (4, 8), ["bass"], note_ids={"a"})
        self.assertEqual(len(old["bass"]), 2)

    def test_invalid_and_unavailable_regions(self):
        old = demo()
        for span in ((-1, 2), (0, 65), (1.1, 4), (4, 4)):
            with self.assertRaises(RequestIssue):
                merge(old, old, span, ROLES)
        with self.assertRaises(RequestIssue):
            merge(old, old, (0, 4), ["keys"], protected=["keys"])

    def test_recommendations_are_reproducible(self):
        data = demo()
        m = CandidateManager(
            data, "更加震撼，保留主旋律", "drums", (32, 48), True, 20, 108, 3
        )
        tags = recommendations(m)
        self.assertEqual(set(tags), set("BCD"))
        metrics = {k: measures(data, v) for k, v in list(m.versions.items())[1:]}
        for k in tags:
            self.assertEqual(metrics[k]["melody"], metrics[k]["total"])
            self.assertIn("平均力度", tags[k][0][1])
            self.assertIn("规则提示", tags[k][0][1])
            self.assertTrue(any("保留原旋律" in title for title, why in tags[k]))
            for title, why in tags[k]:
                if title == "音符最密":
                    self.assertEqual(
                        metrics[k]["density"],
                        max(v["density"] for v in metrics.values()),
                    )
                    self.assertIn(str(metrics[k]["density"]), why)
        self.assertEqual(data, demo())


if __name__ == "__main__":
    unittest.main()
