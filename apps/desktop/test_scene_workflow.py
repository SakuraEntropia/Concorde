"""Exercise Tk and rendering. Model protocol and OS playback are isolated in tests."""
import gc
from pathlib import Path
from threading import Event
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import cloud_panel
from main import Desk
from scene_studio import STORIES
from session import RequestIssue
from test_midi_composer import Fixture


class DesktopWorkflow(unittest.TestCase):
    def setUp(self):
        # Destroy the previous Tcl interpreter on the Tk thread before spawning
        # the next generation worker, even when this suite runs under memory pressure.
        gc.collect()
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args[1])
        self.desk = Desk(self.root)
        cloud_panel.select_engine(self.desk, None, "纯规则编配", offline=True)
        self.root.update()
        self.desk.open_scene()
        self.root.update()
        self.panel = self.desk.panel_scene

    def tearDown(self):
        self.wait(lambda: not self.desk.busy)
        self.desk.saved = self.desk.snapshot()
        self.desk.saved_revision = self.desk.versions.token
        self.desk.close()
        self.desk.pool.shutdown(wait=True)
        self.desk.host_pool.shutdown(wait=True)
        self.panel = self.desk = self.root = None
        gc.collect()
        self.assertFalse(self.errors)

    def wait(self, done):
        deadline = time.monotonic() + 30
        while not done() and time.monotonic() < deadline and not self.errors:
            self.root.update()
            time.sleep(.02)
        self.root.update()
        self.assertFalse(self.errors, self.errors)
        self.assertTrue(done(), self.desk.message)

    def test_controls_and_modes(self):
        p = self.panel
        p.tabs["短剧"].invoke()
        p.geometry("680x605")
        p.toggle("sparse")
        self.root.update()
        p.editors["sparse", "density"].set(42)
        self.root.update()
        self.assertEqual(p.plan.intent.density, 42)
        p.ir.lock("sparse", "density", True)
        p.toggle_mode()
        self.assertTrue(p.pro)
        self.assertEqual(str(p.editors["sparse", "density"]["state"]), "disabled")
        p.toggle("sparse")
        p.input.insert("end", "继续。")
        self.root.update()
        self.assertEqual(p.ir.event("sparse")["parameters"]["density"], 42)
        p.toggle("hit:0")
        entry = p.editors["hit:0", "pitch"]
        entry.variable.set("99")
        self.assertTrue(p.buttons["full"].instate(["disabled"]))
        entry.variable.set("66")
        self.assertFalse(p.buttons["full"].instate(["disabled"]))
        self.root.update()
        self.assertTrue(p.buttons["full"].winfo_ismapped())
        self.assertGreater(p.scroll.winfo_height(), 40)
        p.toggle_mode()
        self.assertFalse(p.pro)
        self.assertEqual(p.ir.event("hit:0")["parameters"]["pitch"], 66)
        p.fill("全曲禁鼓，第6秒进鼓")
        self.assertTrue(p.buttons["write"].instate(["disabled"]))
        p.fill("全曲渐强，第8秒渐弱")
        self.assertTrue(p.plan.conflicts)
        self.assertTrue(p.buttons["write"].instate(["disabled"]))
        p.fill("第14秒反转")
        self.assertFalse(p.buttons["write"].instate(["disabled"]))

    def test_model_click_cancel_failure_and_retry(self):
        d, p = self.desk, self.panel
        started = Event()

        def pending(payload, *, cancel, **runtime):
            started.set()
            cancel.wait(10)
            raise RequestIssue("已取消生成")

        original = d.snapshot()
        with patch("local_midi.Client.ready", return_value=True), patch(
                "local_midi.Client.call", side_effect=pending) as call, patch.object(d, "play") as play:
            p.engine.current(1)
            p.fill("4小节，120 BPM，第3秒反转")
            self.root.update()
            call.assert_not_called()
            self.assertIsNone(p.midi_engine)
            p.buttons["write"].invoke()
            self.wait(started.is_set)
            self.assertTrue(p.abort.winfo_ismapped())
            p.abort.invoke()
            self.wait(lambda: not p.generating)
            self.assertEqual(d.snapshot(), original)
            self.assertIsNone(d.last_run)
            call.side_effect = RequestIssue("测试模型离线")
            p.buttons["full"].invoke()
            self.wait(lambda: not p.generating)
            self.assertIn("测试模型离线", p.info["text"])
            self.assertEqual(d.snapshot(), original)
            self.assertTrue(p.winfo_ismapped())
            play.assert_not_called()
            call.side_effect = Fixture().call
            for idx, mode in enumerate(("write", "hit", "full")):
                p.engine.current(2 if mode == "hit" else 1)
                p.buttons[mode].invoke()
                self.wait(lambda: not p.generating)
                self.assertFalse(p.winfo_ismapped(), p.info["text"])
                self.assertTrue(d.last_run["calls"])
                self.assertEqual(d.last_run["input"].get("cue_phrases", False), mode == "hit")
                self.assertFalse(d.turns)
                self.assertEqual(play.call_count, idx)
                self.assertEqual(d.bpm, 120)
                d.open_scene()
                self.root.update()
            with patch.object(p.midi_engine.client, "close") as close:
                d.load_project(None, original)
                close.assert_called_once()

    def test_four_scenes_preview_undo_reopen(self):
        d, p = self.desk, self.panel
        with patch.object(d.player, "start") as play:
            for idx, prompt in enumerate(STORIES.values()):
                with self.subTest(scene=idx):
                    original = d.doc
                    p.fill(prompt)
                    self.root.update()
                    p.buttons["hit" if idx % 2 == 0 else "full"].invoke()
                    self.wait(lambda: not p.generating)
                    self.assertFalse(p.winfo_ismapped(), p.info["text"])
                    self.assertEqual(d.scene_ir["raw_text"], prompt)
                    self.assertFalse(d.last_run["calls"])
                    self.wait(lambda: play.call_count == idx+1 or not d.running)
                    self.assertTrue(d.running, d.status)
                    self.assertTrue(Path(play.call_args.args[0]).is_file())
                    d.play()
                    self.assertFalse(d.running)
                    snap = d.snapshot()
                    d.undo()
                    self.assertEqual(d.doc, original)
                    self.assertIsNone(d.scene_ir)
                    d.undo(True)
                    self.assertEqual(d.scene_ir, snap["music_ir"])
                    d.undo()
                    d.open_scene()
                    self.root.update()
        d.load_project(None, snap)
        d.open_scene()
        self.root.update()
        self.assertEqual(d.panel_scene.ir.raw_text, prompt)
        self.assertIn("实测", d.panel_scene.hit["text"])
