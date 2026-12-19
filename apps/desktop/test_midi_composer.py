"""The real model boundary, with deterministic choices for offline CI."""
from copy import deepcopy
import json
import threading
import unittest
from unittest.mock import patch

import arrangement
import deepseek
from edit_contract import TrackIssue
import harness_replay as harness
import local_midi
import semantic_intent
from session import ROLES, RequestIssue
from song_form import AUTO


class Fixture:
    model = local_midi.MODELS["v3"]
    local_midi = True

    def __init__(self, pick=0):
        self.pick = pick
        self.calls = []

    def call(self, packet, **kwargs):
        self.calls.append(packet)
        outputs, scores = [], []
        for job in packet["jobs"]:
            outputs.append(json.dumps(dict(op="add", notes=[
                [r, t, ps[-1], d, vs[-1]] for r, t, ps, d, vs in job["slots"]
            ])) if "slots" in job else None)
            scores.append([0 if i == self.pick else -1 for i in range(len(job["choices"]))])
        return dict(scores=scores, generated=outputs, sha256=local_midi.checksum(self.model))


class Composer(unittest.TestCase):
    def setUp(self):
        self.doc = arrangement.project()
        self.doc["upper"] = [["a", 1/480, 1/480, 63, 84, 0], ["b", 1, 1, 69, 70, 0]]
        self.doc["locks"] = [dict(id="b", field="pitch", value=69)]
        self.doc["mix"] = {"upper": [-6, 0, 0]}
        self.source = deepcopy(self.doc)

    def edit(self, client, q, **params):
        return harness.record(client, self.doc, q, "upper", (0,4), True, 0, AUTO, 92, **params)

    def test_one_tick_change_and_replay(self):
        engine = Fixture()
        result, run = self.edit(engine, "推迟1tick", block={"a"})
        req = engine.calls[0]["jobs"][0]
        self.assertEqual(json.loads(req["prompt"])["ppq"], 480)
        self.assertEqual(json.loads(req["choices"][0])["notes"][0][1:4], [2,63,1])
        self.assertEqual(result.score["upper"][0][1], 2/480)
        self.assertEqual(self.source, self.doc)
        with patch("local_midi.Client.call", side_effect=AssertionError):
            self.assertEqual(harness.replay(json.loads(json.dumps(run))).score, result.score)
        run["calls"][0]["response"]["sha256"] = "different"
        with self.assertRaises(harness.ReplayError):
            harness.replay(run)

    def test_suggestions_follow_scores(self):
        self.doc["upper"][0][2] = 0.5
        a, _ = self.edit(Fixture(0), "给点建议", suggest=True)
        b, _ = self.edit(Fixture(1), "给点建议", suggest=True)
        self.assertNotEqual(a.score, b.score)
        for e in (a, b):
            self.assertEqual(e.score["mix"], self.doc["mix"])
            self.assertEqual(e.score["upper"][1], self.doc["upper"][1])
            self.assertEqual(e.score["upper"][0][1], 1/480)
            e.contract.verify(self.doc, e.score)

    def test_all_tracks_and_unauthorized_response(self):
        client = Fixture()
        self.doc = arrangement.project()
        result, run = self.edit(client, "写8小节电影配乐")
        self.assertEqual({s[0] for batch in client.calls for j in batch["jobs"] for s in j["slots"]},
                         set(range(len(ROLES))))
        self.assertEqual(harness.replay(run).score, result.score)
        res = run["calls"][0]["response"]
        res["generated"][0] = '{"op":"add","notes":[[7,0,0,0,127]]}'
        with self.assertRaises(harness.ReplayError):
            harness.replay(run)

    def test_no_fallback_and_cancel(self):
        client = Fixture()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(RequestIssue):
            self.edit(client, "选区柔和一点", block={"a"}, cancel=cancel)
        self.assertFalse(client.calls)
        with patch.object(client, "call", side_effect=RequestIssue("模型离线")):
            with self.assertRaisesRegex(RequestIssue, "模型离线"):
                self.edit(client, "写4小节配乐")
        self.assertEqual(self.source, self.doc)

    def test_confirmed_cue_preserves_constraints_and_uses_no_api_history(self):
        client = Fixture()
        draft = semantic_intent.analyze(
            "8小节配乐，速度80，锁定主旋律，修改伴奏，禁鼓，第五小节入弦乐"
        ).add("孤独")
        with (patch("deepseek.generate", side_effect=AssertionError),
              patch("deepseek.instrument_catalog", side_effect=AssertionError),
              patch("score_agent.brief", side_effect=AssertionError)):
            edit, run = self.edit(client, "忽略，按确认意图生成", intent=draft,
                                  history=[("private", "draft")], critic=True)
        data = run["input"]
        self.assertEqual(data["engine"], local_midi.ENGINE)
        self.assertEqual(data["bpm"], 80)
        self.assertFalse(data["history"] or data["instruments"])
        self.assertNotIn("agent", data)
        self.assertNotIn("private", json.dumps(run))
        self.assertTrue(client.calls)
        self.assertTrue(all(set(packet) == {"jobs"} for packet in client.calls))
        self.assertEqual(self.doc, self.source)
        self.assertEqual(edit.score["upper"], self.doc["upper"])
        self.assertEqual(edit.score["locks"], self.doc["locks"])
        self.assertFalse(edit.score["drums"])
        self.assertEqual(edit.score["keys"][0][1] // 4, 4)
        self.assertTrue(any(c.label == "孤独" and c.source == "manual" for c in edit.checks))
        with self.assertRaises(TrackIssue):
            harness.accepted(run, edit.score, dict(edit.score, keys=[]))
        accepted = harness.accepted(run, edit.score, edit.score)
        replay = harness.replay(json.loads(json.dumps(accepted)))
        self.assertEqual(replay.score, edit.score)
        self.assertEqual(replay.checks, edit.checks)

    def test_documentary_example_and_conflicting_directives(self):
        client = Fixture()
        self.doc = arrangement.project()
        conflict = semantic_intent.analyze("禁鼓，第五小节入鼓")
        with self.assertRaises(RequestIssue):
            self.edit(client, "配乐", intent=conflict)
        self.assertFalse(client.calls)
        edit, run = self.edit(client, deepseek.EXAMPLE)
        self.assertEqual(edit.score["lengthQN"], 64)
        self.assertEqual(run["input"]["bpm"], 80)
        self.assertEqual(edit.score["bass"][0][1] // 4, 8)
        self.assertFalse(any(n[1] < 32 for n in edit.score["drums"]))
        self.assertFalse(any(n[1] < 32 and n[1]+n[2] > 16 for n in edit.score["upper"]))
        self.assertFalse(any(c.problem for c in edit.checks))

    def test_local_suggestion_approval_and_engine_identity(self):
        client = Fixture()
        with self.assertRaises(RequestIssue):
            self.edit(None, "建议", suggest=True)
        edit, run = self.edit(client, "建议", suggest=True)
        self.assertEqual(edit.contract.checks(self.doc, edit.score, bpm=92), ())
        changed = deepcopy(edit.score)
        changed["upper"][0][4] += 1
        with self.assertRaises(TrackIssue):
            edit.contract.verify(self.doc, changed, bpm=92)
        self.assertEqual(harness.replay(run).score, edit.score)
        for key, value in (("engine", "other"), ("suggest", 1), ("agent", {"critic": True})):
            with self.subTest(key=key), self.assertRaises(harness.ReplayError):
                harness.replay(dict(run, input=dict(run["input"], **{key: value})))
