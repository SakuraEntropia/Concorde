"""Offline picture cues, recommendation cards and intent/1 compatibility."""

from dataclasses import FrozenInstanceError, replace
import unittest

import intent
from scene_suggestions import Suggestion, analyze, apply
from session import RequestIssue
from song_form import AUTO


class SpottingTests(unittest.TestCase):
    def test_short_drama(self):
        text = "短剧配乐，16 小节，前10秒有台词，第14秒突然反转，结尾留悬念"
        a = analyze(text, AUTO)
        self.assertEqual(a.raw_text, text)
        self.assertEqual(a.bpm, 108)
        self.assertEqual(a.time_markers, ((10.0, 5), (14.0, 7)))
        for tag in ("配乐", "16 小节", "00:14 ≈ 第7小节"):
            self.assertIn(tag, a.summary_tags)
        self.assertEqual(a.parsed, intent.parse("16小节配乐，第7小节进鼓"))
        result, note = apply(a, {c.id for c in a.suggestions if c.default_selected})
        self.assertEqual(result, replace(a.parsed, density=30, space=75,
                                         techniques=("休止",), tension="先扬后抑"))
        self.assertIn("给台词让出空间", note)
        self.assertIn("反转前骤停半拍蓄力", note)
        self.assertNotIn("结尾留悬念不落地", note)

    def test_time_formats_and_events(self):
        for stamp in ("第14秒", "14秒", "0:14", "００：１４", "第 14 秒", "第十四秒"):
            for event in ("反转", "进鼓", "爆发", "高潮", "才进鼓", "鼓组进入", "进入高潮"):
                with self.subTest(stamp=stamp, event=event):
                    a = analyze(f"游戏PV，{stamp}{event}", "配乐")
                    self.assertEqual(a.time_markers, ((14.0, 7),))
                    self.assertEqual(a.parsed.cues, (("drums", "enter", 7),))
                    if event == "爆发":
                        self.assertIn("爆发", a.parsed.techniques)

    def test_tempo_length_and_rounding(self):
        a = analyze("广告，8小节，0秒，1秒，3秒，14秒，01:20.5", "配乐", 120)
        self.assertEqual(a.time_markers, ((0.0, 1), (1.0, 1), (3.0, 3), (14.0, 8), (80.5, 8)))
        self.assertIn("01:20.5 ≈ 第8小节", a.summary_tags)
        a = analyze("120 BPM，14秒进鼓，10:00", "电子", 96)
        self.assertEqual(a.bpm, 120)
        self.assertEqual(a.time_markers, ((14.0, 8), (600.0, 64)))
        self.assertEqual(a.parsed.cues, (("drums", "enter", 8),))
        self.assertEqual(analyze("4小节，第14秒爆发", "配乐").parsed.cues, (("drums", "enter", 4),))

    def test_markers_do_not_become_controls_or_unrelated_cues(self):
        a = analyze("漫剧，留白14秒，0:14旁白，前10秒说话，最后突然爆发", "配乐")
        self.assertEqual(a.time_markers, ((14.0, 7), (10.0, 5)))
        self.assertEqual(a.parsed.space, intent.parse("留白").space)
        self.assertEqual(a.parsed.cues, ())
        self.assertEqual(analyze("第14小节进鼓，120BPM", "配乐").time_markers, ())

    def test_explicit_windows_and_bans_take_priority(self):
        for instruction in ("第5小节进鼓", "鼓组从第九小节进入", "第7小节无鼓",
                            "前8小节无鼓", "第6小节鼓组退出", "全程禁鼓", "保留前8小节"):
            with self.subTest(instruction=instruction):
                expected = intent.parse(instruction, "配乐")
                a = analyze(f"{instruction}，第14秒反转", "配乐")
                self.assertEqual(a.parsed, expected)
                self.assertEqual(a.time_markers, ((14.0, 7),))

    def test_multiple_events_prefer_explicit_drum_entry(self):
        a = analyze("第3小节加入弦乐，8秒反转，0:14进鼓，20秒高潮", "配乐")
        self.assertEqual(a.time_markers, ((8.0, 5), (14.0, 7), (20.0, 10)))
        self.assertEqual(a.parsed, intent.parse("第3小节加入弦乐，第7小节进鼓", "配乐"))

    def test_timed_mutes_are_local(self):
        self.assertEqual(analyze("前10秒无鼓", "配乐").parsed.cues, (("drums", "muteFirst", 4),))
        a = analyze("前10秒不要鼓，第14秒反转", "配乐")
        self.assertEqual(a.parsed, intent.parse("第7小节进鼓", "配乐"))
        a = analyze("第14秒不要进鼓，0:14反转", "配乐")
        self.assertEqual(a.parsed.cues, (("drums", "muteBar", 7),))
        self.assertEqual(a.parsed.forbidden, ())
        a = analyze("前十秒，禁鼓，第十四秒高潮", "配乐")
        self.assertEqual(a.time_markers, ((10.0, 5), (14.0, 7)))
        self.assertEqual(a.parsed.forbidden, ("drums",))
        self.assertEqual(a.parsed.cues, ())

    def test_invalid_request(self):
        for text in ("", "  \n ", "2小节配乐", "第5小节进鼓，第6小节进鼓", "第14秒" * 300, "9" * 400 + "秒"):
            with self.subTest(text=text), self.assertRaises(RequestIssue):
                analyze(text, "配乐")
        for bpm in (49, 191, True, 108.5):
            with self.subTest(bpm=bpm), self.assertRaises(RequestIssue):
                analyze("14秒进鼓", "配乐", bpm)


