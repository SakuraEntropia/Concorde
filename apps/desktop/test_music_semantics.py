"""Specification and regression checks for offline interpretation, IR and rendering."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import audio
from file_menu import blank_score
from generation_engine import GenerationRequest, RuleEngine, ConcordeMidiEngine
import harness_replay
from intent import Intent
import midi_import
from music_ir import MusicIR, tick, marker, check_parameters
from music_theory_catalog import CATALOG, LEVELS
from music_translator import translate, switch
from performance import PPQ
import projects
from scene_studio import STORIES, EXAMPLES, PRO_EXAMPLE
from session import ROLES, RequestIssue

DRAMA, COMIC, BRAND, GAME = STORIES.values()


class Lexicon(unittest.TestCase):
    def test_vocabulary(self):
        counts = Counter(c["category"] for c in CATALOG.values())
        self.assertEqual(len(counts), 10)
        self.assertGreaterEqual(min(counts.values()), 6)
        self.assertGreaterEqual(counts["影视配乐 Film Scoring"], 15)
        self.assertEqual(set(CATALOG), {c["id"] for c in CATALOG.values()})
        for cid, c in CATALOG.items():
            with self.subTest(cid=cid):
                self.assertIn(c["execution_level"], LEVELS)
                self.assertTrue(c["name_zh"] and c["name_en"] and c["explanation"])
                self.assertLessEqual(set(c["related_concepts"] + c["conflicts"]), CATALOG.keys())
                self.assertEqual(set(c["parameters"]), set(c["valid_ranges"]))
                check_parameters(cid, c["default_values"])
                Intent.from_packet({**Intent().packet(), **c["intent_patch"]})
                for name in (c["name_zh"], c["name_en"]):
                    self.assertIn(cid, translate("使用 " + name).music_concepts)

    def test_all_acceptance_inputs(self):
        expected = ("dialogue_underscoring sparse_texture hit_point general_pause minor_second_dissonance half_cadence",
                    "build_up hit_point impact ostinato dynamic_contrast",
                    "dialogue_underscoring sparse_texture hit_point stinger button_ending",
                    "drone crescendo ostinato hit_point dramatic_accent abrupt_cutoff",
                    "chromatic_descent tremolo minor_second_dissonance half_cadence preserve_lead")
        for raw, terms in zip([*STORIES.values(), PRO_EXAMPLE], expected):
            ir = translate(raw)
            self.assertLessEqual(set(terms.split()), set(ir.music_concepts))
            self.assertEqual(translate(raw), ir)
            self.assertEqual(ir.raw_text, raw)
            self.assertEqual(MusicIR.from_json(ir.to_json()), ir)
            self.assertTrue(ir.compile().checked())
        self.assertEqual(translate(GAME).music_concepts.count("hit_point"), 2)
        self.assertTrue(all(e["origin"] == "explicit" for e in translate(PRO_EXAMPLE).timeline_events))

    def test_source_and_ranges(self):
        raw = "  " + DRAMA + "\n"
        ir = translate(raw)
        self.assertEqual(ir.raw_text, raw)
        self.assertEqual(ir.scene["characters"], ["女主", "男主"])
        self.assertEqual(ir.scene["source"], "rule")
        self.assertEqual(ir.event("dialogue:0")["end"], 10)
        self.assertEqual(ir.event("cold")["source"], "rule")
        self.assertTrue(ir.scene["shots"] and ir.scene["ending"] and ir.scene["emotions"])
        e = translate("2到4秒旁白").event("dialogue:0")
        self.assertEqual((e["start"], e["end"]), (2, 4))

    def test_alternatives_and_manual_choice(self):
        ir = translate("紧张，结尾留悬念")
        self.assertGreaterEqual(len(ir.event("tension")["alternatives"]), 4)
        switch(ir, "ending", "delayed_resolution")
        self.assertEqual(ir.compile().references[0]["concept_id"], "delayed_resolution")
        switch(ir, "ending", "abrupt_cutoff")
        self.assertEqual(ir.compile().events[0]["concept_id"], "abrupt_cutoff")
        self.assertEqual(translate("紧张，结尾留悬念。", previous=ir).event("ending")["concept_id"], "abrupt_cutoff")

    def test_provider_allowlist(self):
        class Provider:
            payload = {"concepts": ["legato"]}
            def suggest(self, _):
                return self.payload
        p = Provider()
        self.assertEqual(translate("短剧", provider=p).event("llm:legato")["origin"], "llm")
        for payload in ({"concepts":["legato"],"code":"ignored"}, {"concepts":["unknown"]}, None):
            p.payload = payload
            ir = translate(DRAMA, provider=p)
            self.assertEqual(ir.music_concepts, translate(DRAMA).music_concepts)
            self.assertTrue(ir.warnings)


class PortablePlan(unittest.TestCase):
    def test_tempo_and_grid(self):
        self.assertEqual(PPQ, 480)
        self.assertEqual(tick(14, 108), 12096)
        for bpm in (50, 108, 120, 190):
            m = marker(14, bpm, 16)
            self.assertEqual(m["bar"], round(14*bpm/240)+1)
            self.assertEqual(m["target_tick"], 14*bpm*8)
            self.assertIsNone(m["actual_tick"])
        m = marker(14, 108, 16)
        self.assertAlmostEqual(m["deviation"], -2/3)
        self.assertEqual(translate(PRO_EXAMPLE).time_markers[0]["target_tick"], 7*4*480)

    def test_schema_and_ranges(self):
        ir = translate(DRAMA)
        for change in (dict(schema="future"), dict(unrecognized=True), dict(ppq=24), dict(bpm=0),
                       dict(accepted_suggestions=["fake"]), dict(meter="6/8")):
            with self.assertRaises(ValueError):
                MusicIR.from_packet({**ir.packet(), **change})
        for attr, v in (("pitch", -2), ("velocity", 140), ("duration", 0), ("pitch", True)):
            other = deepcopy(ir)
            other.change("hit:0", attr, v)
            self.assertTrue(other.compile().conflicts)
            with self.assertRaises(ValueError):
                other.to_json()
        packet = ir.packet()
        packet["timeline_events"][0]["script"] = "invalid"
        with self.assertRaises(ValueError):
            MusicIR.from_packet(packet)

    def test_confirmed_snapshot_and_chinese_bar(self):
        ir = translate(DRAMA)
        ir.change("sparse", "density", 43)
        packet = ir.packet()
        self.assertEqual(packet["intent"]["density"], 43)
        packet["intent"]["density"] = 12
        with self.assertRaises(ValueError):
            MusicIR.from_packet(packet)
        self.assertEqual(translate("第八小节加入小二度不协和").time_markers[0]["bar"], 8)

    def test_rejected_cards_do_not_leak(self):
        for text in ("使用切分、连奏、三连音", "使用渐强，保留主旋律", DRAMA):
            plan = translate(text, selected=set()).compile()
            self.assertEqual(plan.events, [])
            self.assertFalse(plan.checked().techniques)
            self.assertFalse(plan.intent.keepLead or plan.intent.syncopation or plan.intent.legato or plan.intent.tension)
            self.assertIsNone(plan.intent.density)

    def test_reanalysis_locks_and_priority(self):
        ir = translate(DRAMA)
        ir.select("pause", False)
        ir.change("sparse", "density", 47)
        ir.lock("sparse", "density", True)
        for fn in (lambda: switch(ir, "sparse", "underscoring"), lambda: ir.select("sparse", False),
                   lambda: ir.change("sparse", "density", 39)):
            with self.assertRaises(ValueError):
                fn()
        ir = translate(DRAMA + "密度80", previous=ir)
        self.assertEqual(ir.compile().checked().density, 47)
        self.assertIn("pause", ir.rejected_suggestions)
        self.assertEqual(translate("空镜", previous=ir).compile().checked().density, 47)
        self.assertEqual(MusicIR.from_json(ir.to_json()), ir)

    def test_conflicts(self):
        for raw in ("全曲禁鼓，第8秒进鼓", "第8秒进鼓，第12秒鼓组进入", "第7秒全体休止，第7秒强制重音",
                    "全曲渐强，第8秒渐弱", "锁定主旋律并改写主旋律", "第60秒产品出现，8小节",
                    "使用稀疏织体和密集织体", "使用半终止、正格终止", "第3秒反转，第3秒反转"):
            with self.subTest(raw=raw):
                ir = translate(raw)
                self.assertTrue(ir.compile().conflicts)
                with self.assertRaises(RequestIssue):
                    GenerationRequest.from_ir(blank_score(), ir)

    def test_original_presets(self):
        for raw in EXAMPLES.values():
            self.assertTrue(translate(raw).compile().checked())
        ir = translate(EXAMPLES["短剧"])
        self.assertIn(("drums", "enter", 7), ir.compile().checked().cues)
        ir.select("hit:0", False)
        self.assertFalse(ir.compile().checked().cues)

    def test_timed_curves_can_be_resolved_before_generation(self):
        from intent import parse
        text = "全曲渐强，第8秒渐弱"
        with self.assertRaises(RequestIssue):
            parse(text)
        ir = translate(text)
        self.assertEqual(ir.raw_text, text)
        self.assertEqual(ir.event("term:decrescendo:0")["start"], 8)
        self.assertTrue(ir.compile().conflicts)
        ir.select("term:decrescendo:0", False)
        self.assertEqual(ir.compile().checked().tension, "渐强")


class Renderer(unittest.TestCase):
    def generate(self, raw, score=None):
        score = score or blank_score()
        req = GenerationRequest.from_ir(score, translate(raw, project=score))
        with patch("socket.socket.connect", side_effect=AssertionError), patch("local_midi.Client", side_effect=AssertionError):
            result = RuleEngine().generate(req)
        self.assertIsNone(result.model_version)
        self.assertEqual(result.run["calls"], [])
        self.assertTrue(result.validation["review"])
        self.assertEqual(harness_replay.replay(result.run).score, result.score)
        return result

    def test_timed_notes_and_pause(self):
        run = self.generate(DRAMA)
        hits = {e["concept_id"]:e for e in run.applied_constraints["events"]}
        self.assertEqual(hits["hit_point"]["actual_tick"], 12096)
        self.assertEqual(run.score["harmony"][-1], "G:maj")
        self.assertTrue({59,60} <= {n[3] for n in run.score["keys"] if round(n[1]*480)==12096})
        for role in ROLES:
            for n in run.score[role]:
                self.assertFalse(round(n[1]*480)<12096 and round((n[1]+n[2])*480)>11856)
                if n[1] < 18:
                    self.assertLessEqual(n[4], 48)

    def test_protection_and_references(self):
        seed = self.generate(BRAND).score
        self.assertEqual(self.generate(PRO_EXAMPLE, seed).score["upper"], seed["upper"])
        run = self.generate("使用 Braam 和 Counterpoint")
        self.assertEqual(len(run.unexecuted), 2)
        self.assertFalse(run.applied_constraints["events"])
        with self.assertRaises(RequestIssue):
            ConcordeMidiEngine().generate(None)

    def test_locked_note_cannot_be_erased(self):
        source = self.generate(DRAMA).score
        n = source["upper"][0]
        source["locks"] = [dict(id=n[0], field="pitch", value=n[3])]
        before = deepcopy(source)
        ir = translate("全体休止", project=source)
        key = ir.timeline_events[0]["id"]
        ir.change(key, "start", n[1] * 60/108)
        ir.change(key, "end", (n[1] + 1) * 60/108)
        with self.assertRaises(RequestIssue):
            RuleEngine().generate(GenerationRequest.from_ir(source, ir))
        self.assertEqual(before, source)

    def test_exports(self):
        run = self.generate("4小节，120BPM，第3秒产品出现")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test"
            audio.midi(path.with_suffix(".mid"), run.score, 120)
            self.assertEqual(midi_import.read(path.with_suffix(".mid"))["bpm"], 120)
            audio.render(path.with_suffix(".wav"), run.score, 120, [False]*6)
            with wave.open(str(path.with_suffix(".wav")), "rb") as wav:
                self.assertEqual(wav.getnframes(), 8 * wav.getframerate())
                self.assertTrue(any(wav.readframes(wav.getnframes())))
            harness_replay.save(path, run.run)
            project = harness_replay.replay_project(path)
            projects.save(path, project)
            self.assertEqual(projects.read(path)["music_ir"], run.run["input"]["music_ir"])
            project.pop("music_ir")
            projects.save(path, project)
            self.assertEqual(projects.read(path), project)
