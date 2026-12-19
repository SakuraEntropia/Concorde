"""Physical track count, dense PPQ conversion and orchestra masking invariants."""
import json
from pathlib import Path
import sys
import unittest

import mido

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import orchestral as orch
finally:
    sys.path.pop(0)


def fixture(n, ppq=480):
    midi = mido.MidiFile(type=1, ticks_per_beat=ppq)
    for i in range(n):
        if i in (0, 3):
            empty = midi.add_track("not sounding")
            empty.append(mido.Message("note_on", note=60, velocity=0))
        track = midi.add_track()
        channel = i % 16
        track.append(
            mido.Message("program_change", channel=channel, program=20 + channel)
        )
        for _ in range(3):
            track.append(
                mido.Message(
                    "note_on", channel=channel, note=40 + i, velocity=72, time=7
                )
            )
            track.append(
                mido.Message("note_off", channel=channel, note=40 + i, time=39)
            )
    return midi


class OrchestraTests(unittest.TestCase):
    def test_count_only_real_midi_tracks(self):
        for n in (1, 9, 20):
            self.assertIsNone(orch.read(fixture(n)))
        for n in (10, 16, 19):
            _, events = orch.read(fixture(n))
            self.assertEqual(len(events), n)
            self.assertNotIn(0, events)
            self.assertNotIn(4, events)

    def test_multiple_channels_do_not_raise_track_count(self):
        midi = fixture(9)
        for channel in range(16):
            midi.tracks[1].append(
                mido.Message("note_on", channel=channel, note=76, velocity=80)
            )
            midi.tracks[1].append(
                mido.Message("note_off", channel=channel, note=76, time=10)
            )
        self.assertIsNone(orch.read(midi))

    def test_preserve_fine_offsets_and_rescale_endpoints(self):
        for ppq, onset, duration in ((480, 7, 39), (96, 35, 195), (960, 4, 19)):
            _, parts = orch.read(fixture(10, ppq))
            self.assertEqual(parts[1][0], (onset, 40, onset + duration, 72, 20))
            self.assertEqual(parts[11][0][-1], 128)
        # Repeated unison on the same physical track cannot sustain twice.
        notes = orch.excerpt(
            [(202, 44, 311, 78, 0), (213, 44, 320, 79, 0)], 3, 200, 300
        )
        self.assertEqual(notes, [[3, 2, 44, 11, 78], [3, 13, 44, 87, 79]])

    def test_masked_parts_are_absent_from_prompt(self):
        tempo, events = orch.read(fixture(10))
        data = list(orch.windows("work", "train", tempo, events))
        self.assertTrue(data)
        self.assertEqual(len({row["id"] for row in data}), len(data))
        self.assertEqual({len(json.loads(r["prompt"])["write"]) for r in data}, {1, 2})
        for row in data:
            q, a = json.loads(row["prompt"]), json.loads(row["answer"])
            self.assertEqual(q["ppq"], 480)
            self.assertEqual([t[0] for t in q["tracks"]], list(events))
            self.assertEqual(q["tracks"][-1], [11, 128])
            self.assertEqual(q["tracks"][3], [5, 23])
            self.assertTrue(set(q["write"]).isdisjoint(n[0] for n in q["notes"]))
            self.assertEqual(set(q["write"]), {n[0] for n in a["notes"]})
            for stream in (q["notes"], a["notes"]):
                self.assertEqual(stream, sorted(stream, key=orch.order))
                for role, t, pitch, d, vel in stream:
                    self.assertEqual(role + 40, pitch)
                    self.assertTrue(0 <= t < t + d <= q["ticks"])


if __name__ == "__main__":
    unittest.main()
