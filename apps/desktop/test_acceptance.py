"""P1–P4 acceptance across the draft, score, and offline replay boundaries."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import composer
from edit_contract import TrackIssue
from file_menu import blank_score
import harness_replay as harness
from session import RequestIssue
from song_form import AUTO
import suggestions
from test_cloud import Stub
from test_semantic_intent import PROMPT, find
from test_suggestions import row


DETAILS = "8 小节、第 5 小节进入弦乐、全程无鼓。"


def rain_score():
    return dict(genre="配乐", sections=[["开头", 4, 45], ["结尾", 4, 80]],
                harmony=["N"] * 8, tracks={
                    "upper": [[i * 4, 2, 60 + i, 80] for i in range(8)],
                    "keys": [[16, 3, 55, 77], [20, 3, 57, 80]],
                })


def draft():
    doc = composer.analyze(PROMPT)
    for concept, action in (("instrument.piano", "lock"), ("harmony.minor", "reject"),
                            ("texture.arpeggio", "accept")):
        doc = doc.decide(find(doc, concept).ref, action)
    return suggestions.local(doc, {}, change=True)


def generate(client, src, doc):
    return harness.record(client, src, doc.raw, "upper", (0, src["lengthQN"]),
                          True, 0, AUTO, 108, intent=doc)


class AcceptanceTests(unittest.TestCase):
    def test_accepted_suggestions_survive_appended_requirements_only(self):
        local = draft()
        cloud = suggestions.decode(local, {"suggestions": [row("melody.step")]})
        cloud = cloud.decide(find(cloud, "melody.step").ref, "accept")
        expanded = composer.analyze(PROMPT + DETAILS, cloud)
        for key in ("melody.step", "texture.arpeggio"):
            self.assertEqual(find(expanded, key), find(cloud, key))
        other = composer.analyze("摇滚", expanded)
        self.assertNotIn("级进", other.compile().request)
        self.assertNotIn("分解和弦", other.compile().request)
        self.assertTrue(find(other, "instrument.piano").decision.locked)

    def test_new_clause_and_word_completion_are_distinct(self):
        original = composer.analyze("雨夜")
        ref = find(original, "texture.arpeggio").ref
        original = original.decide(ref, "accept")
        for separator in ("，", "\n"):
            updated = composer.analyze("雨夜" + separator + DETAILS, original)
            self.assertIn("分解和弦", updated.compile().request)
        self.assertNotIn("分解和弦", composer.analyze("雨夜里的森林", original).compile().request)

    def test_same_decisions_reach_both_scores_and_saved_runs(self):
        doc = composer.analyze(PROMPT + DETAILS, draft())
        self.assertTrue(find(doc, "instrument.piano").decision.locked)
        self.assertEqual(find(doc, "harmony.minor").decision.status, "rejected")
        self.assertIn("分解和弦", doc.compile().request)
        for client in (None, Stub(rain_score())):
            with self.subTest(cloud=bool(client)), TemporaryDirectory() as tmp:
                src = blank_score()
                edit, run = generate(client, src, doc)
                self.assertEqual(src, blank_score())
                self.assertEqual(run["input"]["intent"], doc.compile().intent.packet())
                self.assertNotIn("小调", run["input"]["request"])
                if client:
                    packet = json.loads(client.calls[0]["messages"][1]["content"])
                    self.assertEqual(packet["request"], doc.compile().request)
                    self.assertNotIn("小调", json.dumps(client.calls, ensure_ascii=False))
                score = edit.score
                self.assertEqual(score["lengthQN"], 32)
                self.assertEqual(score["sections"][-1]["endQN"], 32)
                self.assertEqual(min(n[1] for n in score["upper"]) // 4, 0)
                self.assertEqual(min(n[1] for n in score["keys"]) // 4, 4)
                self.assertFalse(score["drums"])
                passed = {c.target for c in edit.checks if c.status == "已满足"}
                self.assertTrue({"score", "upper", "keys", "drums"} <= passed)
                references = {c.label for c in edit.checks if c.status == "仅供参考"}
                self.assertTrue({"有点孤独", "雨夜", "后面慢慢加入弦乐", "最后变得震撼",
                                 "分解和弦"} <= references)
                self.assertFalse(any("小调" in c.label or c.problem for c in edit.checks))
                path = Path(tmp) / "rain.concorde-run"
                harness.save(path, harness.accepted(run, score, score))
                self.assertEqual(harness.replay_project(path)["score"], score)

    def test_invalid_track_choice_does_not_replace_valid_take(self):
        doc = composer.analyze(PROMPT + DETAILS, draft())
        src = blank_score()
        src["drums"] = [["old-drum", 0, 1, 36, 80, 0]]
        for client in (None, Stub(rain_score())):
            with self.subTest(cloud=bool(client)):
                edit, run = generate(client, src, doc)
                mixed = dict(edit.score, drums=src["drums"])
                with self.assertRaisesRegex(TrackIssue, "鼓"):
                    harness.accepted(run, edit.score, mixed)
                self.assertFalse(run["kept"])
                self.assertEqual(harness.replay(run).score, edit.score)

    def test_conflict_and_failed_cloud_repair_keep_original(self):
        doc = composer.analyze(PROMPT + DETAILS, draft())
        src = blank_score()
        client = Stub(rain_score())
        with self.assertRaises(RequestIssue):
            generate(client, src, doc.add("第3小节加入鼓组"))
        self.assertFalse(client.calls)
        for track, note in (("keys", [15, 1, 55, 70]), ("drums", [28, 1, 36, 90])):
            with self.subTest(track=track):
                bad = rain_score()
                bad["tracks"].setdefault(track, []).insert(0, note)
                client = Stub(bad)
                before = deepcopy(src)
                with self.assertRaises(RequestIssue):
                    generate(client, src, doc)
                self.assertGreater(len(client.calls), 2)
                self.assertEqual(src, before)
