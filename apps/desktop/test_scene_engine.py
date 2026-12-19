"""Offline tests. Run scene_examples.py --compare DIR separately for real inference."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import harness_replay
import local_midi
import midi_adapters as adapters
from file_menu import blank_score
from generation_engine import ConcordeMidiEngine, RuleEngine
from scene_examples import SCENES, confirmed, differences, tide_source
from session import RequestIssue, ROLES
from test_midi_composer import Fixture


class OfflineClient(Fixture):
    def ready(self):
        return True


class SceneEngine(unittest.TestCase):
    def test_tide_motif_and_sync_points(self):
        for stem, ticks in (("B-comic", [7680]), ("D-game", [8640, 17280])):
            source = tide_source()
            req = confirmed(SCENES[stem], source)
            motif = [n for n in source["upper"] if n[1] < 8]
            self.assertEqual([n[3] for n in motif], [69, 74, 76, 77, 76, 74, 69])
            rule = RuleEngine().generate(req)
            result = ConcordeMidiEngine(client=OfflineClient(), cue_phrases=True).generate(req)
            differences(rule, result)
            self.assertEqual(result.validation["generation"]["jobs"], len(ticks))
            self.assertEqual(harness_replay.replay(result.run).score, result.score)
            self.assertNotEqual(rule.score["upper"], result.score["upper"])
            for role in ROLES:
                for a, b in zip(rule.score[role], result.score[role]):
                    if a != b:
                        self.assertEqual(role, "upper")
                        self.assertTrue(any(t-960 <= round(a[1]*480)
                                            and round((a[1]+a[2])*480) <= t+2880 for t in ticks))
            for out in (rule, result):
                self.assertEqual([n for n in out.score["upper"] if n[1] < 8], motif)
                self.assertEqual([e["actual_tick"] for e in out.applied_constraints["events"]
                                  if e["concept_id"] == "hit_point"], ticks)

    def test_no_cues_does_not_expand_to_song(self):
        client = OfflineClient()
        with self.assertRaisesRegex(RequestIssue, "重音卡片"):
            ConcordeMidiEngine(client=client, cue_phrases=True).generate(confirmed("8小节", blank_score()))
        self.assertFalse(client.calls)

    def test_four_scenes_same_confirmed_input_and_replay(self):
        client = OfflineClient()
        engine = ConcordeMidiEngine(client=client)
        with patch("deepseek.generate", side_effect=AssertionError):
            for scene, text in SCENES.items():
                with self.subTest(scene=scene):
                    req = confirmed(text, blank_score())
                    original = deepcopy(req)
                    rule = RuleEngine().generate(req)
                    model = engine.generate(confirmed(text, rule.score), previous=rule.run)
                    self.assertEqual(req, original)
                    self.assertTrue(any(row["pitches"] for row in differences(rule, model).values()))
                    self.assertEqual(model.run["input"]["intent"], req.intent.packet())
                    self.assertEqual(model.run["input"]["doc"], req.project)
                    self.assertEqual(model.run["input"]["music_ir"], req.music_ir.packet())
                    self.assertEqual(harness_replay.replay(model.run).score, model.score)
                    if scene == "A-drama":
                        for role in ROLES:
                            for n in model.score[role]:
                                if n[1] < 18:
                                    self.assertLessEqual(n[4], 48)
                        again = RuleEngine().generate(confirmed(text, model.score), previous=model.run)
                        self.assertEqual(again.score, rule.score)
                    model.run["input"]["generation"]["jobs"] += 1
                    with self.assertRaises(harness_replay.ReplayError):
                        harness_replay.replay(model.run)

    def test_locks_and_protected_lead(self):
        source = RuleEngine().generate(confirmed("8小节，全曲禁鼓", blank_score())).score
        note = source["upper"][0]
        source["locks"] = [dict(id=note[0], field="pitch", value=note[3])]
        req = confirmed("8小节，全曲禁鼓，保留主旋律", source)
        client = OfflineClient()
        engine = ConcordeMidiEngine(client=client)
        with self.assertRaises(RequestIssue):
            engine.generate(replace(req, protected_regions=[]))
        self.assertFalse(client.calls)
        result = engine.generate(req)
        self.assertEqual(result.score["upper"], source["upper"])
        self.assertFalse(result.score["drums"])
        for batch in client.calls:
            for job in batch["jobs"]:
                self.assertTrue(all(s[0] not in (2, 3) for s in job["slots"]))

    def test_missing_worker_invalid_reply_cancel_and_retry(self):
        req = confirmed("4小节，第3秒反转", blank_score())
        original = deepcopy(req)
        with patch("local_midi.Client.ready", return_value=False), patch(
                "local_midi.Client.call", side_effect=AssertionError):
            with self.assertRaises(RequestIssue):
                ConcordeMidiEngine().generate(req)
        client = OfflineClient()
        engine = ConcordeMidiEngine(client=client)
        cancel = Event()
        for reply in ({"sha256": "wrong"}, {"sha256": local_midi.checksum(client.model)}):
            with patch.object(client, "call", return_value=reply), self.assertRaises(RequestIssue):
                engine.generate(req)
        with patch.object(client, "call", side_effect=lambda *a, **k: cancel.set()):
            with self.assertRaisesRegex(RequestIssue, "已取消"):
                engine.generate(req, cancel=cancel)
        self.assertEqual(req, original)
        self.assertTrue(engine.generate(req).run["calls"])


class Registry(unittest.TestCase):
    def test_registration_pins_and_portable_replay(self):
        with TemporaryDirectory() as tmp, patch.object(adapters, "REGISTRY", Path(tmp)/"registry"):
            path = Path(tmp)
            meta = adapters.read(adapters.OFFICIAL / "training.json")
            config = adapters.read(adapters.OFFICIAL / "adapter_config.json")
            meta.update(rank=1, modules=["q_proj"])
            config.update(r=1, target_modules=["q_proj"])
            (path/"training.json").write_text(json.dumps(meta))
            (path/"adapter_config.json").write_text(json.dumps(config))
            tensors, offset = {}, 0
            for i in range(28):
                key = f"base_model.model.model.layers.{i}.self_attn.q_proj.lora_"
                for part, shape in (("A", [1, 3584]), ("B", [3584, 1])):
                    tensors[key+part+".weight"] = dict(dtype="F16", shape=shape,
                                                        data_offsets=[offset, offset+7168])
                    offset += 7168
            header = json.dumps(tensors).encode()
            (path/adapters.WEIGHT).write_bytes(len(header).to_bytes(8, "little")+header+bytes(offset))
            sha = adapters.digest(path/adapters.WEIGHT)
            (path/"verified.json").write_text(json.dumps(dict(sha256=sha)))
            for name, checksum in (("../bad", sha), ("v3", sha), ("sample", "0"*64)):
                with self.assertRaises(ValueError):
                    adapters.register(name, path, checksum)
            model = adapters.register("sample", path, sha)
            self.assertEqual(adapters.names(), ["sample"])
            folder = adapters.resolve(model)
            self.assertEqual(local_midi.Client("v3", adapter_name="sample").model, model)
            client = OfflineClient()
            client.model = model
            result = ConcordeMidiEngine(client=client).generate(confirmed("4小节", blank_score()))
            self.assertEqual(result.validation["generation"]["sha256"], sha)
            (folder/adapters.WEIGHT).write_bytes(b"broken")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                adapters.resolve(model)
            (folder/"adapter_config.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "配置"):
                adapters.resolve(model)
        self.assertEqual(harness_replay.replay(result.run).score, result.score)
