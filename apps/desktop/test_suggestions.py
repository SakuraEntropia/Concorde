"""Acceptance checks with synthetic projects and model replies only."""

from dataclasses import replace
import json
import unittest
from unittest.mock import Mock

from arrangement import project
import composer
import music_keywords as kw
import semantic_intent as sem
from session import RequestIssue
import suggestions as rec
from test_cloud import Stub, DRAFT
from test_intent import record
from test_semantic_intent import find, round_trip


RAIN = "孤独、雨夜、钢琴，禁止鼓组"


def row(concept, **changes):
    return dict(id=concept, scope="whole", parameters={}, evidence="雨夜",
                reason="为雨声留下间隙。") | changes


def concepts(doc):
    return {i.value.concept for i in rec.pending(doc)}


class SuggestionTests(unittest.TestCase):
    def test_local_reasons_rotation_and_draft_decisions(self):
        doc = composer.analyze(RAIN)
        self.assertTrue(all(i.reason and i.source != "ai" for i in rec.pending(doc)))
        self.assertTrue({"melody.fall", "harmony.minor", "rhythm.rest", "motif.repeat"} <= concepts(doc))
        self.assertEqual(doc.compile(), sem.analyze(RAIN).compile())
        doc = doc.decide(find(doc, "instrument.piano").ref, "lock")
        doc = doc.decide(find(doc, "harmony.minor").ref, "reject")
        doc = doc.decide(find(doc, "texture.arpeggio").ref, "accept")
        new = rec.local(doc, {}, change=True)
        self.assertTrue(concepts(new).isdisjoint(concepts(doc)))
        self.assertTrue(find(new, "instrument.piano").decision.locked)
        self.assertIn("分解和弦", new.compile().request)
        self.assertEqual(doc.compile(), new.compile())
        self.assertEqual(round_trip(new), new)
        for d in (new, composer.analyze(RAIN, new), composer.analyze(RAIN + "，摇滚", new)):
            self.assertNotIn("harmony.minor", concepts(d))
            self.assertNotIn("instrument.drums", concepts(d))
            self.assertEqual(find(d, "harmony.minor").decision.status, "rejected")
        self.assertIn("instrument.drums", concepts(composer.analyze("摇滚")))

    def test_cloud_request_is_minimal_and_uses_connected_model(self):
        score = project()
        score["sections"] = [dict(name="private", startQN=0, endQN=16),
                             dict(name="private", startQN=16, endQN=64)]
        score["locks"] = [{"id": "private"}]
        score["upper"] = [["private", 1, 2, 60, 98]]
        score["plugin"] = "private"
        summary = rec.summary(score, 16, 97)
        self.assertEqual(summary["section"], dict(number=2, total=2, firstBar=5, lastBar=16))
        doc = composer.analyze(RAIN, project=summary)
        self.assertIn("dynamics.decrescendo", concepts(doc))
        doc = doc.decide(find(doc, "instrument.piano").ref, "lock")
        doc = doc.decide(find(doc, "harmony.minor").ref, "reject")
        packet = rec.payload(Mock(model="test-model", key="private"), doc, summary, change=True)
        self.assertEqual(packet["model"], "test-model")
        self.assertEqual(packet["response_format"], {"type": "json_object"})
        self.assertNotIn("private", json.dumps(packet))
        data = json.loads(packet["messages"][1]["content"])
        self.assertEqual(data["project"], summary)
        self.assertEqual(data["raw"], RAIN)
        self.assertEqual(set(data["avoid"]), concepts(doc))
        decisions = {i["value"]["concept"]: i for i in data["decisions"]}
        self.assertTrue(decisions["instrument.piano"]["locked"])
        self.assertEqual(decisions["harmony.minor"]["status"], "rejected")

    def test_model_cannot_inject_evidence_parameters_or_actions(self):
        doc = composer.analyze(RAIN + "，4小节")
        invalid = [
            None, row("unknown"), row("space.reverb"), row("instrument.drums", scope="enter:2"),
            row("instrument.strings", scope="enter:5"), row("form.length", parameters={"bars": 8}),
            row("melody.step", scope="opening"), row("rhythm.tempo", parameters={"bpm": 191}),
            row("texture.density", parameters={"density": True}), row("melody.step", decision="accepted"),
            row("melody.step", parameters={"keepLead": True}), row("rhythm.rest", reason=""),
            row("instrument.strings", scope="enter:0"), row([], reason=42),
            row("rhythm.tempo", parameters={"bpm": None}),
            row("texture.arpeggio", support=kw.DIRECT),
        ]
        for result in (None, "not json", [], {"suggestions": {}}, {"suggestions": invalid}):
            with self.subTest(result=result), self.assertRaises(RequestIssue):
                rec.decode(doc, result)
        cloud = rec.decode(doc, dict(suggestions=invalid[:10] + [
            row("instrument.strings", scope="enter:3"), row("rhythm.tempo", parameters={"bpm": 92}),
            row("melody.step", evidence="伪造引文"), row("melody.step")]))
        self.assertEqual(len(rec.pending(cloud)), 3)
        self.assertEqual(cloud.compile(), doc.compile())
        self.assertTrue(all(i.source == "ai" for i in rec.pending(cloud)))
        self.assertEqual(find(cloud, "melody.step").evidence, "")
        self.assertEqual(find(cloud, "melody.step").value.support, kw.REFERENCE)
        self.assertEqual(find(cloud, "instrument.strings").evidence, "雨夜")
        result, changes = rec.preview(round_trip(cloud))
        self.assertEqual(len(changes), 3)
        self.assertEqual(result.compile().intent.bpm, 92)
        self.assertEqual(result.compile().intent.cues, (("keys", "enter", 3),))
        self.assertIn("级进", result.compile().request)
        self.assertNotIn("间隙", result.compile().request)
        self.assertNotIn("伪造", json.dumps(result.packet(), ensure_ascii=False))

    def test_batch_rechecks_edits_disables_and_conflicts(self):
        doc = composer.analyze("孤独，大调，速度140，禁止鼓组，不要连奏")
        self.assertTrue({"rhythm.tempo", "harmony.minor", "instrument.drums", "melody.legato"}
                        .isdisjoint(concepts(doc)))
        doc = rec.decode(doc, dict(suggestions=[
            row("motif.augmentation"), row("dynamics.crescendo"), row("rhythm.triplet")]))
        doc = doc.add("缩减，渐弱")
        doc = doc.add("三连音", source="ai").add("必须出现鼓组", source="ai")
        # Legacy imports may carry equivalent pending items with different sources.
        duplicate = replace(find(doc, "rhythm.triplet"), source="local")
        doc = replace(doc, items=doc.items + (duplicate,))
        final, changes = rec.preview(doc)
        self.assertEqual([i.value.concept for i in changes], ["rhythm.triplet"])
        self.assertEqual(final.compile().intent.techniques, tuple(sorted(("缩减", "三连音"))))
        self.assertEqual(final.compile().intent.forbidden, ("drums",))
        self.assertEqual(final.compile().intent.tension, "渐弱")
        self.assertNotIn("三连音", doc.compile().intent.techniques)

    def test_rejected_mode_and_model_prose_absent_from_actual_generation(self):
        doc = composer.analyze(RAIN)
        doc = doc.decide(find(doc, "harmony.minor").ref, "reject")
        cloud = rec.decode(doc, dict(suggestions=[
            row("harmony.minor"), row("instrument.drums"), row("melody.step", reason="试一下小调")]))
        self.assertEqual(concepts(cloud), {"melody.step"})
        final, _ = rec.preview(cloud)
        final = rec.decode(final, dict(suggestions=[row("melody.step"), row("harmony.minor"),
                                                    row("rhythm.rest")]), change=True)
        self.assertEqual(concepts(final), {"rhythm.rest"})
        client = Stub(DRAFT)
        _, run = record(RAIN, client, intent=round_trip(final))
        packet = json.loads(client.calls[0]["messages"][1]["content"])
        self.assertEqual(packet["request"], run["input"]["request"])
        self.assertIn("级进", packet["request"])
        self.assertEqual(packet["intent"]["forbidden"], ["drums"])
        self.assertNotIn("小调", json.dumps(client.calls, ensure_ascii=False))
        self.assertNotIn("休止", packet["request"])

    def test_explicit_mode_rejection_survives_reanalysis_and_generation(self):
        raw = "雨夜，小调，钢琴"
        doc = composer.analyze(raw)
        doc = composer.analyze(raw, doc.decide(find(doc, "harmony.minor").ref, "reject"))
        doc = rec.decode(doc, dict(suggestions=[row("harmony.minor"), row("melody.legato")]))
        client = Stub(DRAFT)
        _, run = record(raw, client, intent=doc)
        self.assertEqual(run["input"]["prompt"], raw)
        self.assertNotIn("小调", json.dumps(client.calls, ensure_ascii=False))
