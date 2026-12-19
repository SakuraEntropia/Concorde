"""P0 regression tests. Only the transport is simulated, including on repairs."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from arrangement import project
import harness_replay as harness
import music_harness
import projects
from session import RequestIssue
from test_cloud import DRAFT, Stub
from test_contract import PROMPT, SCORE, seed


def record(client, doc=None, prompt="配乐，无鼓", **kwargs):
    return harness.record(
        client, doc or project(), prompt, "upper", (0, 64), True, 0, "配乐", 110, **kwargs
    )


class HarnessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "测试.concorde-run"
        for name in ("deepseek.Client.call", "http.client.HTTPSConnection", "socket.create_connection"):
            # Block any accidental real client or network access even while recording.
            guard = patch(name, side_effect=AssertionError(name))
            guard.start()
            self.addCleanup(guard.stop)

    def test_round_trip_is_offline_and_rechecks_the_score(self):
        class Composer(Stub):
            key = "test-secret-never-serialized"

            def call(self, payload):
                response = super().call(payload)
                if len(self.calls) == 1:
                    response.update(patches={"pluck": 46}, mix={"pluck": [-6, 0.2, 0.3]})
                return response

        client = Composer(deepcopy(DRAFT))
        source = project()
        history = [("先写一段", "保留呼吸")]
        with patch("orchestra.available", return_value=True):
            edit, run = record(client, source, history=history)
        self.assertEqual(edit.score["mix"]["pluck"], [-6, 0.2, 0.3])
        self.assertEqual(edit.plan["patches"], {"pluck": 46})
        self.assertEqual(len(run["calls"]), 3)
        # Live state and objects supplied by the provider can change after recording.
        source["harmony"].clear()
        history.clear()
        client.first["bars"].clear()
        client.calls[0]["messages"].clear()
        harness.save(self.path, run)
        text = self.path.read_text("utf-8")
        self.assertNotIn(client.key, text)
        self.assertNotIn("Authorization", text)
        self.assertIn("保留呼吸", text)
        with (
            patch("orchestra.available", side_effect=AssertionError),
            patch("music_harness.review_score", wraps=music_harness.review_score) as review,
        ):
            saved = harness.read(self.path)
            a = harness.replay(saved)
            self.assertEqual(review.call_count, 2)
            self.assertEqual(a.score, edit.score)
            self.assertEqual(a.plan, edit.plan)
            self.assertEqual(a.contract, edit.contract)
            self.assertEqual(a.role, edit.role)
            a.score["upper"].clear()
            self.assertEqual(harness.replay(saved).score, edit.score)
            self.assertEqual(saved, json.loads(text))
        self.assertEqual(len(client.calls), 3)

    def test_four_round_repair_and_selected_event(self):
        class Repair(Stub):
            def call(self, payload):
                if len(self.calls) == 2:
                    self.calls.append(payload)
                    return SCORE
                return super().call(payload)

        song, run = record(Repair(DRAFT), seed(), PROMPT)
        self.assertEqual(len(run["calls"]), 4)
        self.assertIn("format", run["calls"][2]["request"]["messages"][-1]["content"])
        self.assertEqual(harness.replay(run).score, song.score)
        ids = {n[0] for n in song.score["upper"] if 20 <= n[1] < 24}
        client = Stub(dict(events=[[20, 1, 62, 67], [22.5, 1, 65, 71]]))
        edit, run = harness.record(
            client, song.score, "只把最后一个音晚半拍", "upper", (20, 24),
            True, 100, "配乐", 108, block=ids,
        )
        self.assertEqual(run["input"]["block"], sorted(ids))
        self.assertEqual(edit.score["upper"][15][1], 22.5)
        harness.save(self.path, run)
        self.assertEqual(harness.replay_project(self.path)["score"], edit.score)

    def test_empty_selection_insert_keeps_locks_and_mix(self):
        doc = seed()
        note = doc["upper"][0]
        doc["locks"] = [dict(id=note[0], field="pitch", value=note[3])]
        doc["mix"] = {"upper": [-5, 0, 0]}
        edit, run = harness.record(
            Stub(dict(events=[[12, 1, 62, 70]])), doc, "加入一音", "upper",
            (12, 16), False, 0, "配乐", 118, block=set(),
        )
        self.assertEqual(run["input"]["block"], [])
        self.assertEqual(edit.score["mix"], doc["mix"])
        self.assertEqual(edit.score["locks"], doc["locks"])
        self.assertEqual(harness.replay(run).score, edit.score)

    def test_malformed_or_divergent_runs_fail_closed(self):
        _, original = record(Stub(DRAFT))
        for change, problem in [
            (lambda r: r.update(schema="future"), "版本"),
            (lambda r: r["calls"].pop(), "缺少第 3"),
            (lambda r: r["calls"].append(r["calls"][2]), "多余"),
            (lambda r: r["calls"].reverse(), "第 1 轮"),
            (lambda r: r["input"].update(request="改写"), "第 1 轮"),
            (lambda r: r["calls"][1]["request"].update(stream=True), "第 2 轮"),
            (lambda r: r["calls"][-1]["response"].update(extra=1), "不一致"),
            (lambda r: r["result"].update(scoreSha256="bad"), "不一致"),
            (lambda r: r["result"]["plan"].update(motif="other"), "不一致"),
            (lambda r: r["calls"][1].pop("response"), "损坏"),
        ]:
            with self.subTest(problem=problem):
                run = deepcopy(original)
                change(run)
                with self.assertRaisesRegex(harness.ReplayError, problem):
                    harness.replay(run)
        self.path.write_bytes(b'{"schema":')
        with self.assertRaises(harness.ReplayError):
            harness.replay_project(self.path)
        with patch("projects.LIMIT", 2), self.assertRaisesRegex(harness.ReplayError, "过大"):
            harness.read(self.path)

    def test_cancellation_and_rejection_do_not_create_a_result(self):
        event = threading.Event()
        event.set()
        client = Stub(DRAFT)
        with self.assertRaises(RequestIssue):
            record(client, cancel=event)
        self.assertFalse(client.calls)
        with self.assertRaises(RequestIssue):
            record(Stub({}))

    def test_track_choices_and_local_rebuild(self):
        doc = project()
        edit, run = record(None, doc, "写16小节配乐")
        self.assertEqual(run["calls"], [])
        candidate = dict(edit.score, drums=doc["drums"], keys=doc["keys"], harmony=doc["harmony"])
        run = harness.accepted(run, edit.score, candidate)
        self.assertCountEqual(run["kept"], ["drums", "keys"])
        self.assertEqual(harness.replay(run).score, candidate)
        run["kept"].clear()
        with self.assertRaises(harness.ReplayError):
            harness.replay(run)

    def test_cli_fresh_process_and_no_overwrite(self):
        script = Path(harness.__file__)
        target = self.path.with_suffix(".concorde")
        edit, run = record(Stub(DRAFT))
        harness.save(self.path, run)
        cmd = [sys.executable, str(script), "replay", str(self.path), "-o", str(target)]
        subprocess.run(cmd, check=True, capture_output=True)
        data = projects.read(target)
        self.assertEqual(data["score"], edit.score)
        self.assertEqual(data["bpm"], 110)
        self.assertNotIn("rack", data)
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(projects.read(target), data)


if __name__ == "__main__":
    unittest.main()
