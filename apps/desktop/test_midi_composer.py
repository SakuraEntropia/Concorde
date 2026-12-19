"""The real model boundary, with deterministic choices for offline CI."""
from copy import deepcopy
import json
import threading
import unittest
from unittest.mock import patch

import arrangement
import harness_replay as harness
import local_midi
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