class SuggestionTests(unittest.TestCase):
    def test_scene_keywords(self):
        cases = (
            ("台词 对白 旁白 说话 别太吵", "给台词让出空间", "降低密度 + 增加留白",
             {"density": 30, "space": 75}, True),
            ("反转 卡点 突然 特写 爆发", "反转前骤停半拍蓄力", "休止留白",
             {"techniques": ["休止"], "tension": "先扬后抑"}, True),
            ("紧张 压迫 慌张 悬疑 追逐", "高潮处制造尖锐张力", "切分节奏 + 偏暗音色",
             {"light": 25, "syncopation": True}, False),
            ("悬念 留白 别结束 开放", "结尾留悬念不落地", "呼吸留白",
             {"techniques": ["呼吸"], "space": 70}, False),
        )
        for words, label, tag, patch, default in cases:
            for word in words.split():
                with self.subTest(word=word):
                    cards = analyze(word, "配乐").suggestions
                    self.assertTrue(3 <= len(cards) <= 5)
                    (card,) = [c for c in cards if c.label == label]
                    self.assertEqual((card.theory_tag, card.patch, card.default_selected), (tag, patch, default))

    def test_all_builtin_combinations_round_trip(self):
        for text in ("广告", "第14秒反转", "旁白，卡点，悬疑，留白"):
            a = analyze(text, "配乐")
            for mask in range(1 << len(a.suggestions)):
                ids = [c.id for i, c in enumerate(a.suggestions) if mask & (1 << i)]
                with self.subTest(text=text, ids=ids):
                    result, _ = apply(a, ids)
                    self.assertTrue(set(result.techniques) <= intent.TECHNIQUES.keys())
                    self.assertIn(result.tension, (None, *intent.CURVES))
                    self.assertEqual(intent.Intent.from_packet(result.packet()), result)

    def test_fallback_and_empty_selection(self):
        a = analyze("广告，电子，8小节，连奏", AUTO)
        self.assertEqual(a.parsed, intent.parse(a.raw_text, AUTO))
        self.assertEqual([c.patch for c in a.suggestions],
                         [{"keepLead": True}, {"tension": "渐强"}, {"timing": 55}])
        self.assertEqual(apply(a, []), (a.parsed, ""))
        self.assertEqual(apply(a, {"unknown"}), (a.parsed, ""))
        result, _ = apply(a, [c.id for c in a.suggestions])
        self.assertEqual(result, replace(a.parsed, keepLead=True, timing=55, tension="渐强"))

    def test_determinism_and_isolation(self):
        text = "漫剧卡点，台词和对白，突然反转，悬疑追逐，结尾开放留白，已有休止和三连音"
        a = analyze(text, "配乐")
        ids = [c.id for c in a.suggestions]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 4)
        result, note = apply(a, ids[::-1] + ids)
        self.assertEqual((result, note), apply(a, set(ids)))
        self.assertEqual(result.techniques, tuple(sorted({*a.parsed.techniques, "休止", "呼吸"})))
        self.assertEqual((result.light, result.syncopation, result.space), (25, True, 70))
        self.assertEqual(intent.Intent.from_packet(result.packet()), result)
        self.assertEqual(note.count("给台词让出空间"), 1)
        self.assertEqual(a, analyze(text, "配乐"))
        with self.assertRaises(FrozenInstanceError):
            a.bpm = 120
        with self.assertRaises(FrozenInstanceError):
            a.suggestions[0].label = "修改"
        a.suggestions[1].patch["techniques"].clear()
        self.assertEqual(analyze(text, "配乐").suggestions[1].patch["techniques"], ["休止"])

    def test_merge_additive_fields_and_switches(self):
        a = analyze("16小节，第3小节加入弦乐，禁鼓，连奏", "配乐")
        patch = dict(bars=12, bpm=140, legato=False, keepLead=True, forbidden=["bass", "bass"],
                     cues=[["keys", "enter", 3], ["pluck", "enter", 8]], techniques=["休止", "休止"])
        card = Suggestion("custom", "自选", "配器", patch)
        result, _ = apply(replace(a, suggestions=(card,)), {"custom"})
        self.assertEqual(result, replace(a.parsed, bars=12, bpm=140, legato=False, keepLead=True,
                                         forbidden=("bass", "drums"), techniques=("休止",),
                                         cues=(("keys", "enter", 3), ("pluck", "enter", 8))))

    def test_invalid_patch_cannot_bypass_intent_validation(self):
        a = analyze("16小节，第7小节进鼓", "配乐")
        for patch in ({"unknown": True}, {"density": 101}, {"space": True}, {"keepLead": 1},
                      {"tension": "未知曲线"}, {"techniques": ["假技法"]}, {"techniques": "休止"},
                      {"bars": 4}, {"forbidden": ["drums"]}, {"cues": [["drums", "enter", 5]]},
                      {"cues": [["drums", "enter"]]}):
            card = Suggestion("custom", "自选", "参数", patch)
            with self.subTest(patch=patch), self.assertRaises(RequestIssue):
                apply(replace(a, suggestions=(card,)), {"custom"})


if __name__ == "__main__":
    unittest.main()
