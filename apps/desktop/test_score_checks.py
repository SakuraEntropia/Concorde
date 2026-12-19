"""P4. Shared requirements, synthetic sources, real local pipeline and mock transport."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from arrangement import demo
import deepseek
import dynamics
import edit_contract as ec
import harness_replay as runs
import intent
import orchestration
import semantic_intent as sem
from session import RequestIssue
from song_form import AUTO
from test_cloud import Stub
from test_contract import seed, SCORE


PROMPT = "8小节配乐，锁定主旋律，修改伴奏，禁鼓，第五小节入弦乐，雨夜"


def source():
    doc = seed()
    doc["drums"] = [["old", 0, 1, 36, 85, 0]]
    doc["bass"] = [["anchor", 8, 1, 43, 66, 0]]
    doc["locks"] = [dict(id="anchor", field="velocity", value=66)]
    return doc


def draft():
    return dict(SCORE, tracks={"keys": [[16, 2, 55, 72], [28, 2, 57, 70]]})


def record(src, client=None, text=PROMPT, doc=None):
    return runs.record(client, src, text, "upper", (0, src["lengthQN"]), True, 0, AUTO, 108,
                       intent=doc or sem.analyze(text))


class ScoreChecks(unittest.TestCase):
    def test_two_backends_and_final_mix(self):
        doc = sem.analyze(PROMPT).add("孤独")
        for client in (None, Stub(draft())):
            with self.subTest(cloud=bool(client)):
                src = source()
                edit, run = record(src, client, doc=doc)
                song = edit.score
                self.assertEqual(song["upper"], src["upper"])
                self.assertIn(src["bass"][0], song["bass"])
                self.assertEqual(song["locks"], src["locks"])
                self.assertFalse(song["drums"])
                self.assertEqual(min(n[1] // 4 for n in song["keys"]), 4)
                self.assertFalse(any(c.problem for c in edit.checks))
                self.assertTrue(any(c.source == "project" and c.first == 3 for c in edit.checks))
                self.assertTrue(any(c.source == "manual" and c.status == "仅供参考"
                                    and c.label == "孤独" for c in edit.checks))
                for role in ("drums", "keys"):
                    with self.assertRaisesRegex(ec.TrackIssue, "鼓组|弦乐"):
                        runs.accepted(run, song, dict(song, **{role: src[role]}))
                self.assertEqual(run["kept"], [])
                accepted = runs.accepted(run, song, song)
                replay = runs.replay(json.loads(json.dumps(accepted)))
                self.assertEqual(replay.checks, edit.checks)
                self.assertEqual(replay.score, song)
                self.assertEqual(src, source())

    def test_exact_pitch_edit_respects_velocity_only_lock(self):
        src = demo()
        edit, run = runs.record(None, src, "上移2半音", "lower", (0, 8), True, 100, AUTO, 108)
        note = edit.score["lower"][1]
        self.assertNotEqual(note[3], src["lower"][1][3])
        self.assertEqual(note[4], src["lower"][1][4])
        self.assertEqual(runs.accepted(run, edit.score, edit.score), run)
        self.assertEqual(runs.replay(run).score, edit.score)
        with self.assertRaises(ec.TrackIssue):
            runs.accepted(run, edit.score, dict(edit.score, locks=[]))
        wrong = deepcopy(edit.score)
        wrong["lower"][1][4] += 1
        with self.assertRaises(ValueError):
            runs.accepted(run, edit.score, wrong)

    def test_direct_prompt_references_and_tempo(self):
        src = source()
        edit, run = runs.record(None, src, PROMPT + "，速度95", "upper", (0, 64), True, 0, AUTO, 108)
        self.assertTrue(any(c.label == "雨夜" and not c.strict for c in edit.checks))
        self.assertTrue(any(c.target == "bpm" and c.strict for c in edit.checks))
        run["input"]["bpm"] = 110
        with self.assertRaisesRegex(ec.TrackIssue, "95 BPM"):
            runs.accepted(run, edit.score, edit.score)

    def test_model_cannot_replace_lead_or_exceed_edit_scope_on_retry(self):
        src = source()
        client = Stub(dict(draft(), tracks={"upper": [[0, 2, 76, 88]]}))
        with self.assertRaisesRegex(RequestIssue, "保留主旋律") as failure:
            record(src, client)
        self.assertEqual(failure.exception.checks[0].target, "upper")
        self.assertEqual(src, source())
        self.assertEqual(len(client.calls), 4)
        for call in client.calls:
            info = json.loads(call["messages"][1]["content"])
            self.assertTrue(info["constraints"]["keepLead"])

    def test_conflicts_before_material_or_transport(self):
        for prompt in ("禁鼓，第五小节入鼓", "禁鼓，入鼓", "禁鼓 + 入鼓", "前5小节无鼓，第5小节进鼓",
                       "第2小节禁止鼓组，第2小节加入鼓", "禁用贝斯", "锁定主旋律，第5小节入钢琴"):
            for client in (None, Stub(draft())):
                with self.subTest(text=prompt, cloud=bool(client)), patch(
                    "arrangement.material", side_effect=AssertionError("must not arrange")
                ):
                    src = source()
                    with self.assertRaisesRegex(RequestIssue, "鼓组|贝斯|主旋律"):
                        record(src, client, prompt)
                    self.assertEqual(src, source())
                    if client:
                        self.assertFalse(client.calls)

    def test_rejected_decision_not_resurrected(self):
        doc = sem.analyze("8小节配乐，禁鼓，第五小节入鼓，雨夜")
        forbid = next(i for i in doc.items if i.value.controls.forbidden)
        doc = doc.decide(forbid.ref, "reject")
        for client in (None, Stub(dict(SCORE, tracks={"drums": [[16, 1, 36, 80]]}))):
            edit, _ = record(source(), client, doc=doc)
            self.assertEqual(edit.score["drums"][0][1], 16)
            self.assertNotIn("drums", edit.contract.forbidden)

    def test_all_lock_fields_track_and_id_are_checked(self):
        src = source()
        contract = intent.parse(PROMPT).contract()
        song, _ = record(src)
        for change in ("pitch", "time", "id", "duration", "lock", "track", "lead"):
            score = deepcopy(song.score)
            note = next(n for n in score["bass"] if n[0] == "anchor")
            if change == "lock":
                score["locks"].clear()
            elif change == "lead":
                score["upper"][0][4] -= 1
            elif change == "track":
                score["bass"].remove(note)
                score["pluck"].append(note)
            else:
                index = ("id", "time", "duration", "pitch").index(change)
                note[index] = "new" if index == 0 else note[index] + 1
            with self.subTest(change=change), self.assertRaisesRegex(ec.TrackIssue, "主旋律|贝斯"):
                contract.verify(src, score)

    def test_silence_includes_sustained_notes_and_scope_end_is_exclusive(self):
        src = source()
        score = deepseek.decode(draft())
        contract = intent.parse("第4小节禁鼓，弦乐第8小节退出").contract()
        score["drums"] = [["bleed", 11, 2, 36, 85, 0]]
        failures = [c for c in contract.checks(src, score) if c.problem]
        self.assertEqual({(c.target, c.first) for c in failures}, {("drums", 4), ("keys", 8), ("bass", 3)})
        score["drums"][0][2] = 1
        score["keys"].pop()
        score["bass"], score["locks"] = src["bass"], src["locks"]
        contract.verify(src, score)

    def test_disjoint_curves_and_overlap(self):
        for text in ("前四小节渐强，后四小节渐弱", "第1-4小节渐强，第5至8小节渐弱",
                     "第一至第四小节渐强，第五至第八小节渐弱",
                     "前4小节渐强后4小节渐弱", "前半段渐强，后半段渐弱"):
            request = "8小节配乐，" + text
            doc = sem.analyze(request)
            parsed = doc.compile().intent
            self.assertEqual(intent.parse(request), parsed)
            self.assertEqual(intent.Intent.from_packet(parsed.packet()), parsed)
            _, energy, drawn = dynamics.levels({}, (), deepseek.decode(draft()), intent=parsed)
            self.assertTrue(drawn and energy[0] < energy[3] and energy[4] > energy[7])
            edit, run = record(source(), doc=doc)
            self.assertEqual(runs.replay(run).checks, edit.checks)
            self.assertEqual([(x.first, x.last) for x in edit.checks if x.target == "tension"
                              and not x.strict], [(1, 4), (5, 8)])
        client = Stub(draft())
        with self.assertRaisesRegex(RequestIssue, "第4.*渐强.*渐弱"):
            record(source(), client, "8小节，第1至4小节渐强，第4至8小节渐弱")
        self.assertFalse(client.calls)

    def test_offline_bounded_repair_uses_only_available_notes(self):
        govern = orchestration.govern
        src = source()

        def drop_keys(doc, *args):
            govern(doc, *args)
            doc["keys"] = []

        with patch("orchestration.govern", side_effect=drop_keys):
            edit, _ = record(src)
            self.assertEqual(edit.score["keys"][0][1], 16)
            self.assertEqual(src, source())
            with patch("orchestration.materialize", return_value=[]):
                with self.assertRaisesRegex(RequestIssue, "弦乐.*第5"):
                    record(src)
        self.assertEqual(src, source())

    def test_cloud_form_and_entry_rechecked_after_repair(self):
        class Repair(Stub):
            def call(self, payload):
                if len(self.calls) == 2:
                    self.calls.append(payload)
                    return draft()
                return super().call(payload)

        prompt = PROMPT.replace("8小节配乐", "配乐，原句2小节→续写6小节")
        for wrong in (dict(draft(), sections=[["原句", 3, 40], ["续写", 5, 60]]),
                      dict(draft(), tracks={"keys": [[15, 2, 55, 72]]})):
            src = source()
            client = Repair(wrong)
            edit, _ = record(src, client, prompt)
            self.assertEqual(len(client.calls), 4)
            self.assertIn("小节", client.calls[2]["messages"][-1]["content"])
            self.assertEqual(edit.score["sections"][0]["endQN"], 8)
            self.assertEqual(edit.score["keys"][0][1], 16)
            bad = Stub(wrong)
            with self.assertRaisesRegex(RequestIssue, "原工程已保留") as caught:
                record(src, bad, prompt)
            self.assertTrue(any(c.problem for c in caught.exception.checks))
            self.assertEqual(len(bad.calls), 4)
            self.assertEqual(src, source())
