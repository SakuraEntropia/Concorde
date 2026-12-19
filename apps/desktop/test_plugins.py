"""Plugin-free contract tests. Native third-party binaries are never required in CI."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import plugin_host as host
import plugin_worker as worker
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

    def test_windows_bundle_inspects_and_loads_matching_binary_but_saves_bundle(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("plugin_worker.sys.platform", "win32"),
            patch("plugin_worker.sysconfig.get_platform", return_value="win-amd64"),
            patch("plugin_worker.pb", create=True) as pb,
        ):
            plug = Path(folder).resolve() / "Keys.vst3"
            binary = plug / "Contents" / "x86_64-win" / plug.name
            binary.parent.mkdir(parents=True)
            binary.touch()
            inspect = pb.VST3Plugin.get_plugin_names_for_file
            inspect.return_value = ["Keys"]
            pb.load_plugin.return_value.raw_state = b"test"
            slot = worker.dispatch("inspect", slot={"path": str(plug)}, kind="instrument")["slot"]
            inspect.assert_called_once_with(str(binary))
            pb.load_plugin.assert_called_once_with(str(binary), plugin_name="Keys")
            self.assertEqual(slot, dict(self.slot, path=str(plug)))
            pb.load_plugin.reset_mock()
            worker.load(slot, "instrument")
            pb.load_plugin.assert_called_once_with(str(binary), plugin_name="Keys")
            self.assertEqual(worker.native_path({"path": str(binary)}), binary)

    def test_windows_bundle_rejects_other_architecture_name_and_redirects(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("plugin_worker.sys.platform", "win32"),
            patch("plugin_worker.sysconfig.get_platform", return_value="win-arm64"),
            patch("plugin_worker.pb", create=True) as pb,
        ):
            plug = Path(folder).resolve() / "Keys.vst3"
            wrong_arch = plug / "Contents" / "x86_64-win" / plug.name
            unexpected = plug / "Contents" / "arm64-win" / "Extra.vst3"
            for path in (wrong_arch, unexpected):
                path.parent.mkdir(parents=True)
                path.touch()
            slot = {"path": str(plug)}
            with self.assertRaises(host.PluginError):
                worker.dispatch("inspect", slot=slot, kind="instrument")
            binary = unexpected.with_name(plug.name)
            binary.touch()
            self.assertEqual(worker.native_path(slot), binary)
            # Simulate a junction redirect without requiring Windows symlink rights.
            with patch.object(Path, "resolve", return_value=plug.parent / "Elsewhere.vst3"):
                with self.assertRaises(host.PluginError):
                    worker.dispatch("inspect", slot=slot, kind="instrument")
            pb.VST3Plugin.get_plugin_names_for_file.assert_not_called()
            pb.load_plugin.assert_not_called()

    def test_non_windows_bundles_keep_their_native_path(self):
        with tempfile.TemporaryDirectory() as folder:
            plug = Path(folder).resolve() / "Keys.vst3"
            plug.mkdir()
            for platform in ("darwin", "linux"):
                with patch("plugin_worker.sys.platform", platform):
                    self.assertEqual(worker.native_path({"path": str(plug)}), plug)

    def test_worker_skips_only_empty_parameter_scans_in_pinned_windows_host(self):
        scanned, assigned = [], []

        class Parameters:
            def __set_initial_parameter_values__(self, values):
                scanned.append(values)

            def __setattr__(self, name, value):
                assigned.append(name)
                super().__setattr__(name, value)

        class Instrument(Parameters):
            is_instrument = True

            @property
            def raw_state(self):
                return self._state

            @raw_state.setter
            def raw_state(self, value):
                object.__setattr__(self, "_state", value)

        def load_plugin(path, plugin_name):
            plugin = Instrument()
            for values in (None, {}, {"gain": 0.1}):
                plugin.__set_initial_parameter_values__(values)
            return plugin

        with (
            patch("plugin_worker.sys.platform", "win32"),
            patch("plugin_worker.native_path", return_value=Path("Keys.vst3")),
            patch("plugin_worker.pb", create=True) as pb,
        ):
            pb.VST3Plugin = Instrument
            pb.load_plugin.side_effect = load_plugin
            pb.__version__ = "0.9.26"
            plugin = worker.load(self.slot, "instrument")
            self.assertEqual(scanned, [{"gain": 0.1}])
            self.assertEqual(assigned, [])
            self.assertEqual(plugin.raw_state, b"test")
            self.assertNotIn("__set_initial_parameter_values__", vars(Instrument))
            scanned.clear()
            pb.__version__ = "0.9.27"
            self.assertEqual(worker.load(self.slot, "instrument").raw_state, b"test")
            self.assertEqual(scanned, [None, {}, {"gain": 0.1}])
            self.assertEqual(assigned, ["raw_state"])

    def test_worker_restores_parameter_hook_when_loading_fails(self):
        class Parameters:
            def __set_initial_parameter_values__(self, values):
                return values

        class Instrument(Parameters):
            raw_state = property(lambda self: b"")

        def fail(path, plugin_name):
            self.assertIn("__set_initial_parameter_values__", vars(Instrument))
            raise RuntimeError("broken plugin")

        with (
            patch("plugin_worker.sys.platform", "win32"),
            patch("plugin_worker.native_path", return_value=Path("Keys.vst3")),
            patch("plugin_worker.pb", create=True) as pb,
        ):
            pb.__version__ = "0.9.26"
            pb.VST3Plugin = Instrument
            pb.load_plugin.side_effect = fail
            with self.assertRaisesRegex(RuntimeError, "broken plugin"):
                worker.load(self.slot, "instrument")
            self.assertNotIn("__set_initial_parameter_values__", vars(Instrument))
            self.assertIs(Instrument.__set_initial_parameter_values__,
                          Parameters.__set_initial_parameter_values__)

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
