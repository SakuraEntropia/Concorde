"""Project-local reconciliation and the offline generation boundary."""

import unittest

import composer
import music_keywords as kw
import semantic_intent as sem
from session import RequestIssue
from test_intent import record
from test_semantic_intent import PROMPT, find


class ComposerTests(unittest.TestCase):
    def test_rain_edit_is_the_recorded_offline_intent(self):
        doc = composer.analyze(PROMPT)
        piano = find(doc, "instrument.piano")
        minor = find(doc, "harmony.minor")
        doc = doc.decide(piano.ref, "lock").decide(minor.ref, "reject").add("三连音")
        doc = composer.analyze(PROMPT, doc)
        self.assertTrue(find(doc, "instrument.piano").decision.locked)
        self.assertEqual(find(doc, "harmony.minor").decision.status, "rejected")
        self.assertEqual(find(doc, "texture.arpeggio").decision.status, "pending")
        result = doc.compile()
        self.assertNotIn("小调", result.request)
        self.assertNotIn("分解和弦", result.request)
        self.assertEqual(result.intent.techniques, ("三连音",))
        self.assertEqual(result.intent.cues, (("keys", "required", ""), ("upper", "enter", 1)))
        edit, run = record(PROMPT, intent=doc)
        self.assertEqual(run["input"]["intent"], result.intent.packet())
        self.assertEqual(run["input"]["request"], result.request)
        self.assertTrue(edit.score["keys"])
        self.assertLess(edit.score["upper"][0][1], 4)
        self.assertNotEqual(edit.score, record(PROMPT, intent=composer.analyze(PROMPT))[0].score)

    def test_changed_prompt_keeps_only_missing_locks_and_manual_content(self):
        doc = composer.analyze(PROMPT)
        piano = find(doc, "instrument.piano")
        doc = doc.decide(piano.ref, "lock").add("密度35")
        conflict = composer.analyze("第3小节加入钢琴", doc)
        with self.assertRaisesRegex(RequestIssue, "冲突"):
            conflict.compile()
        doc = composer.analyze("速度90", conflict)
        self.assertEqual(doc.compile().intent.cues, (("upper", "enter", 1),))
        self.assertEqual(doc.compile().intent.density, 35)
        self.assertNotIn("雨夜", doc.compile().request)
        self.assertEqual(sem.Document.from_packet(doc.packet()), doc)
        self.assertFalse(composer.analyze("速度90", doc.decide(piano.ref, "unlock")).compile().intent.cues)

    def test_locked_inference_cannot_be_silently_overridden(self):
        doc = composer.analyze("孤独")
        slow = find(doc, "rhythm.tempo")
        doc = doc.decide(slow.ref, "accept").decide(slow.ref, "lock")
        with self.assertRaisesRegex(RequestIssue, "冲突"):
            composer.analyze("速度140", doc).compile()
        with self.assertRaisesRegex(RequestIssue, "解锁"):
            doc.with_values({"bpm": "125"})

    def test_search_scope_examples_and_support(self):
        self.assertEqual(composer.search("TRIPL", "节奏"), list(kw.lookup("三连音")))
        self.assertFalse(composer.search("TRIPL", "情绪"))
        for word in kw.KEYWORDS:
            with self.subTest(word=word.id):
                doc = sem.Document("", ()).add(composer.templates(word)[0])
                self.assertFalse(any(i.value.concept == "unknown" for i in doc.items))
        doc = composer.analyze("钢琴开头，雨夜，混响")
        self.assertIn("仅供模型参考", composer.support(find(doc, "scene.rain").value))
        self.assertEqual(composer.support(find(doc, "space.reverb").value), kw.UNSUPPORTED)
        piano = find(doc, "instrument.piano")
        doc = doc.decide(piano.ref, "edit", composer.templates(kw.BY_ID["instrument.piano"])[1])
        self.assertEqual(doc.compile().intent.cues, (("upper", "enter", 2),))

    def test_scalar_edit_uses_only_its_own_part_of_a_combined_clause(self):
        doc = composer.analyze("8小节配乐，密度40连奏，速度90")
        self.assertEqual(sum(i.decision.status == "accepted" for i in doc.items), 5)
        for item in doc.items:
            text = composer.edit_text(item.value)
            # Editing a pending suggestion also accepts it. Compare the same decision.
            expected = doc.decide(item.ref, "accept") if item.decision.status == "pending" else doc
            self.assertEqual(doc.decide(item.ref, "edit", text).compile(), expected.compile())
        bars = find(doc, "form.length")
        result = doc.decide(bars.ref, "edit", "6小节").compile()
        self.assertEqual(result.intent.bars, 6)
        self.assertEqual(result.intent.genre, "配乐")
