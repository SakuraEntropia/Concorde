"""Exercise foreground permissions and a simulated v3 round trip, without PyTorch."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import mido

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "apps/desktop")]
try:
    import desktop_worker
    import local_midi
    import orchestra_demo as demo
finally:
    del sys.path[:2]


def mock_call(request, *, cancel):
    if cancel.is_set():
        raise AssertionError("unexpected cancellation")
    desktop_worker.validate(request["jobs"])
    answers = []
    for job in request["jobs"]:
        notes = [
            [r, t, pitches[0], d, velocities[0]]
            for r, t, pitches, d, velocities in job["slots"]
        ]
        answers.append(demo.pack(dict(op="add", notes=notes)))
    return dict(sha256="test", generated=answers)


class OrchestraDemoTests(unittest.TestCase):
    def test_locks_and_allowed_neighbours(self):
        start = (demo.BARS[0] - 1) * demo.BAR

        def make(track, dt, pitch):
            return demo.Note(track, 1, 2, start + dt, 120, pitch, 95)

        self.assertIsNone(demo.slot(make(1, 120, 36), 0, start))
        self.assertEqual(demo.slot(make(1, 240, 46), 0, start)[2], [46])
        self.assertIsNone(demo.slot(make(5, 480, 63), 4, start))
        self.assertEqual(demo.slot(make(5, 1320, 63), 4, start)[2], [61, 65])

    def test_wrong_checkpoint_and_out_of_scope_rejected(self):
        obj = demo.Note(5, 1, 2, 120, 120, 63, 95)
        jobs = [dict(prompt="{}", slots=[[4, 120, [61, 63, 65], 120, [89, 95]]])]
        for row in (
            [0, 120, 63, 120, 95],
            [4, 121, 63, 120, 95],
            [4, 120, 66, 120, 95],
            [4, 120, 63, 120, 90],
            [4, 120, 63, 120.0, 95],
        ):
            reply = dict(
                sha256="test", generated=[demo.pack(dict(op="add", notes=[row]))]
            )
            with self.assertRaises(ValueError):
                demo.decisions(reply, "test", jobs, [[obj]])
        reply = dict(sha256="wrong", generated=[])
        with self.assertRaisesRegex(ValueError, "adapter"):
            demo.decisions(reply, "test", jobs, [[obj]])

    def test_metadata_damage_and_timing_drift_fail(self):
        src = mido.MidiFile(ticks_per_beat=480)
        src.add_track("conductor")
        for i in range(5):
            track = src.add_track()
            track.append(mido.Message("note_on", note=60, velocity=80))
            track.append(mido.Message("note_off", note=60, time=173))
        self.assertEqual(demo.verify(src, deepcopy(src), {}), 11)
        for track, index, field, value in (
            (0, 0, "name", "wrong"),
            (4, 1, "time", 172),
            (1, 0, "note", 59),
        ):
            dst = deepcopy(src)
            setattr(dst.tracks[track][index], field, value)
            with self.assertRaises(ValueError):
                demo.verify(src, dst, {})

    @unittest.skipUnless(demo.SOURCE.is_file(), "requires fetch.py --only game")
    def test_dm22_roundtrip_with_mocked_worker(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(local_midi, "checksum", return_value="test"),
            patch.object(local_midi, "Client") as model,
        ):
            folder = Path(tmp)
            model.return_value.call.side_effect = mock_call
            summary = demo.run(folder)
            model.assert_called_once_with("v3")
            model.return_value.close.assert_called_once()
            self.assertEqual(summary["track_changes"], {1: 16, 5: 47})
            self.assertEqual(summary["pitch_changes"], 15)
            self.assertEqual(summary["verified_messages"], 15306)
            self.assertEqual(
                (folder / "dm22-original.mid").read_bytes(), demo.SOURCE.read_bytes()
            )
            before = mido.MidiFile(folder / "dm22-original.mid")
            after = mido.MidiFile(folder / "dm22-v3.mid")
            self.assertEqual(len(after.tracks), 11)
            for i in summary["protected_tracks"]:
                self.assertEqual(before.tracks[i], after.tracks[i])
            edits = json.loads((folder / "verification.json").read_text("utf8"))[
                "changes"
            ]
            for row in edits:
                self.assertTrue(
                    24 * demo.BAR
                    <= row["at"]
                    < row["at"] + row["duration"]
                    <= 28 * demo.BAR
                )
                if row["track"] == 1:
                    self.assertEqual(row["before"][0], row["after"][0])
            with self.assertRaisesRegex(ValueError, "fresh output"):
                demo.run(folder)


if __name__ == "__main__":
    unittest.main()
