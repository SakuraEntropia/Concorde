"""Agent contract tests with synthetic notes, no API key or audio."""

from copy import deepcopy
import json
import threading
import unittest
from unittest.mock import patch

from arrangement import project
import harness_replay
import score_agent as agent
from session import RequestIssue
from test_cloud import Stub, DRAFT


class CriticStub(Stub):
    def __init__(self, draft, review=None):
        super().__init__(draft)
        self.review = review
        self.reviews = []

    def call(self, payload):
        if payload["messages"][0]["content"].startswith("你是独立音乐评论者"):
            self.reviews.append(payload)
            if isinstance(self.review, Exception):
                raise self.review
            return self.review
        return super().call(payload)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.doc = project()
        self.doc["upper"] = [
            ["left", 0, 1.5, 58, 70, 0],
            ["selected", 1.5, .5, 60, 65, 0],
            ["locked", 2, .5, 61, 68, 0],
            ["tied", 2.5, .5, 62, 70, 1],
            ["right", 3, 2, 65, 79, 0],
        ]
        self.doc["locks"] = [dict(id="locked", field="pitch", value=61)]

    def test_only_fully_owned_events_or_empty_slot(self):
        area = agent.select(self.doc, "upper", (1, 4))
        self.assertEqual(area.block(), ({"selected"}, (1, 4)))
        self.assertEqual(area.blocked, 4)
        self.assertTrue(agent.suggestions(self.doc, area))
        self.assertFalse(agent.select(self.doc, "upper", (1, 4), {"upper"}).writable)
        with self.assertRaises(RequestIssue):
            agent.select(self.doc, "upper", (2, 3)).block()
        with self.assertRaises(RequestIssue):
            agent.select(self.doc, "upper", (1, 4), only={"locked"})
        with self.assertRaises(RequestIssue):
            agent.select(self.doc, "upper", (1, 4), only=set()).block()
        self.assertEqual(agent.select(self.doc, "upper", (5, 7)).block(), (set(), (5, 7)))

    def test_suggestion_is_data_and_only_sees_selection(self):
        region = agent.select(self.doc, "upper", (1, 4))
        before = deepcopy(self.doc)
        payload = agent.advice_request("mock", self.doc, region, "对白后发展动机", 96)
        data = json.loads(payload["messages"][1]["content"])
        self.assertEqual(data["notes"], [[1.5, .5, 60, 65]])
        self.assertEqual(set(data["priors"]), {"dialogue", "theme"})
        self.assertNotIn("selected", str(payload))
        self.assertEqual(before, self.doc)
        self.assertEqual(agent.read_advice(dict(why="有停顿", proposal="保留节奏")), ("有停顿", "保留节奏"))
        for bad in (None, {}, dict(why="合适", proposal="改写", events=[]),
                    dict(why="过长", proposal="x"*161), dict(why="a", proposal="\x00")):
            with self.assertRaises(RequestIssue):
                agent.read_advice(bad)

    def test_craft_matched_to_scene_and_material(self):
        brief = agent.brief(self.doc, "追车中人物回忆，台词处留白", "配乐", "upper", (0, 4), None)
        self.assertEqual(set(brief["priors"]), {"motion", "character", "dialogue", "space", "spotting"})
        self.assertEqual(brief["material"]["contour"], [2, 1, 1, 3])
        self.assertFalse(brief["critic"])
        self.assertNotIn("spotting", agent.brief(project(), "写一段", "古典", "upper",
                                                  (0, 4), None)["priors"])

    def record(self, client):
        return harness_replay.record(client, project(), "配乐，镜头转折", "upper",
                                     (0, 16), True, 0, "配乐", 108,
                                     history=[("private-history", "old")], critic=True)

    def test_generator_can_ignore_independent_review_and_replay(self):
        advice = dict(atQN=1, risk="转折过早", alternative="换成静默")
        client = CriticStub(DRAFT, advice)
        edit, run = self.record(client)
        self.assertEqual(len(run["calls"]), 4)
        self.assertEqual(len(client.reviews), 1)
        self.assertNotIn("private-history", str(client.reviews))
        self.assertIn("optionalCritique", client.calls[-1]["messages"][-1]["content"])
        self.assertTrue(edit.score["upper"])
        self.assertEqual(harness_replay.replay(run).score, edit.score)

    def test_malformed_review_and_provider_failure_are_nonbinding(self):
        for review in (dict(atQN=100, risk="假", alternative="假"), RequestIssue("private")):
            client = CriticStub(DRAFT, review)
            edit, run = self.record(client)
            self.assertNotIn("optionalCritique", str(client.calls))
            self.assertTrue(edit.score["upper"])
            self.assertEqual(harness_replay.replay(run).score, edit.score)

    def test_prior_recordings_without_agent_still_replay(self):
        with patch("score_agent.brief", return_value=None):
            edit, run = self.record(Stub(DRAFT))
        run["input"].pop("agent")
        run["result"] = harness_replay._result(edit, run)
        self.assertEqual(harness_replay.replay(run).score, edit.score)

    def test_cancelled_before_planning_has_no_model_calls(self):
        cancel = threading.Event()
        cancel.set()
        client = CriticStub(DRAFT)
        with self.assertRaises(RequestIssue):
            harness_replay.record(client, project(), "配乐", "upper", (0, 16),
                                  True, 0, "配乐", 108, cancel, critic=True)
        self.assertFalse(client.calls or client.reviews)
