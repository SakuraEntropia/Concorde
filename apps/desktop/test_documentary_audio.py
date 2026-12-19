"""The soundtrack export is independent of the plug-in rack and the player."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import documentary_audio as cue
from file_menu import blank_score


def short_score():
    doc = blank_score()
    doc["lengthQN"] = doc["sections"][0]["endQN"] = 16
    doc["harmony"] = ["D:min"] * 4
    doc["upper"] = [["a", 0, 1, 62, 76, 0]]
    doc["lower"] = [["b", 4, 2, 53, 63, 0]]
    return doc


class DocumentaryExport(unittest.TestCase):
    def test_dependency_error_is_local_and_host_search_path_is_temporary(self):
        with TemporaryDirectory() as folder, patch.object(cue.session, "ROOT", Path(folder)):
            host = Path(folder) / ".concorde-local" / "host"
            host.joinpath("numpy").mkdir(parents=True)
            before = sys.path.copy()
            with patch.object(cue.importlib, "import_module", side_effect=ImportError):
                with self.assertRaisesRegex(RuntimeError, "NumPy"):
                    cue._load_numpy()
            self.assertEqual(sys.path, before)
            marker = object()
            with patch.object(cue.importlib, "import_module", side_effect=[ImportError(), marker]):
                self.assertIs(cue._load_numpy(), marker)
            self.assertEqual(sys.path, before)

    def test_muted_score_and_failed_write_leave_destination_untouched(self):
        def interrupted(path, *args):
            path.write_bytes(b"truncated")
            raise OSError("disk full")

        with TemporaryDirectory() as folder:
            target = Path(folder) / "already.wav"
            target.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError, "静音"):
                cue.export_wav(target, short_score(), 120, [True] * 6)
            with patch.object(cue, "render_score", side_effect=interrupted):
                with self.assertRaisesRegex(OSError, "disk full"):
                    cue.export_wav(target, short_score(), 120, [False] * 6)
            self.assertEqual(target.read_bytes(), b"original")
            self.assertEqual(list(Path(folder).iterdir()), [target])

    def test_real_wav_duration_mute_and_reproducible_seed(self):
        try:
            cue._load_numpy()
        except RuntimeError as error:
            self.skipTest(str(error))
        with TemporaryDirectory() as folder, patch("plugin_host.render", side_effect=AssertionError):
            doc = short_score()
            original = deepcopy(doc)
            muted = [False, True, False, False, False, False]
            target = Path(folder) / "render.wav"
            cue.export_wav(target, doc, 120, muted)
            with wave.open(str(target), "rb") as wav:
                self.assertEqual(wav.getparams()[:4], (2, 2, 44100, 8 * 44100))
                self.assertTrue(any(wav.readframes(44100)))
            self.assertEqual(doc, original)
            original_wav = target.read_bytes()
            # Keeping the same tracks preserves the auto-mix plan. Any change
            # within the muted voice must leave the rendered signal identical.
            doc["lower"][0][3:5] = [81, 127]
            cue.export_wav(target, doc, 120, muted)
            self.assertEqual(target.read_bytes(), original_wav)


if __name__ == "__main__":
    unittest.main()
