"""Small synthetic performance fixtures. No archive or GPU required."""
import json
import unittest

if __package__:
    from . import piano, preview
else:
    import piano
    import preview


def performance(**changes):
    row = dict(source="maestro", split="train", family="maestro-family",
               file_sha256="a"*64, id="do-not-publish", composer="source-composer",
               title="source-title", timing="performance_clock", velocity_observed=True,
               tempo_us_per_qn_ticks=[[0, 500000]], excluded=None,
               notes=[[i/3, 1/3, 60+i%7, 40+i%80] for i in range(192)])
    row.update(changes)
    return row


class PianoTests(unittest.TestCase):
    def test_reconstruct_contiguous_performance(self):
        source = performance()
        rows = list(piano._windows(source))
        self.assertEqual(rows, list(piano._windows(source)))
        self.assertEqual(8, len(rows))
        self.assertEqual(8, len({r["id"] for r in rows}))
        document = piano._pack(rows)
        for key in ("composer", "title", "id"):
            self.assertNotIn(source[key], document)
        all_notes = []
        right = 0
        for r in rows:
            self.assertEqual((r["source"], r["task"], r["split"], r["family"]),
                             ("maestro", "continue", "train", source["family"]))
            q = json.loads(r["prompt"])
            self.assertEqual(q["bpm"], 120)
            self.assertEqual(q["write"], [0])
            self.assertEqual(q["ticks"], 96)
            self.assertEqual(max(n[1] + n[3] for n in q["notes"]), q["from"])
            events = q["notes"] + preview.validate(r["prompt"], r["answer"])
            self.assertLessEqual(len(events), 48)
            start, duration = map(int, r["id"].split("/")[-1].split("+"))
            self.assertGreaterEqual(start, right)
            right = start + duration
            all_notes.extend([[0, start+t, p, d, v] for _, t, p, d, v in events])
        self.assertEqual(all_notes, [[0, round(12*t), p, round(12*d), v]
                                     for t, d, p, v in source["notes"]])

    def test_split_and_source(self):
        for fields in (dict(source="jsb"), dict(split="test"), dict(split="unknown")):
            self.assertEqual([], list(piano._windows(performance(**fields))))
        windows = list(piano._windows(performance(split="validation")))
        self.assertTrue(windows)
        self.assertEqual({"validation"}, {r["split"] for r in windows})
        for fields in (dict(velocity_observed=False), dict(timing="unknown"),
                       dict(tempo_us_per_qn_ticks=[[0, 450000]]), dict(excluded="duplicate")):
            with self.assertRaises(ValueError):
                list(piano._windows(performance(**fields)))

    def test_sustained_prefix_never_reveals_a_future_release(self):
        row = performance()
        row["notes"][0][1] = 64
        self.assertEqual([], list(piano._windows(row)))

    def test_invalid_window(self):
        notes = [(i*4, 60+i%7, (i+1)*4, 63) for i in range(24)]
        starts = [n[0] for n in notes]
        self.assertIsNotNone(piano._candidate(notes, starts, 12, 48, 48))
        for bad in [(4, 85, 8, 60), (4, 35, 8, 60), (4, 62, 8, 128)]:
            self.assertIsNone(piano._candidate([notes[0],bad]+notes[2:], starts, 12, 48, 48))
        for extra in ([(0, 60, 5, 77)], [(0, i, 4, 90) for i in range(40, 48)]):
            events = extra + notes
            self.assertIsNone(piano._candidate(events, [n[0] for n in events],
                                              12 + len(extra), 48, 48))


if __name__ == "__main__":
    unittest.main()
