import tempfile, unittest, wave
from session import starter, make_proposal, Path
from audio import render, midi


class EditorTests(unittest.TestCase):
    def test_answer(self):
        d = starter()
        self.assertEqual(
            [n[3] for n in make_proposal(d, "模仿")[0]["lower"][:2]], [60, 62]
        )
        self.assertEqual(
            [n[3] for n in make_proposal(d, "倒影")[0]["lower"][:2]], [60, 58]
        )
        self.assertEqual(d["lower"][0][3], 65)

    def test_lock_and_region(self):
        d = starter()
        self.assertEqual(make_proposal(d, "最高点")[0]["lower"][3][3], 71)
        d["locks"].append({"id": "L5", "field": "pitch", "value": 64})
        with self.assertRaises(ValueError):
            make_proposal(d, "最高点")
        updated = make_proposal(d, "上移 2 半音", "upper", (8, 12))[0]
        self.assertEqual(d["upper"][:8], updated["upper"][:8])
        self.assertEqual(d["upper"][12:], updated["upper"][12:])

    def test_audio_and_midi(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            render(path, starter(), 120, [False, False])
            with wave.open(str(path)) as w:
                self.assertEqual(w.getnframes(), w.getframerate() * 8)
                self.assertTrue(any(w.readframes(2048)))
            midi(path, starter(), 120)
            self.assertEqual(path.read_bytes().count(b"MTrk"), 3)


if __name__ == "__main__":
    unittest.main()
