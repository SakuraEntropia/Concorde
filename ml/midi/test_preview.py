import json
from pathlib import Path
import tempfile
import unittest

if __package__:
    from .preview import validate, export_midi
else:
    from preview import validate, export_midi


def request(task="score", write=(3,), first=0, notes=(), **extra):
    return json.dumps({"task": task, "write": write, "ticks": 96, "from": first,
                       "bpm": 105, "notes": notes, **extra})


def answer(*notes):
    return json.dumps({"op": "add", "notes": notes})


class TestPreview(unittest.TestCase):
    def test_reject_other_meters_at_export_only(self):
        for meter in ("3/4","6/8"):
            prompt = request(style="cinematic|main_melody|flute|aminor|meter="+meter+"|0:Am")
            output = answer([3,0,72,12,75])
            self.assertEqual(len(validate(prompt,output)),1)
            with self.assertRaisesRegex(ValueError,"4/4"):
                export_midi(prompt,output,Path("not-created.mid"))

    def test_task_permissions(self):
        cases = [
            ("melody_to_keys", [0], [[3, 0, 72, 12, 70]]),
            ("band_infill", [1, 2], [[5, 0, 64, 12, 81]]),
            ("drum_groove", [2], []),
            ("drum_fill", [2], []),
            ("continue", [0], [[0, 0, 75, 12, 92]]),
        ] + [("score", [r], []) for r in range(6)]
        for task, roles, src in cases:
            with self.subTest(task=task, roles=roles):
                prompt = request(task, roles, 12 if task == "continue" else 0, src)
                notes = [[r, 12, 60, 84, 67] for r in roles]
                self.assertEqual(validate(prompt, answer(*notes)), notes)
                with self.assertRaises(ValueError):
                    validate(prompt, answer(*notes[:-1]))
                with self.assertRaises(ValueError):
                    validate(prompt, answer([5 if roles != [5] else 0, 12, 60, 1, 77]))

    def test_malformed_and_unauthorized(self):
        valid = answer([3, 0, 68, 1, 65])
        for q in (request(write=[]), request(write=[0, 1]), request(write=[False]),
                  request(write=[6]), request(task="drum_groove"), request(extra="ok"),
                  request(notes=[[3, 0, 68, 1, 77]]), request(bpm=191), request(bpm=49),
                  request(style={}), request(ticks=3073), request(first=96),
                  request("melody_to_keys", [3]), request(task="unknown")):
            with self.subTest(q=q), self.assertRaises(ValueError):
                validate(q, valid)
        for a in ("[]", valid + " Other text.", valid.replace('"add"', '"patch"'),
                  '{"op":"patch","op":"add","notes":[[3,0,60,1,80]]}',
                  valid.replace('"notes"', '"path":"x","notes"'), answer(),
                  answer([3, 0, 60, 1, True]), answer([3, 0, 60, 1.0, 1]),
                  answer([3, 0, 60, 1, 0]), answer([3, 0, 60, 1, 128]),
                  answer([3, 0, 35, 1, 99]), answer([3, 0, 85, 1, 99]),
                  answer([3, 0, 61, 0, 10]), answer([3, -1, 61, 1, 10]),
                  answer([3, 95, 61, 2, 10]), answer([3, 95, 61, 1, 10, 0]),
                  answer([3, 0, 66, 1, 80], [3, 0, 65, 1, 80]),
                  answer([3, 0, 66, 2, 80], [3, 1, 66, 1, 80])):
            with self.subTest(a=a), self.assertRaises(ValueError):
                validate(request(), a)

    def test_carry_in_and_context(self):
        p = request(first=48, notes=[[3, 0, 60, 52, 80], [0, 52, 60, 12, 80]])
        for start in (47, 48, 51):
            with self.assertRaises(ValueError):
                validate(p, answer([3, start, 60, 1, 80]))
        self.assertEqual(len(validate(p, answer([3, 52, 60, 1, 80]))), 1)

    def test_native_roundtrip_and_compiler(self):
        p = request(first=48, style="cinematic|main_melody|flute-2|aminor|0:Am,48:C",
                    notes=[[3, 0, 63, 48, 74], [4, 48, 57, 48, 69], [4, 48, 60, 48, 57]])
        a = answer([3, 48, 63, 4, 87], [3, 52, 65, 44, 88])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "audition.mid")
            with self.assertRaises(ValueError):
                export_midi(p, answer([4, 48, 68, 1, 100]), path)
            self.assertFalse(path.exists())
            report = export_midi(p, a, path)
            self.assertTrue(report["desktop"])
            self.assertEqual(report["notes"], 5)
            self.assertEqual(report["programs"], {"upper": 73, "keys": 48})
            self.assertEqual(report["review"]["verdict"], "pass")
            self.assertEqual(report["review"]["features"]["orchestration"]["keys"]["maxActive"], 2)
            midi = path.read_bytes()
            self.assertTrue(midi.startswith(b"MThd"))
            self.assertIn(bytes([192, 73]), midi)
            with self.assertRaises(FileExistsError):
                export_midi(p, a, path)
            self.assertEqual(midi, path.read_bytes())

    def test_host_polyphony_report(self):
        p = request(write=[4], notes=[[0, 0, 60, 24, 60], [0, 0, 64, 24, 60]])
        a = answer([4, 0, 60, 24, 70], [4, 0, 67, 24, 61])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "poly.mid")
            report = export_midi(p, a, path)
            self.assertEqual(report["review"]["verdict"], "advisory")
            self.assertFalse(report["desktop"])
            self.assertEqual(report["notes"], 4)
            self.assertTrue(path.exists())

    def test_polyphonic_harp_keeps_instrument(self):
        p = request(write=[5], style="cinematic|accompaniment|harp|aminor|0:Am")
        a = answer([5, 0, 60, 24, 71], [5, 12, 67, 24, 77])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "harp.mid")
            report = export_midi(p, a, path)
            self.assertTrue(report["desktop"])
            self.assertEqual(report["roleMap"], {"5": "keys"})
            self.assertEqual(report["programs"], {"keys": 46})
            self.assertIn(bytes([194, 46]), path.read_bytes())


if __name__ == "__main__":
    unittest.main()
