import unittest
import tempfile
import wave
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import audio, mixing, projects, music_harness as mh
from file_menu import blank_score
from test_arrangement import snapshot
from session import ROLES
from test_cloud import Stub, DRAFT, run


class MixAndSelection(unittest.TestCase):
    def test_blank(self):
        d = blank_score()
        self.assertFalse(any(d[r] for r in ROLES))
        self.assertEqual(set(d["harmony"]), {"N"})
        self.assertFalse(d["locks"])
        projects.validate(snapshot(d))

    def test_insert_is_not_replace(self):
        d = blank_score()
        src = deepcopy(d)
        ok = dict(events=[[4, 1, 60, 100]])
        x = mh.replace_block(d, "upper", (4, 8), set(), ok, "加一个音")
        self.assertEqual(d, src)
        for wrong in (
            dict(events=[]),
            dict(events=[[3, 2, 60, 100]]),
            dict(events=[[7, 2, 60, 100]]),
        ):
            with self.assertRaises(ValueError):
                mh.replace_block(d, "upper", (4, 8), set(), wrong, "加一个音")
        with self.assertRaises(ValueError):
            mh.replace_block(x, "upper", (4, 8), set(), ok, "加一个音")

    def test_classical(self):
        d = blank_score()
        d["genre"] = "古典"
        d["upper"] = [["u", 0, 1, 63, 65, 0]]
        r = mh.review_score(d, False, dict(texture="solo", key=None), "钢琴独奏")
        self.assertTrue(
            {"counterpoint", "form", "harmony", "orchestration"} <= r["features"].keys()
        )
        self.assertFalse(d["lower"])
        self.assertEqual(r["features"]["counterpoint"]["status"], "unknown")

    def test_model_mix(self):
        class Arrange(Stub):
            def call(self, payload):
                res = super().call(payload)
                if len(self.calls) == 1:
                    res["mix"] = {"pluck": [-5, -0.4, 0.2]}
                return res

        c = Arrange(DRAFT)
        edit = run(c)
        self.assertEqual(
            mixing.plan(edit.score, edit.plan["mix"])["pluck"], [-5, -0.4, 0.2]
        )
        self.assertIn("phraseReview", c.calls[-1]["messages"][-1]["content"])

    def test_mix_audio(self):
        d = blank_score()
        d["upper"] = [["u", 0, 1, 62, 69, 0]]
        d["lengthQN"] = 16
        d["sections"][0]["endQN"] = 16
        d["harmony"] = ["N"] * 4
        original = deepcopy(d["upper"])
        d["mix"] = mixing.plan(d, {"upper": [-4, -1, 0]})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.concorde"
            projects.save(p, snapshot(d))
            self.assertEqual(projects.read(p)["score"], d)
            for backend in [None, audio.np]:
                with patch.object(audio, "np", backend):
                    audio.render(p.with_suffix(".wav"), d, 120, [False] * 6, 0, 2)
                with wave.open(str(p.with_suffix(".wav")), "rb") as f:
                    self.assertEqual(f.getnchannels(), 2)
                    samples = memoryview(f.readframes(f.getnframes())).cast("h")
                    self.assertTrue(any(samples[::2]))
                    self.assertFalse(any(samples[1::2]))
            self.assertEqual(d["upper"], original)
        for row in ([0, 2, 0.2], [25, 0, 0], [0, 0, float("nan")], [True, 0, 0]):
            with self.assertRaises(ValueError):
                mixing.checked({"upper": row})
