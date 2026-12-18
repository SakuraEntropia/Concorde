"""Integrated desktop score, authorization, project and export regressions."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from arrangement import demo, project, scope, STYLES, LENGTH, CHORDS
from assistant_engine import compose
from session import ROLES, RequestIssue
import projects
import audio


def make(doc, text, control=0, role="lower", span=(0, 64), provider=None):
    with patch.dict("os.environ", {"CONCORDE_OLLAMA_MODEL": ""}):
        return compose(
            doc, text, role, span, True, bool(control), provider, control=control
        ).score


def snapshot(doc):
    return dict(
        schema=projects.SCHEMA,
        bpm=102,
        modern=True,
        control=60,
        loop=True,
        mute=[True] + [False] * 5,
        score=doc,
    )


class ArrangerTests(unittest.TestCase):
    def test_one_shot_is_complete_with_staggered_entries(self):
        densities = set()
        for text in STYLES:
            result = make(project(), text, span=(8, 10))
            projects.validate(snapshot(result))
            for r in ROLES:
                self.assertTrue(result[r])
            self.assertGreaterEqual(len({result[r][0][1] for r in ROLES}), 3)
            self.assertTrue(
                any(
                    not any(n[1] < bar + 4 and n[1] + n[2] > bar for n in result[r])
                    for r in ROLES
                    for bar in range(0, 64, 4)
                )
            )
            if text == "流行":
                hooks = [s for s in result["sections"] if s["role"] == "hook"]
                self.assertEqual(len(hooks), 2)

                def melody(sec):
                    a, b = sec["startQN"], sec["endQN"]
                    return [
                        (n[1] - a, n[2], n[3]) for n in result["upper"] if a <= n[1] < b
                    ]

                self.assertEqual(melody(hooks[0]), melody(hooks[1]))
            else:
                tail = result["upper"][-1]
                self.assertGreaterEqual(tail[1], result["lengthQN"] - 4)
                self.assertIn(
                    tail[3] % 12, {x % 12 for x in CHORDS[result["harmony"][-1]][1]}
                )
            self.assertGreaterEqual(
                sum(n[1] == result["keys"][0][1] for n in result["keys"]), 3
            )
            densities.add(
                (len(result["bass"]), len(result["pluck"]), len(result["drums"]))
            )
        self.assertEqual(len(densities), 4)

    def test_preserve_motif_locks_and_partial_selection(self):
        src = demo()
        src["upper"][0][3] = 70
        held = src["bass"][0]
        src["locks"].append(dict(id=held[0], field="pitch", value=held[3]))
        before = deepcopy(src)
        result = make(src, "电子编曲")
        self.assertEqual(src, before)
        self.assertIn(held, result["bass"])
        self.assertEqual(result["upper"][0][3], 70)
        self.assertIn(src["lower"][1], result["lower"])
        projects.validate(snapshot(result))
        result = make(src, "电子编配", 60, "drums", (18, 32))
        for r in ROLES:
            if r not in scope(60, "drums"):
                self.assertEqual(src[r], result[r])
            else:

                def outside(d):
                    return [n for n in d[r] if n[1] < 18 or n[1] + n[2] > 32]

                self.assertEqual(outside(src), outside(result))
        projects.validate(snapshot(result))
        self.assertEqual(src["harmony"], result["harmony"])
        for _, at, _, p, _, _ in result["bass"]:
            if 20 <= at < 32 and at % 4 == 0:
                self.assertEqual(p % 12, CHORDS[src["harmony"][int(at // 4)]][0])

    def test_scope_strictly_narrows_and_professional_is_local(self):
        for r in ROLES:
            parts = set(ROLES)
            for control in range(0, 101, 20):
                allowed = set(scope(control, r))
                self.assertTrue(allowed <= parts)
                self.assertEqual(len(allowed), 6 - control // 20)
                self.assertIn(r, allowed)
                parts = allowed
        src = demo()
        result = make(src, "上移 1 半音", 100, "keys", (48, 52))
        self.assertEqual([r for r in ROLES if src[r] != result[r]], ["keys"])
        self.assertTrue(
            all(
                n[3] == m[3] + int(48 <= m[1] < 52)
                for n, m in zip(result["keys"], src["keys"])
            )
        )
        with self.assertRaises(RequestIssue):
            make(src, "倒影", 100, "keys")
        peak = max(src["upper"], key=lambda n: n[3])
        changed = make(src, "最高点", 100)
        self.assertEqual(
            next(n[3] for n in changed["lower"] if n[1] == peak[1]), peak[3] - 1
        )
        self.assertEqual(
            next(n[3] for n in changed["lower"] if n[1] == peak[1] + 1), peak[3] - 3
        )

    def test_model_refines_full_draft_once_or_falls_back(self):
        packets = []

        def provider(packet):
            packets.append(packet)
            return {"pitches": {"upper-48-0": 73}}

        d = make(project(), "抒情", provider=provider)
        self.assertEqual(len(packets), 1)
        self.assertEqual(set(packets[0]["score"]), set(ROLES))
        self.assertIn("compiler", packets[0])
        self.assertEqual(next(n[3] for n in d["upper"] if n[0] == "upper-48-0"), 73)
        fallback = make(
            project(), "抒情", provider=lambda p: {"pitches": {"upper-0-0": 38}}
        )
        self.assertEqual(fallback, make(project(), "抒情"))

    def test_file_roundtrip_rejection_and_atomic_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "样例.concorde"
            data = snapshot(demo())
            projects.save(path, data)
            self.assertEqual(projects.read(path), data)
            bad = deepcopy(data)
            bad["score"]["drums"][0][2] = 999
            with self.assertRaises(ValueError):
                projects.save(path, bad)
            with patch("projects.os.replace", side_effect=OSError):
                with self.assertRaises(OSError):
                    projects.save(path, snapshot(project()))
            self.assertEqual(projects.read(path), data)
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_polyphonic_midi_and_sustained_mid_bar_audition(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mix.mid"
            data = demo()
            audio.midi(path, data, 120)
            raw = path.read_bytes()
            self.assertEqual(raw.count(b"MTrk"), 7)
            self.assertEqual(int.from_bytes(raw[10:12], "big"), 7)
            self.assertIn(bytes([0x99, 36]), raw)
            self.assertIn(bytes([0x89, 36, 0]), raw)
            for role in ROLES:
                self.assertIn(role.encode(), raw)
            audio.render(path, data, 120, [True, True, False, True, True, True], 61)
            with wave.open(str(path)) as w:
                self.assertEqual(w.getnframes(), (LENGTH - 61) * audio.RATE // 2)
                self.assertTrue(any(w.readframes(1024)))
