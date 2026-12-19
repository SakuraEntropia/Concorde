"""P1 invariants across language, score generation, desktop controls and replay."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from arrangement import material, project
import harness_replay as harness
import intent
from session import RequestIssue, ROLES
from song_form import AUTO
from test_cloud import DRAFT, Stub
from test_dynamics import shaped


def record(text, client=None, **kwargs):
    return harness.record(client, project(), text, "upper", (0, 64), True, 0, AUTO, 108, **kwargs)


class IntentTests(unittest.TestCase):
    def equivalent(self, *prompts):
        edit, run = record(prompts[0])
        for text in prompts[1:]:
            with self.subTest(text=text):
                other, trace = record(text)
                self.assertEqual(trace["input"]["intent"], run["input"]["intent"])
                self.assertEqual(trace["input"]["bpm"], run["input"]["bpm"])
                self.assertEqual(other.score, edit.score)
                self.assertEqual(trace["result"]["scoreSha256"], run["result"]["scoreSha256"])
                self.assertNotEqual(trace["result"]["traceSha256"], run["result"]["traceSha256"])
        return edit.score

    def test_canonical_genre_length_punctuation_and_order(self):
        song = self.equivalent(
            "写8小节配乐", "请帮我创作一首八小节的电影配乐！", "帮我写 ８ 小节，影视配乐……",
            "电影原声，八小节。", "8 bars cinematic", "配乐！\n八小节!",
            "纪录片，8小节", "8 bars film score", "8 bars documentary",
        )
        self.assertEqual((song["genre"], song["lengthQN"]), ("配乐", 32))

    def test_voiceover_windows_are_local_and_reject_conflicts(self):
        song = self.equivalent("纪录片配乐8小节，第3至4小节主旋律留白",
                               "配乐8小节，钢琴第三到第四小节休止",
                               "配乐8小节，第3–4小节无钢琴",
                               "配乐8小节，第3小节主旋律静音，第4小节主旋律休止")
        self.assertTrue(any(n[1] < 8 for n in song["upper"]))
        self.assertFalse(any(n[1] < 16 and n[1]+n[2] > 8 for n in song["upper"]))
        self.assertTrue(any(n[1] >= 16 for n in song["upper"]))
        for q in ("第5至3小节主旋律留白", "第3到9小节钢琴静音", "第0到2小节无鼓",
                  "第2至4小节无鼓，第3小节鼓进入"):
            with self.subTest(q=q), self.assertRaises(RequestIssue):
                intent.parse("纪录片配乐8小节，" + q)

    def test_independent_aliases_and_numbers(self):
        song = self.equivalent(
            "8小节电子，密集，明亮，空旷，人性化，连奏，无踏板，渐强，120 BPM",
            "电子舞曲！八小节。速度一百二十，密度：85；明暗=85；空间感85；律动偏移55，连奏，不用踏板，逐渐增强",
            "EDM,亮度85,密度八十五,留白85,律动55,legato,关闭踏板,越来越强,每分钟120拍,8 bars",
        )
        self.assertEqual(song["performance"], dict(timing=55, pedal=False, legato=True))
        self.equivalent("温柔，音符稀疏，阴暗，紧凑，整拍", "抒情！低密度，低亮度，少留白，不要切分音")

    def test_named_tempos_and_tension_can_be_set_independently(self):
        for words, bpm in (("慢板", 72), ("中速", 108), ("快节奏", 140)):
            self.assertEqual(intent.parse(words).bpm, bpm)
            self.assertEqual(intent.parse(words + "，速度110").bpm, 110)
        self.assertEqual(intent.parse("配乐，两次起伏"), intent.parse("配乐").override(tension="两次起伏"))

    def test_entrances_are_windows_not_global_bans(self):
        song = self.equivalent(
            "8小节电子，前两小节无鼓，第3小节加入鼓",
            "第3小节鼓组进入；八小节电子舞曲。",
            "电子 8 小节，鼓组从第三小节进入。",
            "8小节电子！从第三小节开始，加入架子鼓！",
            "电子八小节前两小节不要加鼓第三小节鼓点进入",
        )
        self.assertEqual(song["drums"][0][1], 8)
        self.assertEqual(intent.parse("第一小节没有鼓，第二小节开始加鼓").cues,
                         (("drums", "enter", 2),))
        song = self.equivalent("电子8小节，禁鼓", "八小节EDM，别加鼓点！", "8小节电子，全程无鼓组")
        self.assertFalse(song["drums"])
        song = material(project(), "摇滚，8小节，第四小节没有鼓，鼓第七小节退出")
        self.assertTrue(any(16 <= n[1] < 24 for n in song["drums"]))
        self.assertFalse(any(12 <= n[1] < 16 or n[1] >= 24 for n in song["drums"]))

    def test_instrument_does_not_steal_a_later_clause(self):
        song = self.equivalent(
            "8小节配乐，开头只有钢琴，第5小节加入弦乐",
            "8小节配乐，开头只有钢琴，弦乐第5小节进入",
        )
        self.assertEqual([r for r in ROLES if any(n[1] < 4 for n in song[r])], ["upper"])
        self.assertTrue(16 <= min(n[1] for n in song["keys"]) < 20)
        self.assertEqual(
            intent.parse("开头只有钢琴，第5小节撤掉弦乐").cues,
            (("keys", "exit", 5), ("upper", "onlyFirst", 1)),
        )
        for text in ("鼓组，从第3小节进入", "第三小节必须进鼓", "第3小节鼓组首次进入",
                     "鼓组必须在第3小节首次进入", "第3小节首次加入鼓组"):
            with self.subTest(text=text):
                self.assertEqual(intent.parse(text).cues, (("drums", "enter", 3),))

    def test_keep_melody_preserves_events_while_adding_accompaniment(self):
        source = project(True)
        original = deepcopy(source)
        self.assertTrue(source["upper"])
        for phrase in ("保留旋律", "保留主旋律"):
            edit, _ = harness.record(
                None, source, f"16小节配乐，{phrase}，生成伴奏", "upper",
                (0, source["lengthQN"]), True, 0, AUTO, 108,
            )
            self.assertEqual(edit.score["upper"], original["upper"])
            self.assertTrue(edit.score["keys"])
            self.assertEqual(source, original)
        for text in ("保留副旋律", "不要保留旋律", "仅保留旋律的节奏", "保留旋律走向"):
            self.assertFalse(intent.parse(text).keepLead, text)
        self.assertTrue(intent.parse("保留旋律只改伴奏").keepLead)
        self.assertFalse(intent.parse("保留旋律", partial=True).keepLead)

    def test_required_tracks_conflict_before_model_call(self):
        for text, role, when in (
            ("全程无鼓，第3小节加入鼓", "鼓组", "第3小节"),
            ("必须出现弦乐，禁用弦乐", "弦乐", "全曲"),
            ("全曲禁止鼓组，鼓组必须出现", "鼓组", "全曲"),
            ("前四小节无鼓，第三小节必须进鼓", "鼓组", "第3小节"),
        ):
            with self.subTest(text=text):
                client = Stub(DRAFT)
                with self.assertRaises(RequestIssue) as caught:
                    record(text, client)
                self.assertIn(role, str(caught.exception))
                self.assertIn(when, str(caught.exception))
                self.assertRegex(str(caught.exception), "取消|调整|修改|移除")
                self.assertFalse(client.calls)

    def test_named_sections_and_techniques(self):
        score = self.equivalent(
            "配乐，雾港3小节 → 追逐5小节 → 黎明2小节，三连音，弱起",
            "电影配乐！\n雾港（三小节）->追逐（五小节）->黎明（两小节）\n三连拍，弱拍起奏。",
        )
        self.assertEqual([s["name"] for s in score["sections"]], ["雾港", "追逐", "黎明"])
        self.assertEqual(score["lengthQN"], 40)

    def test_overrides_do_not_reseed_or_modify_the_input(self):
        base = intent.parse("8小节配乐，密度15，亮度60，空间感30，连奏，踏板，速度100")
        changed = base.with_values({"density": "85"})
        self.assertEqual(changed.packet(), dict(base.packet(), density=85))
        self.assertEqual(intent.Intent.from_packet(json.loads(json.dumps(base.packet()))), base)
        original = material(project(), base)
        self.assertGreater(len(material(project(), changed)["upper"]), len(original["upper"]))
        for field, value in (("timing", 65), ("legato", False), ("pedal", False)):
            adjusted = material(project(), base.override(**{field: value}))
            self.assertEqual(adjusted, dict(original, performance=dict(original["performance"], **{field: value})))
        self.assertEqual(material(project(), base.override(bpm=138)), original)
        self.assertEqual(base.density, 15)
        self.assertNotEqual(original["upper"], material(shaped([], take=2), base)["upper"])

    def test_inherit_project_controls_and_preserve_user_material(self):
        doc = shaped([], density=15, timing=34)
        src = deepcopy(doc)
        song = material(doc, "配乐")
        self.assertEqual(song["performance"]["timing"], 34)
        self.assertGreater(len(material(doc, "配乐，密度85")["upper"]), len(song["upper"]))
        self.assertEqual(doc, src)
        edit, _ = harness.record(None, song, "前两小节不改，写16小节电子", "upper",
                                 (0, 64), True, 0, AUTO, 108)
        for r in ROLES:
            self.assertEqual([n for n in song[r] if n[1] < 8], [n for n in edit.score[r] if n[1] < 8])
        self.assertEqual(edit.score["harmony"][:2], song["harmony"][:2])
        partial = intent.parse("改第1小节，速度130", partial=True)
        self.assertIsNone(partial.bars)
        self.assertIsNone(partial.bpm)

    def test_repeat_uses_the_same_motif_until_the_user_edits_the_score(self):
        first, previous = record("写八小节电影配乐，密度35")

        def again(doc, prompt):
            return harness.record(
                None, doc, prompt, "upper", (0, doc["lengthQN"]), True, 0, AUTO, 108,
                previous=previous,
            )

        second, trace = again(first.score, "配乐！8小节，密度35。")
        self.assertEqual(second.score, first.score)
        self.assertEqual(trace["input"]["doc"], previous["input"]["doc"])
        self.assertEqual(harness.replay(trace).score, first.score)
        dense, _ = again(first.score, "配乐，8小节，密度85")
        self.assertEqual(dense.score, record("配乐，8小节，密度85")[0].score)
        edited = deepcopy(first.score)
        note = edited["upper"][0]
        edited["locks"] = [dict(id=note[0], field="pitch", value=note[3])]
        result, trace = again(edited, "配乐，8小节，密度85")
        self.assertEqual(trace["input"]["doc"], edited)
        self.assertIn(note, result.score["upper"])

    def test_reject_invalid_or_contradictory_controls(self):
        for text in ("写3小节", "65小节", "速度200", "密度101", "空间感-1", "明暗3.5",
                     "写8小节，写16小节", "密度20，密度80", "8小节，第9小节加入鼓",
                     "前四小节无鼓，第3小节加入鼓", "全程无鼓，鼓第3小节进入",
                     "8小节，前奏2小节→尾声2小节"):
            with self.subTest(text=text), self.assertRaises(RequestIssue):
                intent.parse(text)
        base = intent.parse("配乐")
        for fields in (dict(unknown=0), dict(bpm=True), dict(pedal=1), dict(bars=3)):
            with self.subTest(fields=fields), self.assertRaises(RequestIssue):
                base.override(**fields)

    def test_cloud_normalizes_covered_requests_and_keeps_free_text(self):
        a, first = record("写4小节配乐，速度120，无鼓", Stub(DRAFT))
        b, second = record("请帮我创作一首四小节的电影配乐！120 BPM，不要鼓组。", Stub(DRAFT))
        self.assertEqual(first["calls"], second["calls"])
        self.assertEqual(a.score, b.score)
        packet = json.loads(first["calls"][0]["request"]["messages"][1]["content"])
        self.assertEqual(packet["intent"], first["input"]["intent"])
        self.assertEqual(packet["bpm"], 120)
        self.assertNotEqual(first["input"]["prompt"], second["input"]["prompt"])
        free = "电影配乐，像雨夜里最后一班火车渐行渐远"
        self.assertEqual(intent.cloud_request(free), free)
        with patch("intent.parse", side_effect=AssertionError), patch("intent.cloud_request", side_effect=AssertionError):
            self.assertEqual(harness.replay(first).score, a.score)

    def test_replay_uses_frozen_intent_with_overrides(self):
        parsed = intent.parse("配乐").override(bars=8, light=90, pedal=True, bpm=130)
        edit, run = record("配乐", intent=parsed)
        self.assertEqual(run["schema"], "concorde.run/2")
        self.assertEqual(run["input"]["bpm"], 130)
        self.assertEqual(run["input"]["intent"], parsed.packet())
        with patch("intent.parse", side_effect=AssertionError):
            self.assertEqual(harness.replay(run).score, edit.score)
        run["input"]["intent"]["schema"] = "future"
        with self.assertRaises(harness.ReplayError):
            harness.replay(run)

    def test_p0_recording_keeps_original_variation(self):
        old = dict(
            schema="concorde.run/1", model=None, calls=[], kept=[],
            input=dict(doc=project(), request="写8小节配乐", role="upper", span=[0, 64],
                       modern=True, control=0, genre=AUTO, bpm=108, block=None, history=[], instruments={}),
            result=dict(
                scoreSha256="2369ac3776fb6a96ea0dbad69e1608d1fb62ae59b0ac19ca321e42fba239b99d",
                traceSha256="e29909f1692104e76ff224c8226785ab1857290bbd60e2a63857a3dcc5dfa3c0",
                plan=None, role="upper",
            ),
        )
        self.assertEqual(harness.replay(old).score["lengthQN"], 32)

    def test_cli_inspect_and_override_across_processes(self):
        def invoke(*args, seed):
            return subprocess.check_output(
                [sys.executable, str(Path(harness.__file__)), *args],
                env=dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONIOENCODING="utf-8"),
                encoding="utf-8",
            )

        opts = ("--set", "density=25", "--set", "pedal=true", "--set", "bpm=125")
        packet = json.loads(invoke("intent", "8小节配乐", *opts, seed=42))
        self.assertEqual((packet["density"], packet["pedal"], packet["bpm"]), (25, True, 125))
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "test.concorde-run"
            invoke("record", "写八小节电影配乐！", *opts, "-o", trace, seed=99)
            self.assertEqual(harness.read(trace)["input"]["intent"], packet)
            self.assertEqual(harness.replay_project(trace)["bpm"], 125)
            source = Path(tmp) / "music.intent.json"
            other = Path(tmp) / "other.concorde-run"
            invoke("intent", "8小节配乐", *opts, "-o", source, seed=2)
            invoke("record", "--intent-file", source, "--set", "bpm=130", "-o", other, seed=3)
            self.assertEqual(harness.read(other)["input"]["bpm"], 130)
            self.assertEqual(harness.read(other)["input"]["intent"], dict(packet, bpm=130))
            self.assertEqual(harness.replay_project(trace)["score"], harness.replay_project(other)["score"])
            self.assertIn(harness.read(trace)["result"]["scoreSha256"],
                          invoke("replay", trace, seed=123))


if __name__ == "__main__":
    unittest.main()
