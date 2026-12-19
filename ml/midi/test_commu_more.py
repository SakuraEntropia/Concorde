"""Check first-pass isolation, raw clocks and explicit meter controls."""
import json
import unittest

if __package__:
    from . import commu_more as extra
else:
    import commu_more as extra


class CommuMoreTests(unittest.TestCase):
    def test_original_targets_are_excluded_but_context_is_usable(self):
        prior = [
            dict(source="commu", id="example/0", prompt=json.dumps({"ticks":192,"from":96})),
            dict(source="commu", id="example/4", prompt=json.dumps({"ticks":96,"from":0})),
            dict(source="other"),
        ]
        covered = extra._previous(prior)["example"]
        self.assertEqual(covered, {2, 3, 4, 5})
        notes = [(s, 55, s+6, 69) for s in range(0, 8*48, 12)]
        clips = list(extra._clips(notes, 48, 8, covered))
        self.assertEqual([(a, b, c) for a,b,c,_ in clips],
                         [(0, 0, 96), (5*48, 6*48, 8*48)])
        for _,start,stop,_ in clips:
            self.assertFalse(set(range(start//48, stop//48)) & covered)

    def test_official_validation_never_becomes_training(self):
        m = {"time_signature":"3/4", "split_data":"val", "chord_progressions":"A"}
        self.assertIsNone(extra._partition(m, set()))
        self.assertEqual(extra._partition(m, {"A"}), "validation")
        self.assertIsNone(extra._partition(dict(m, time_signature="4/4"), {"A"}))
        self.assertIsNone(extra._partition(dict(m, split_data="train"), {"A"}))
        self.assertEqual(extra._partition(dict(m, split_data="train"), set()), "train")

    def test_meter_and_chord_offsets(self):
        m = dict(inst="flute-2", track_role="main_melody", audio_key="cmajor")
        chords = ["C"]*6 + ["G"]*3 + ["Am"]*3 + ["F"]*6
        for meter in ("3/4", "6/8"):
            self.assertEqual(extra.BAR[meter], 36)
            style = extra._style(dict(m, time_signature=meter), chords, 36, 108)
            self.assertEqual(style, "cinematic|main_melody|flute|cmajor|meter="
                             + meter + "|0:G,18:Am,36:F")
        style = extra._style(dict(m, time_signature="4/4"), ["Am"]*8, 0, 48)
        self.assertEqual(style, "cinematic|main_melody|flute|cmajor|0:Am")

    def test_no_dropped_out_of_range_notes_or_held_prefix(self):
        notes = [(s, 61, s+6, 70) for s in range(0, 4*36, 12)]
        notes.extend([(0, 30, 5, 70), (32, 50, 50, 40)])
        clips = list(extra._clips(sorted(notes), 36, 4, set()))
        self.assertEqual(len(clips), 1)
        first, start, stop, content = clips[0]
        self.assertEqual((first,start,stop), (72,72,144))
        self.assertTrue(all(a >= first and p == 61 for a,p,_,_ in content))

    def test_dense_material_does_not_exceed_budget(self):
        notes = [(s, p, s+6, 72) for s in range(0, 4*36, 6) for p in (60,64,67,71)]
        clips = list(extra._clips(notes, 36, 4, set()))
        self.assertEqual(len(clips), 2)
        self.assertEqual([len(events) for *_,events in clips], [48,48])
        self.assertEqual([a for *_,events in clips for a in events], notes)


if __name__ == "__main__":
    unittest.main()
