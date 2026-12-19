"""The bundled score, MIDI and edit locations must describe the same cue."""

import csv
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cue_sheet
import composer
import harness_replay
import midi_import
import midi_selection
from performance import played
import projects
import phrase_plan
import score_agent
from session import ROLES, ROOT, review
from song_form import AUTO
from test_midi_composer import Fixture


class Documentary(unittest.TestCase):
    def setUp(self):
        self.data = projects.read(Path(__file__).with_name("assets") / "Tide-Line.concorde")
        self.score = self.data["score"]

    def test_cue_and_voiceover(self):
        self.assertEqual(self.data["bpm"], 80)
        self.assertEqual(self.score["lengthQN"], 64)
        self.assertFalse(self.data.get("rack"))
        self.assertEqual(review(self.score, True)["verdict"], "pass")
        self.assertTrue(all(self.score[role] for role in ROLES))
        self.assertFalse(any(n[1] < 32 and n[1]+n[2] > 16 for n in self.score["upper"]))
        cues = cue_sheet.sections(self.score)
        self.assertEqual([c.name for c in cues], ["潮痕", "口述", "破浪", "归岸"])
        self.assertEqual([c.row(80)[2] for c in cues],
                         ["00:00.000", "00:12.000", "00:24.000", "00:36.000"])
        self.assertEqual(cues[-1].row(80)[3], "00:48.000")
        self.assertEqual(cues[-1].row(60)[3], "01:04.000")
        self.assertEqual(cue_sheet.timestamp(1/480, 80), "00:00.002")

    def test_midi_import(self):
        for name, count in (("Tide-Line", 211), ("Tide-Line-Motif", 7)):
            imported = midi_import.read(ROOT / "docs" / "examples" / (name + ".mid"))
            self.assertEqual(imported["bpm"], 80)
            self.assertEqual(sum(len(imported["score"][r]) for r in ROLES), count)
            # The complete MIDI includes the project's performed timing.
            expected = played(self.score, "upper")
            if name.endswith("Motif"):
                expected = [n for n in self.score["upper"] if n[1] < 8]
            self.assertEqual([(round(n[1]*480), n[3]) for n in expected],
                             [(round(n[1]*480), n[3]) for n in imported["score"]["upper"]])

    def test_local_menu_promises_match_each_candidate(self):
        original = deepcopy(self.score)
        for span, expected in [((32, 48), ["发展动机", "让出对白", "靠近转场", "留出呼吸"]),
                               ((16, 32), ["对白后进入", "铺底"])]:
            region = score_agent.select(self.score, "upper", span)
            ideas = score_agent.suggestions(self.score, region, local_midi=True)
            self.assertEqual([i[0] for i in ideas], expected)
            before = [n for n in self.score["upper"] if n[0] in region.ids]
            for label, reason, prompt in ideas:
                with self.subTest(label=label):
                    self.assertTrue(reason)
                    edits = midi_selection.candidates(self.score, prompt, "upper", span,
                                                      region.ids, True)
                    self.assertGreaterEqual(len(edits), 2)
                    for edit in edits:
                        edit.contract.verify(self.score, edit.score)
                        outside = lambda rows: [n for n in rows if not span[0] <= n[1] < span[1]]
                        self.assertEqual(outside(edit.score["upper"]), outside(self.score["upper"]))
                        after = [n for n in edit.score["upper"] if span[0] <= n[1] < span[1]]
                        self.assertTrue(after)
                        if not before:
                            self.assertTrue(all(n[4] <= 54 and n[1]+n[2] <= 32 for n in after))
                            if label == "对白后进入":
                                self.assertEqual(after[0][1], 24)
                            else:
                                self.assertTrue(all(n[2] >= 2 for n in after))
                            continue
                        changed = {k for a, b in zip(before, after, strict=True)
                                   for k in range(6) if a[k] != b[k]}
                        if label == "发展动机":
                            self.assertEqual(changed, {3})
                            self.assertEqual(before[:2], after[:2])
                        elif label == "留出呼吸":
                            self.assertEqual(changed, {2})
                            self.assertTrue(all(a[2] > b[2] for a, b in zip(before, after)))
                        elif label == "让出对白":
                            self.assertEqual(changed, {4})
                            self.assertTrue(all(a[4] > b[4] for a, b in zip(before, after)))
                        else:
                            self.assertEqual(changed, {4})
                            levels = [n[4] for n in after]
                            self.assertEqual(sorted(levels), levels)
                            self.assertGreater(levels[-1], levels[0])
        self.assertEqual(self.score, original)

    def test_csv_and_local_guide(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "cue.csv"
            self.score["sections"][0]["name"] = ' =SUM(1,2)'
            cue_sheet.export(path, self.score, 80)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.reader(stream))
            self.assertEqual(rows[1][0], "' =SUM(1,2)")
            self.assertEqual(rows[3], ["破浪", "9–12", "00:24.000", "00:36.000", "00:12.000", "80"])
        region = score_agent.select(self.score, "upper", (16, 32))
        self.assertEqual(region.block(), (set(), (16, 32)))
        priors = score_agent.brief(self.score, "纪录片，旁白换气时接回主题",
                                   "", "upper", region.span, region.ids)["priors"]
        self.assertTrue({"spotting", "dialogue", "theme"} <= set(priors))

    def test_motif_development_recap_and_silence_with_generated_notes(self):
        doc = midi_import.read(ROOT / "docs/examples/Tide-Line-Motif.mid")["score"]
        prompt = ("人物在门口停下，认出旧友。写成 8 小节电影配乐，保留前两小节每个音，"
                  "第 3 至 4 小节主旋律留白，第 5 小节低音进入，全程无鼓")
        for engine in (None, Fixture()):
            with self.subTest(local=bool(engine)):
                edit, run = harness_replay.record(engine, doc, prompt, "upper", (0, 16),
                                                 True, 0, AUTO, 80, intent=composer.analyze(prompt))
                score = edit.score
                self.assertEqual(score["lengthQN"], 32)
                self.assertFalse(score["drums"])
                self.assertEqual(score["bass"][0][1], 16)
                self.assertEqual([n for n in score["upper"] if n[1] < 16], doc["upper"])
                first = phrase_plan.signature(doc["upper"], 0, 4)
                self.assertEqual(first, phrase_plan.signature(score["upper"], 24, 28))
                self.assertTrue(phrase_plan.inspect(score)[-1]["headRetained"])
                cell = phrase_plan.signature(score["upper"], 16, 20)
                self.assertEqual([round((n[0]-first[0][0])*480*.75) for n in first],
                                 [round(n[0]*480) for n in cell])
                self.assertEqual(harness_replay.replay(run).score, score)
