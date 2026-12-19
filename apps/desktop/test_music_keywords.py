"""Catalog lint, offline execution mappings and intent/1 compatibility."""

from dataclasses import replace
import unittest

from arrangement import material, project
import intent
import music_keywords as kw
from session import RequestIssue, ROLES
from song_form import AUTO, FREE, genre_for


class CatalogTests(unittest.TestCase):
    def test_unique_concepts_and_coverage(self):
        self.assertEqual(kw.validate(), [])
        stats = kw.statistics()
        self.assertEqual(stats["total"], len(kw.BY_ID))
        self.assertGreaterEqual(stats["total"], 90)
        self.assertEqual(set(stats["categories"]), set(kw.CATEGORIES.values()))
        self.assertEqual(set(stats["support"]), {kw.DIRECT, kw.REFERENCE, kw.UNSUPPORTED})
        for k in kw.KEYWORDS:
            self.assertEqual(kw.lookup(k.id), (k,))
            self.assertIn(k, kw.lookup(category=k.category))
            for name in k.names:
                self.assertIn(k, kw.lookup(name, category=kw.CATEGORIES[k.category]))
        self.assertEqual(kw.lookup("ＴＲＩＰＬＥＴＳ"), kw.lookup("三连拍"))
        self.assertEqual(kw.lookup("不存在"), ())

    def test_bad_records_are_detected_before_deduplication(self):
        first, *rest = kw.KEYWORDS
        self.assertIn("duplicate ID", str(kw.validate([first, first, *rest])))
        for changes, issue in (
            (dict(aliases=("ＰＩＡＮＯ",)), "ambiguous alias"),
            (dict(parameters=(("bpm", (190, 50)),)), "invalid parameters"),
            (dict(related=("scene.missing",)), "invalid reference"),
            (dict(conflicts=("invalid",)), "invalid reference"),
            (dict(audition="score"), "invalid audition"),
            (dict(support=kw.DIRECT), "invalid execution mapping"),
            (dict(mapping=("cues", "ghost"), support=kw.DIRECT), "invalid execution mapping"),
            (dict(mapping=("density", 101), support=kw.DIRECT), "invalid execution mapping"),
        ):
            with self.subTest(changes=changes):
                errors = kw.validate([replace(first, **changes), *rest])
                self.assertIn(issue, str(errors))
        tempo = kw.lookup("速度")[0]
        for changes in (dict(parameters=(("bpm", (0, 250)),)), dict(audition="sample")):
            self.assertTrue(kw.validate([replace(tempo, **changes) if k == tempo else k
                                         for k in kw.KEYWORDS]))

    def test_every_direct_mapping_reaches_the_current_intent(self):
        for k in kw.KEYWORDS:
            if k.support != kw.DIRECT:
                self.assertEqual((k.mapping, k.audition), ((), "none"))
                continue
            field, value = k.mapping
            text, expected = k.zh, value
            if field == "cues":
                text, expected = "第3小节加入" + text, ((value, "enter", 3),)
            elif field == "techniques":
                expected = (value,)
            elif field == "sections":
                text, expected = "开头→" + text, (("开头", 4), (value, 4))
            elif field == "forbidden":
                expected = ("drums",) if value == "drums" else tuple(sorted(set(ROLES) - {"drums"}))
            elif field == "preserveFirstBars":
                text, expected = "保留前两小节", 2
            elif field == "bars":
                text, expected = "八小节", 8
            elif value == "number":
                text, expected = text + "80", 80
            with self.subTest(keyword=k.id):
                parsed = intent.parse(text)
                self.assertEqual(getattr(parsed, field), expected)
                self.assertEqual(parsed, intent.Intent.from_packet(parsed.packet()))
                if k.audition == "score":
                    song = material(project(), parsed)
                    self.assertTrue(any(song[r] for r in ROLES))

    def test_reference_words_do_not_change_the_score_controls(self):
        words = "孤独，雨夜，震撼，渐入"
        self.assertEqual(intent.parse(words), intent.Intent())
        self.assertEqual(intent.cloud_request(words), words)
        self.assertEqual([h.id for h in kw.scan(words)],
                         ["mood.lonely", "scene.rain", "mood.impact", "dynamics.fade_in"])

    def test_instrument_and_genre_are_independent(self):
        self.assertEqual(kw.lookup("钢琴")[0].mapping, ("cues", "upper"))
        self.assertEqual(kw.lookup("抒情")[0].mapping, ("genre", "抒情"))
        self.assertEqual(intent.parse("钢琴").genre, FREE)
        self.assertEqual(intent.parse("抒情钢琴").genre, "抒情")
        self.assertEqual(genre_for("钢琴", AUTO, legacy=True), "抒情")
        self.assertEqual(intent.parse("钢琴，电影配乐").genre, "配乐")

    def test_longest_match_and_context(self):
        text = "持续低音，两次起伏，保留主旋律，延音踏板，三连音"
        self.assertEqual([h.id for h in kw.scan(text)], [
            "harmony.pedal", "dynamics.waves", "constraint.keep_lead",
            "instrument.pedal", "rhythm.triplet",
        ])
        self.assertEqual(set(intent.parse(text).techniques), {"持续低音", "三连音"})
        self.assertEqual({k.id for k in kw.lookup("倒影")}, {"scene.reflection", "motif.inversion"})
        self.assertEqual(kw.lookup("倒影", category="动机")[0].id, "motif.inversion")
        self.assertFalse(intent.parse("雨夜水面上的倒影").techniques)
        self.assertEqual(intent.parse("动机倒影").techniques, ("倒影", "动机"))
        self.assertEqual(intent.parse("动机。倒影").techniques, ("倒影",))
        self.assertFalse(intent.parse("扩展到8小节").techniques)
        self.assertFalse(list(kw.scan("foresting rocketry")))

    def test_conjunction_does_not_consume_the_next_instrument(self):
        self.assertEqual([h.id for h in kw.scan("钢琴和弦乐")],
                         ["instrument.piano", "instrument.strings"])
        self.assertEqual([h.id for h in kw.scan("钢琴和弦")],
                         ["instrument.piano", "harmony.chords"])
        self.assertEqual(intent.parse("不要钢琴和弦乐").forbidden, ("keys", "upper"))

    def test_negation_is_local(self):
        result = intent.analyze("不要三连音，禁用倒影。禁止踏板，不要摇滚，要渐强")
        self.assertEqual([h.negated for h in result.hits], [True] * 4 + [False])
        self.assertEqual(result.intent, intent.Intent(pedal=False, tension="渐强"))
        self.assertFalse(intent.parse("不要禁鼓").forbidden)
        self.assertEqual(intent.parse("不要摇摆，别加鼓点").forbidden, ("drums",))
        self.assertEqual(intent.parse("不要太密，整拍").density, 15)
        self.assertEqual(intent.parse("No triplets, no pedal"), intent.Intent(pedal=False))
        self.assertEqual(intent.parse("不要。三连音").techniques, ("三连音",))
        self.assertFalse(intent.parse("吉他。只响一次").techniques)
        self.assertFalse(intent.parse("不要保留旋律").keepLead)

    def test_negated_lists_and_scoped_entries(self):
        self.assertEqual(intent.parse("不要三连音和动机倒影。不要踏板与连奏"),
                         intent.Intent(pedal=False, legato=False))
        for prompt in ("不要在第5小节加入弦乐", "第5小节弦乐不要进入", "不要让弦乐第5小节进入"):
            with self.subTest(prompt=prompt):
                result = intent.analyze(prompt)
                self.assertEqual(result.intent.cues, (("keys", "muteBar", 5),))
                self.assertFalse(result.intent.forbidden)
                self.assertEqual(result.actions[0].action, "muteBar")
        with self.assertRaises(RequestIssue):
            intent.parse("禁鼓，只要鼓")

    def test_action_scope_and_constraints(self):
        for text in ("第5小节加入弦乐", "第五小节加入弦乐组", "弦乐， 从第５小节进入"):
            result = intent.analyze(text)
            self.assertEqual(result.actions, (intent.TrackAction("instrument.strings", "keys", "enter", 5),))
            self.assertEqual(result.intent.cues, (("keys", "enter", 5),))
            self.assertIsNone(result.intent.bars)
            self.assertEqual(result.intent.packet(), intent.parse(text).packet())
        for boundary in ("。", "！", "\n", ";", "."):
            self.assertFalse(intent.parse("弦乐" + boundary + "第5小节进入").cues)
        result = intent.analyze("前两小节无鼓，第三小节加入鼓组，弦乐第七小节退出")
        self.assertFalse(result.intent.forbidden)
        self.assertEqual({(a.action, a.scope) for a in result.actions},
                         {("muteFirst", 2), ("enter", 3), ("exit", 7)})
        self.assertEqual(intent.analyze("禁鼓").actions,
                         (intent.TrackAction("instrument.drums", "drums", "forbid", ""),))
        with self.assertRaises(RequestIssue):
            intent.analyze("禁鼓。第5小节加入架子鼓")


if __name__ == "__main__":
    unittest.main()
