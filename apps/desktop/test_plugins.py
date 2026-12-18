"""Plugin-free contract tests. Native third-party binaries are never required in CI."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import plugin_host as host
from plugin_worker import messages
from projects import read, save
from test_arrangement import snapshot
from arrangement import demo


class Plugins(unittest.TestCase):
    def setUp(self):
        self.slot = dict(
            name="Keys", path="/Music/Keys.vst3", state="dGVzdA==", bypass=False
        )
        self.rack = dict(upper=dict(instrument=self.slot))

    def test_discovery_does_not_load_bundle_contents(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            plug = root / "Sub" / "Keys.vst3"
            (plug / "Other.vst3").mkdir(parents=True)
            (root / "Legacy.vst").touch()
            self.assertEqual(host.catalog([root, root]), [plug])

    def test_midi_order_timing_and_unisons(self):
        notes = [
            ["a", 0, 1, 60, 100, 0],
            ["b", 0, 1, 64, 96, 0],
            ["c", 1, 1, 60, 90, 0],
            ["d", 1, 2, 60, 80, 0],
        ]
        events = list(messages(notes, 120))
        self.assertEqual(len(events), 6)
        self.assertEqual(events[2], (bytes([128, 60, 0]), 0.5))
        self.assertEqual(events[-1], (bytes([128, 60, 0]), 1.5))
        self.assertEqual([e[0][0] for e in events if e[1] == 0.5], [128, 128, 144])

    def test_project_restores_slot_data_without_running_it(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("plugin_host.run") as worker,
        ):
            path = Path(folder) / "score.concorde"
            data = snapshot(demo())
            data["rack"] = self.rack
            save(path, data)
            self.assertEqual(read(path)["rack"], self.rack)
            worker.assert_not_called()
            self.slot["path"] = "shell.exe"
            with self.assertRaises(ValueError):
                save(path, data)
            self.slot["path"] = "Keys.vst3"
            self.slot["state"] = "!invalid"
            with self.assertRaises(ValueError):
                save(path, data)

    def test_mute_bypass_and_error_keep_original_wav(self):
        mute = [False] * 6
        self.assertEqual(host.active(self.rack, [True] * 6), {})
        self.slot["bypass"] = True
        self.assertEqual(host.active(self.rack, mute), {})
        self.slot["bypass"] = False
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("plugin_host.run", side_effect=host.PluginError("unavailable")),
        ):
            path = Path(folder) / "mix.wav"
            path.write_bytes(b"old")
            with self.assertRaises(host.PluginError):
                host.render(path, demo(), 120, mute, 0, self.rack)
            self.assertEqual(path.read_bytes(), b"old")
