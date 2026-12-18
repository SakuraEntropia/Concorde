"""Independent bad response fixtures and round-trip checks. No API connection."""

from copy import deepcopy
from pathlib import Path
import tempfile, threading, unittest
from unittest.mock import patch
import wave
import audio, projects, deepseek as ds, midi_import, edit_contract as ec
from arrangement import project
from session import RequestIssue, ROLES
from test_cloud import Stub, DRAFT
from piano import MOTIF

PROMPT = "保留前两小节每个音，写满八小节。"
SCORE = dict(
    genre="配乐",
    sections=[["原句", 2, 45], ["续写", 6, 65]],
    harmony=["N"] * 8,
    tracks={
        "upper": [
            [8, "1/3", 67, 75],
            ["25/3", "2/3", 66, 64],
            [10, 3, 62, 61],
            [13, 5, 69, 63],
            [20, 1, 62, 67],
            [22, 1, 65, 71],
            [24, 2, 68, 64],
            [28, 3, 69, 52],
        ],
        "drums": [[8, 0.5, 36, 97], [8, 0.5, 42, 38]],
    },
)


def seed():
    d = project()
    d["harmony"] = ["N"] * 16
    d["upper"] = [[f"seed{i}", *row, 0] for i, row in enumerate(MOTIF)]
    return d


def compose(d, request, c, ids=None):
    return ds.generate(
        c,
        d,
        request,
        "upper",
        (20, 24) if ids else (0, d["lengthQN"]),
        True,
        100 if ids else 0,
        "配乐",
        108,
        threading.Event(),
        ids,
    ).score


class ContractTests(unittest.TestCase):
    def test_negative_and_positive_cases(self):
        for q in (
            "写8小节",
            "写一首八小节钢琴独奏，别加鼓点",
            "保留前两小节，续写六小节",
            "写成八小节",
            "前两小节保持不变，续写到八小节",
        ):
            self.assertEqual(ec.from_request(q).totalBars, 8)
        d = seed()
        with self.assertRaises(RequestIssue):
            compose(d, PROMPT, Stub(DRAFT))
        self.assertEqual(d, seed())
        for q in ("只许钢琴独奏，别加鼓点", "全程无鼓", "只给一条旋律，别铺底"):
            with self.assertRaises(ValueError):
                ds.apply(d, ds.decode(SCORE), 0, "upper", (0, 64), q, "配乐")
        c = ec.from_request("前两小节无鼓，第3小节加入鼓")
        s = ds.decode(SCORE)
        c.verify(d, s)
        s["drums"][0][1] = 0
        with self.assertRaises(ValueError):
            c.verify(d, s)
        tail = dict(SCORE, tracks={"upper": [[8, 1, 62, 70]]})
        with self.assertRaises(ValueError):
            ds.apply(d, ds.decode(tail), 0, "upper", (0, 64), PROMPT, "配乐")
        ds.apply(d, ds.decode(tail), 0, "upper", (0, 64), PROMPT + "末尾留白。", "配乐")

    def test_invalid_repaired_and_exact_edit(self):
        class Repair(Stub):
            def call(self, p):
                if len(self.calls) == 2:
                    self.calls.append(p)
                    return SCORE
                return super().call(p)

        c = Repair(DRAFT)
        original = seed()
        song = compose(original, PROMPT, c)
        self.assertEqual(len(c.calls), 4)
        self.assertEqual(original, seed())
        self.assertEqual(song["upper"][:10], original["upper"])
        self.assertEqual([n[4] for n in song["drums"]], [97, 38])
        self.assertEqual(song["upper"][10][2], 1 / 3)
        ids = {n[0] for n in song["upper"] if 20 <= n[1] < 24}
        ref = deepcopy(song)
        next(n for n in ref["upper"] if n[1] == 22)[1] = 22.5
        events = [n[1:5] for n in ref["upper"] if n[0] in ids]
        self.assertEqual(
            compose(song, "只把最后一个音晚半拍", Stub(dict(events=events)), ids), ref
        )
        events[0][3] = 50
        with self.assertRaises(RequestIssue):
            compose(song, "只把最后一个音晚半拍", Stub(dict(events=events)), ids)

    def test_smf_and_excerpt(self):
        doc = ds.apply(seed(), ds.decode(SCORE), 0, "upper", (0, 64), PROMPT, "配乐")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            audio.midi(path / "score.mid", doc, 108)
            data = midi_import.read(path / "score.mid")
            self.assertEqual(data["bpm"], 108)
            for r in ROLES:
                self.assertEqual(
                    [n[1:] for n in data["score"][r]], [n[1:] for n in doc[r]]
                )
            projects.save(path / "data.concorde", data)
            self.assertEqual(projects.read(path / "data.concorde"), data)
            for blob in (b"", b"MThd", (path / "score.mid").read_bytes()[:-3]):
                (path / "broken.mid").write_bytes(blob)
                with self.assertRaises(ValueError):
                    midi_import.read(path / "broken.mid")
            ctx = audio.context_window((20, 24), 32)
            self.assertEqual(ctx, (16, 28))
            audio.render(path / "all.wav", doc, 108, [False] * 6)
            audio.render(path / "part.wav", doc, 108, [False] * 6, *ctx)
            with wave.open(str(path / "all.wav")) as full, wave.open(
                str(path / "part.wav")
            ) as part:
                full.setpos(round(16 * 60 / 108 * audio.RATE))
                self.assertEqual(
                    part.readframes(part.getnframes()),
                    full.readframes(part.getnframes()),
                )
