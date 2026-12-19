"""Exercise the 480 PPQ project and editor without a GUI, cloud or ML stack."""

from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

import audio
from arrangement import project
import deepseek
import edit_contract
import midi_import
import midi_selection
from performance import PPQ
from piano import Piano
import projects
from session import ROLES
from viewport import Roll


def note(key, start, duration, pitch=60):
    return [key, start / PPQ, duration / PPQ, pitch, 88, 0]


class Editor(Piano):
    def __init__(self):
        self.doc = project()
        self.preview = self.drag = None
        self.busy = self.inline = False
        self.role = self.left = 0
        self.sel = "one"
        self.roll = Roll()
        self.rh = 10
        self.cell = 480

    def locked(self, ident):
        return False

    def commit(self, doc, message):
        self.doc = doc

    def draw(self):
        pass


class PrecisionTests(unittest.TestCase):
    def test_triplet_and_fraction_contract(self):
        self.assertEqual(PPQ, 480)
        self.assertEqual(edit_contract.time_qn("1/480"), 1 / 480)
        self.assertEqual(edit_contract.time_qn("0.333333"), 1 / 3)
        self.assertEqual(edit_contract.time_qn("1/12"), 1 / 12)
        with self.assertRaises(ValueError):
            edit_contract.time_qn("1/960")
        with self.assertRaises(ValueError):
            edit_contract.event([0, 0, 60, 70])

    def test_roundtrip(self):
        d = project()
        end = d["lengthQN"] * PPQ
        d["upper"] = [note("long", 1, end - 2), note("end", end - 1, 1)]
        d["lower"] = [note("triplet", 40, 160)]
        d["keys"] = [note(str(i), 17, 1 + i, 48 + i) for i in range(8)]
        d["drums"] = [note("hit", 97, 1, 36), note("hit2", 98, 1, 36)]
        deepseek.validate(d)
        with tempfile.TemporaryDirectory() as folder:
            smf = Path(folder, "tick.mid")
            score = Path(folder, "tick.concorde")
            audio.midi(smf, d, 93)
            self.assertEqual(int.from_bytes(smf.read_bytes()[12:14], "big"), 480)
            data = midi_import.read(smf)
            projects.save(score, data)
            loaded = projects.read(score)["score"]
            for role in ROLES:
                self.assertEqual([n[1:] for n in d[role]], [n[1:] for n in loaded[role]])
        d["keys"].append(note("ninth", 17, 1, 60))
        with self.assertRaises(ValueError):
            deepseek.validate(d)
        d["keys"][-1] = note("next", 18, 1, 60)
        deepseek.validate(d)
        d["upper"][1][1] -= 1 / PPQ
        with self.assertRaises(ValueError):
            deepseek.validate(d)

    def test_import_other_resolutions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "external.mid")

            def read(ppq, start):
                body = bytes([start, 144, 72, 81, 2, 128, 72, 0, 0, 255, 47, 0])
                path.write_bytes(
                    b"MThd" + struct.pack(">IHHH", 6, 0, 1, ppq)
                    + b"MTrk" + struct.pack(">I", len(body)) + body
                )
                return midi_import.read(path)["score"]["upper"][0][1:3]

            self.assertEqual(read(960, 2), [1 / 480, 1 / 480])
            self.assertEqual(read(96, 1), [5 / 480, 10 / 480])
            with self.assertRaisesRegex(ValueError, "1/480"):
                read(960, 1)

    def test_selection_preserves_exact_boundaries(self):
        d = project()
        d["upper"] = [note("hold", 0, 11), note("sel", 11, 5), note("next", 16, 2)]
        edits = midi_selection.candidates(
            d, "加密", "upper", (11 / PPQ, 16 / PPQ), {"sel"}, True
        )
        result = edits[0].score["upper"]
        self.assertEqual(result[0], d["upper"][0])
        self.assertEqual(result[-1], d["upper"][-1])
        self.assertEqual([n[1:3] for n in result[1:3]],
                         [[11 / PPQ, 2 / PPQ], [13 / PPQ, 3 / PPQ]])
        inserted = midi_selection.candidates(
            d, "补音", "lower", (2 / PPQ, 3 / PPQ), set(), True
        )
        self.assertEqual(inserted[0].score["lower"][0][1:3], [2 / PPQ, 1 / PPQ])

    def test_tick_edit_and_subpixel_hit(self):
        e = Editor()
        e.doc["upper"] = [note("one", 1, 1), note("two", 4, 1)]
        e.nudge_note(-1, stretch=True)
        self.assertEqual(e.doc["upper"][0], note("one", 1, 1))
        e.nudge_note(1)
        e.nudge_note(1, stretch=True)
        self.assertEqual(e.doc["upper"][0], note("one", 2, 2))
        e.nudge_note(1)
        self.assertEqual(e.doc["upper"][0], note("one", 2, 2))
        e.drag = ("stretch", note("test", 0, 1), 0, 0)
        self.assertEqual(e.proposal_note(SimpleNamespace(x=0))[2], 1 / PPQ)
        self.assertEqual(e.proposal_note(SimpleNamespace(x=1, state=0x18))[2], 2 / PPQ)
        e.cell = 40
        self.assertEqual(e.note_at(1 / 40, 60)[0], "one")
