"""Independent bad response fixtures and round-trip checks. No API connection."""

from copy import deepcopy
from pathlib import Path
import tempfile, threading, unittest
from unittest.mock import patch
import wave
import audio, projects, deepseek as ds, midi_import, edit_contract as ec
import intent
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

    def test_first_onset_is_required_inside_the_specified_bar(self):
        d = seed()
        score = ds.decode(DRAFT)
        for role, name in zip(ROLES, ("钢琴", "副旋律", "弦乐", "贝斯", "吉他", "鼓组")):
            with self.subTest(role=role):
                contract = intent.parse(f"4小节配乐，{name}第3小节进入").contract()
                for starts in ([], [7.5, 8], [12], [13, 7]):
                    score[role] = [[f"n{i}", t, 1, 60, 80, 0] for i, t in enumerate(starts)]
                    with self.assertRaisesRegex(ValueError, "第3小节"):
                        contract.verify(d, score)
                for t in (8, 11.5):
                    score[role] = [["n", t, 1, 60, 80, 0]]
                    contract.verify(d, score)

    def test_required_track_survives_plan_and_intent_round_trip(self):
        parsed = intent.parse("4小节配乐，前两小节无鼓，鼓组必须出现")
        contract = intent.Intent.from_packet(parsed.packet()).contract()
        with self.assertRaisesRegex(ec.TrackIssue, "鼓组"):
            contract.merge({"forbidden": ["drums"]})
        contract = contract.merge({"forbidden": ["bass"]})
        song = ds.decode(DRAFT)
        with self.assertRaisesRegex(ec.TrackIssue, "鼓组"):
            contract.verify(seed(), song)
        song["drums"] = [["drum", 12, 1, 36, 80, 0]]
        contract.verify(seed(), song)

    def test_cloud_accompaniment_restores_the_original_melody(self):
        source = seed()
        accompaniment = dict(SCORE, tracks={"keys": [[0, 4, 60, 75], [8, 2, 64, 70]]})
        for phrase in ("保留旋律", "保留主旋律"):
            with self.subTest(phrase=phrase):
                song = compose(source, f"写8小节配乐，{phrase}，添加伴奏", Stub(accompaniment))
                self.assertEqual(song["upper"], seed()["upper"])
                self.assertTrue(song["keys"])
                self.assertEqual(source, seed())

    def test_missing_entry_rejected_but_silence_alone_is_allowed(self):
        source = seed()
        client = Stub(DRAFT)
        with self.assertRaisesRegex(RequestIssue, "鼓组.*第3小节"):
            compose(source, "4小节配乐，第3小节鼓组进入", client)
        self.assertIn("第3小节", client.calls[2]["messages"][-1]["content"])
        self.assertEqual(source, seed())
        song = compose(source, "4小节配乐，前两小节无鼓", Stub(DRAFT))
        self.assertFalse(song["drums"])
        with self.assertRaisesRegex(RequestIssue, "弦乐"):
            compose(source, "4小节配乐，必须出现弦乐", Stub(DRAFT))

    def test_corrected_drum_entry_can_be_accepted(self):
        class Repair(Stub):
            def call(self, payload):
                if len(self.calls) == 2:
                    self.calls.append(payload)
                    fixed = deepcopy(DRAFT)
                    fixed["bars"][2] += " D=36:2"
                    return fixed
                return super().call(payload)

        client = Repair(DRAFT)
        song = compose(seed(), "4小节配乐，第3小节鼓组进入", client)
        self.assertEqual(len(client.calls), 4)
        self.assertIn("第3小节", client.calls[2]["messages"][-1]["content"])
        self.assertEqual(song["drums"][0][1], 8)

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
