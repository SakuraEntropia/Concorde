"""Regression cases for cross-source isolation in the second training stage."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from expand import mix
    from prepare import make
finally:
    sys.path.pop(0)


def row(uid, split, notes, family=None, source="game", style="game|ensemble"):
    target = [[3, i*6, n, 6, 70] for i,n in enumerate(notes)]
    return make(source,uid,family or uid,split,"score",100,192,0,[3],[],target,style)


class TestExpand(unittest.TestCase):
    def test_never_move_existing_validation_group(self):
        old = row("f0","validation",[54,57,59],family="f")
        extra = [row("f1","train",[61,62,65],family="f"),row("other","train",[62,65,67])]
        result, rejected = mix([old],extra)
        self.assertEqual(result, {"train":[],"validation":[old]})
        self.assertEqual(rejected["split_collision"],2)

    def test_window_shift_and_long_overlap(self):
        melody = [60,62,63,68,67,62,65,68,69,70]
        old = row("A","validation",melody)
        candidate = row("B","train",[50]+[p-4 for p in melody]+[59])
        result, rejected = mix([old],[candidate])
        self.assertFalse(result["train"])
        self.assertEqual(rejected["held_fragment"],1)

    def test_progressions_preserve_timing(self):
        old = row("v","validation",[60,62,63],source="commu",style="cinematic|0:C,48:Am")
        item = row("tr","train",[49,50,52],source="commu_more",style="cinematic|0:C,48:Am")
        other = row("another","train",[60,65,67],source="commu_more",
                    style="cinematic|meter=3/4|0:C,36:Am")
        result, rejected = mix([old],[item,other])
        self.assertEqual(rejected["held_chords"],1)
        self.assertEqual(result["train"],[other])
        self.assertNotIn("energy_proxy",json.loads(other["prompt"]))


if __name__ == "__main__":
    unittest.main()
