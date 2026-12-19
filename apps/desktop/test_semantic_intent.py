"""Offline acceptance, editing, persistence and the actual model request boundary."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import harness_replay as harness
import intent
import music_keywords as kw
import semantic_intent as sem
from session import RequestIssue
from test_cloud import DRAFT, Stub
from test_intent import record


PROMPT = "我想写一段有点孤独的雨夜音乐，钢琴开头，后面慢慢加入弦乐，最后变得震撼。"


def find(doc, concept, source=None):
    item, = [i for i in doc.items if i.original.concept == concept
             and (source is None or i.source == source)]
    return item


def round_trip(doc):
    return sem.Document.from_packet(json.loads(json.dumps(doc.packet())))


class SemanticIntentTests(unittest.TestCase):
    def test_five_explicit_requirements_without_strengthening(self):
        doc = sem.analyze(PROMPT)
        self.assertEqual([i.evidence for i in doc.items if i.source == "explicit"],
                         ["有点孤独", "雨夜", "钢琴开头", "后面慢慢加入弦乐", "最后变得震撼"])
        self.assertEqual([i.value.scope for i in doc.items if i.source == "explicit"],
                         ["whole", "whole", "opening", "later", "ending"])
        self.assertEqual([i.value.text for i in doc.items if i.source == "inferred"],
                         ["抒情", "小调", "慢板"])
        for item in doc.items:
            self.assertEqual(item.decision.status, "accepted" if item.source == "explicit" else "pending")
        result = doc.compile()
        self.assertEqual(result.intent, intent.Intent(cues=(("keys", "required", ""), ("upper", "enter", 1))))
        self.assertEqual(result.intent.contract().requiredEntries, (("keys", None), ("upper", 1)))
        self.assertIn("后面慢慢加入弦乐", result.request)
        self.assertEqual(find(doc, "mood.impact").value.support, kw.REFERENCE)
        self.assertEqual(doc, sem.analyze(PROMPT, previous=doc))
        song, run = record(PROMPT, intent=doc)
        self.assertTrue(song.score["keys"])
        self.assertLess(min(n[1] for n in song.score["upper"]), 4)
        self.assertEqual(harness.replay(run).score, song.score)

    def test_mock_suggestions_are_opt_in_and_cannot_set_decisions(self):
        doc = sem.analyze(PROMPT, suggestions=["分解和弦", "密度25"])
        self.assertEqual(doc.compile(), sem.analyze(PROMPT).compile())
        arp = find(doc, "texture.arpeggio")
        self.assertEqual((arp.source, arp.decision.status), ("ai", "pending"))
        accepted = doc.decide(arp.ref, "accept")
        self.assertIn("分解和弦", accepted.compile().request)
        self.assertEqual(accepted.compile().intent, doc.compile().intent)
        density = find(doc, "texture.density")
        self.assertEqual(accepted.decide(density.ref, "accept").compile().intent.density, 25)
        self.assertEqual(accepted.decide(arp.ref, "restore"), doc)
        with self.assertRaises(RequestIssue):
            doc.add({"status": "accepted", "text": "速度90"}, source="ai")

    def test_edits_reanalysis_and_round_trip_keep_provenance_and_decisions(self):
        doc = sem.analyze(PROMPT, suggestions=["分解和弦"])
        piano = find(doc, "instrument.piano")
        minor = find(doc, "harmony.minor")
        doc = doc.decide(minor.ref, "reject").decide(piano.ref, "edit", "第2小节加入钢琴")
        doc = doc.decide(piano.ref, "lock").add("亮度55")
        self.assertEqual(round_trip(doc), doc)
        self.assertEqual(sem.analyze(PROMPT, previous=round_trip(doc)), doc)
        changed = sem.analyze("8小节，" + PROMPT, previous=doc, suggestions=["分解和弦"])
        item = find(changed, "instrument.piano")
        self.assertEqual((item.source, item.ref, item.evidence), ("explicit", piano.ref, "钢琴开头"))
        self.assertTrue(item.decision.locked)
        self.assertEqual(find(changed, "harmony.minor").decision.status, "rejected")
        self.assertEqual(find(changed, "dynamics.light").source, "manual")
        self.assertIn(("upper", "enter", 2), changed.compile().intent.cues)
        for action in ("reject", "edit", "restore"):
            with self.assertRaisesRegex(RequestIssue, "解锁"):
                changed.decide(piano.ref, action)
        restored = changed.decide(piano.ref, "unlock").decide(piano.ref, "restore")
        self.assertEqual(find(restored, "instrument.piano"), piano)
        self.assertEqual(find(restored.decide(minor.ref, "restore"), "harmony.minor"), minor)
        other = sem.analyze("雨夜", previous=changed)
        self.assertFalse(other.compile().intent.cues)
        self.assertEqual(other.compile().intent.light, 55)

    def test_manual_values_beat_inference_and_do_not_rewrite_it(self):
        doc = sem.analyze("孤独")
        slow = find(doc, "rhythm.tempo")
        doc = doc.decide(slow.ref, "accept")
        self.assertEqual(doc.compile().intent.bpm, 72)
        manual = doc.add("速度115")
        self.assertEqual(manual.compile().intent.bpm, 115)
        self.assertEqual(find(manual, "rhythm.tempo", "inferred").original, slow.original)
        edited = doc.with_values({"bpm": "105", "pedal": "false"})
        self.assertEqual(edited.compile().intent, intent.Intent(bpm=105, pedal=False))
        self.assertEqual(round_trip(edited), edited)
        with self.assertRaisesRegex(RequestIssue, "解锁"):
            edited.decide(slow.ref, "lock").with_values({"bpm": "80"})

    def test_repeated_edits_and_removed_fields_never_duplicate_references(self):
        doc = sem.analyze("雨夜").with_values({"density": "35"})
        ref = doc.items[-1].ref
        for raw in ("40", "自动", "35", "35"):
            doc = round_trip(doc.with_values({"density": raw}))
        self.assertEqual(doc.items[-1].ref, ref)
        self.assertEqual(doc.compile().intent.density, 35)
        self.assertEqual(doc, sem.analyze(doc.raw, previous=doc))

    def test_style_hint_does_not_override_a_named_genre(self):
        doc = sem.analyze("赋格配乐")
        self.assertEqual(doc.compile().intent, intent.Intent(genre="配乐", techniques=("赋格",)))
        self.assertEqual(find(sem.analyze("赋格"), "genre").source, "inferred")
        self.assertEqual(find(sem.analyze("Rainy night"), "scene.rain").evidence, "Rainy night")

    def test_conflicts_must_be_resolved_before_generation(self):
        for text in ("速度90，速度110", "渐强渐弱", "大调，小调", "连奏，不要连奏", "电子，摇滚",
                     "全程无鼓，第3小节加入鼓", "前四小节无鼓，第3小节加入鼓", "只要鼓，禁鼓",
                     "全曲单声部，必须出现弦乐", "扩展，缩减", "钢琴开头，第2小节加入钢琴",
                     "钢琴开头，开头只有弦乐", "4小节，前四小节无鼓，必须出现鼓组"):
            with self.subTest(text=text):
                doc = round_trip(sem.analyze(text))
                client = Stub(DRAFT)
                with self.assertRaises(RequestIssue):
                    record(text, client, intent=doc)
                self.assertFalse(client.calls)
                doc.decide(doc.items[0].ref, "reject").compile()
        self.assertEqual(sem.analyze("前两小节无鼓，第3小节加入鼓").compile().intent.cues,
                         (("drums", "enter", 3),))

    def test_unknown_unsupported_and_negative_concepts(self):
        doc = sem.analyze("星尘绒毯，混响，不要孤独和雨夜")
        unknown = find(doc, "unknown")
        self.assertEqual((unknown.evidence, unknown.source, unknown.decision.status),
                         ("星尘绒毯", "unresolved", "pending"))
        self.assertEqual(find(doc, "space.reverb").value.support, kw.UNSUPPORTED)
        self.assertEqual(doc.compile().request, "不要孤独，不要雨夜")
        self.assertIn("星尘绒毯", doc.decide(unknown.ref, "accept").compile().request)
        self.assertEqual(round_trip(doc), doc)
        self.assertFalse([i for i in doc.items if i.source == "inferred"])

    def test_no_rejected_or_pending_material_reaches_stub_or_replay(self):
        doc = sem.analyze(PROMPT, suggestions=["分解和弦"])
        doc = doc.decide(find(doc, "harmony.minor").ref, "reject")
        doc = doc.decide(find(doc, "scene.rain").ref, "reject")
        doc = doc.decide(find(doc, "mood.impact").ref, "edit", "平静")
        draft = deepcopy(DRAFT)
        draft["bars"][2] += " K=57+60:8"
        client = Stub(draft)
        edit, run = record(PROMPT, client, intent=round_trip(doc))
        self.assertEqual(run["input"]["prompt"], PROMPT)
        self.assertEqual(run["input"]["request"], "有点孤独，后面慢慢加入弦乐，平静")
        info = json.loads(client.calls[0]["messages"][1]["content"])
        self.assertEqual(info["request"], run["input"]["request"])
        self.assertEqual(info["intent"], doc.compile().intent.packet())
        self.assertEqual(info["constraints"], json.loads(json.dumps(doc.compile().intent.contract().packet())))
        self.assertIn(["upper", "enter", 1], info["intent"]["cues"])
        for word in ("雨夜", "最后变得震撼", "分解和弦", PROMPT):
            self.assertNotIn(word, json.dumps(client.calls, ensure_ascii=False))
        with patch("semantic_intent.analyze", side_effect=AssertionError):
            self.assertEqual(harness.replay(run).score, edit.score)

    def test_existing_intent_mapping_and_version_one_import(self):
        for text in ("8小节配乐，密度35，保留旋律，前两小节无鼓，第3小节加入鼓，速度120",
                     "主歌4小节→副歌4小节，保留前两小节，连奏，不要踏板，渐强，三连音",
                     "摇滚，8小节，弦乐，从第５小节进入", "全曲单声部", "禁鼓",
                     "保留前两小节，续写六小节", "主歌4小节→副歌4小节，弦乐只在副歌出现"):
            with self.subTest(text=text):
                parsed = intent.parse(text)
                packet = parsed.packet()
                converted = sem.Document.from_packet(packet)
                self.assertEqual(packet, parsed.packet())
                self.assertTrue(all(i.source == "legacy" for i in converted.items))
                self.assertEqual(round_trip(converted).compile().intent, parsed)
                self.assertEqual(round_trip(sem.analyze(text)).compile().intent, parsed)

    def test_bad_files_fail_closed(self):
        packet = sem.analyze("密度30").packet()
        item = packet["items"][0]
        for invalid in (None, {}, dict(packet, schema="future"), dict(packet, items=[item, item]),
                        dict(packet, items=[dict(item, ref="changed")]),
                        dict(packet, items=[dict(item, decision=dict(item["decision"], status="maybe"))]),
                        dict(packet, items=[dict(item, original=dict(item["original"], parameters={"density": 101}))])):
            with self.assertRaises(RequestIssue):
                sem.Document.from_packet(invalid)

    def test_cli_creates_new_files_only_and_freezes_version_one_projection(self):
        def invoke(*args):
            return subprocess.run([sys.executable, harness.__file__, *args], capture_output=True)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "new.intent.json"
            run = Path(tmp) / "out.concorde-run"
            result = invoke("intent", PROMPT, "--semantic", "--suggest", "分解和弦", "-o", path)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = path.read_bytes()
            doc = sem.Document.from_packet(json.loads(saved))
            self.assertEqual(doc, sem.analyze(PROMPT, suggestions=["分解和弦"]))
            result = invoke("record", "--intent-file", path, "--set", "density=50", "-o", run)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(harness.read(run)["input"]["intent"], doc.compile().intent.override(density=50).packet())
            self.assertNotEqual(invoke("intent", "雨夜", "--semantic", "-o", path).returncode, 0)
            self.assertEqual(saved, path.read_bytes())


if __name__ == "__main__":
    unittest.main()
