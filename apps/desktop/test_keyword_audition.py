"""Verify actual performed events, rendered audio and isolated preview lifecycle."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

import audio
import composer
import music_keywords as kw
from keyword_examples import BEATS, EXAMPLES, score
from keyword_audition import Player
from performance import played, PPQ
from session import ROLES


def events(key, role="upper"):
    example = EXAMPLES[key]
    return tuple(played(score(c), role, internal=True) for c in (example.original, example.effect))


def pitches(notes):
    return [n[3] for n in notes]


def times(notes):
    return [(round(n[1]*PPQ), round(n[2]*PPQ)) for n in notes]


class EventTests(unittest.TestCase):
    def test_catalog_and_bounds(self):
        names = "上行旋律 下行旋律 重复 模仿 倒影 逆行 移调 三连音 切分 分解和弦 渐强 持续低音"
        self.assertEqual({next(kw.scan(name)).id for name in names.split()}, set(EXAMPLES))
        self.assertNotIn("scene.reflection", EXAMPLES)
        self.assertEqual(kw.BY_ID["motif.transpose"].support, kw.REFERENCE)
        for key, example in EXAMPLES.items():
            with self.subTest(key=key):
                self.assertTrue(example.hint)
                self.assertIn(kw.BY_ID[key], composer.search(kw.BY_ID[key].zh))
                self.assertIn(key, [i.value.concept for i in composer.analyze(kw.BY_ID[key].zh).items
                                    if i.decision.status == "accepted"])
                for clip in (example.original, example.effect):
                    doc = score(clip)
                    for role in ROLES:
                        for _, t, d, p, v, _ in played(doc, role, internal=True):
                            self.assertTrue(0 <= t < t+d <= BEATS)
                            self.assertTrue(0 <= p <= 127 and 1 <= v <= 127)

    def melody(self, key):
        a, b = events(key)
        self.assertEqual(times(a), times(b))
        self.assertEqual([n[4] for n in a], [n[4] for n in b])
        return pitches(a), pitches(b)

    def test_rise(self):
        a, b = self.melody("melody.rise")
        self.assertEqual(len(set(a)), 1)
        self.assertEqual(b, sorted(set(b)))

    def test_fall(self):
        a, b = self.melody("melody.fall")
        self.assertEqual(len(set(a)), 1)
        self.assertEqual(b, sorted(set(b), reverse=True))

    def test_repeat(self):
        a, b = self.melody("motif.repeat")
        self.assertNotEqual(a[:4], a[4:])
        self.assertEqual(b, a[:4]*2)

    def test_imitation(self):
        lead, same = events("texture.imitation")
        self.assertEqual(lead, same)
        a, b = events("texture.imitation", "lower")
        self.assertNotEqual(pitches(a), pitches(b))
        self.assertEqual(pitches(b), [p-12 for p in pitches(lead)])
        self.assertEqual(times(b), [(t+PPQ, d) for t, d in times(lead)])

    def test_inversion(self):
        a, b = self.melody("motif.inversion")
        self.assertEqual([p+q for p, q in zip(a, b)], [2*a[0]]*len(a))

    def test_retrograde(self):
        a, b = self.melody("motif.retrograde")
        self.assertEqual(b, a[::-1])

    def test_transpose(self):
        a, b = self.melody("motif.transpose")
        self.assertEqual(b, [p+5 for p in a])

    def test_triplets_against_steady_pulse(self):
        a, b = events("rhythm.triplet")
        self.assertEqual(times(a), [(240*i, 240) for i in range(8)])
        self.assertEqual(times(b), [(160*i, 160) for i in range(12)])
        self.assertEqual(pitches(a)[::2], pitches(b)[::3])
        pulse, other = events("rhythm.triplet", "lower")
        self.assertEqual(pulse, other)
        self.assertEqual(times(pulse), [(480*i, 480) for i in range(4)])

    def test_syncopation_crosses_beat_without_reattack(self):
        a, b = events("rhythm.syncopation")
        self.assertEqual(pitches(a), pitches(b))
        self.assertEqual(times(a), [(480*i, 480) for i in range(4)])
        self.assertEqual(times(b), [(0, 240), (240, 720), (960, 240), (1200, 720)])
        pulse, other = events("rhythm.syncopation", "lower")
        self.assertEqual(pulse, other)
        for t, _ in times(pulse)[1::2]:
            self.assertTrue(any(at < t < at+d for at, d in times(b)))
            self.assertNotIn(t, [at for at, d in times(b)])

    def test_arpeggio(self):
        a, b = events("texture.arpeggio")
        self.assertEqual(pitches(a), pitches(b))
        self.assertEqual([n[1] for n in a], [0]*4 + [2]*4)
        self.assertEqual([n[1] for n in b], [i/2 for i in range(8)])
        self.assertEqual([n[1]+n[2] for n in a], [n[1]+n[2] for n in b])

    def test_crescendo(self):
        a, b = events("dynamics.crescendo")
        self.assertEqual(times(a), times(b))
        self.assertEqual(pitches(a), pitches(b))
        self.assertEqual(len({n[4] for n in a}), 1)
        self.assertEqual([n[4] for n in b], sorted({n[4] for n in b}))

    def test_pedal_point(self):
        a, b = events("harmony.pedal")
        self.assertEqual(a, b)
        self.assertGreater(len(set(pitches(b))), 2)
        a, b = events("harmony.pedal", "keys")
        self.assertGreater(len(set(pitches(a))), 1)
        self.assertEqual(times(b), [(0, 4*PPQ)])
        self.assertLess(b[0][3], min(pitches(events("harmony.pedal")[1])))


class AudioTests(unittest.TestCase):
    def test_render_all_pairs(self):
        with TemporaryDirectory() as path:
            wav = Path(path) / "clip.wav"
            for key, example in EXAMPLES.items():
                with self.subTest(key=key):
                    buffers = []
                    for clip in (example.original, example.effect):
                        doc = score(clip)
                        before = deepcopy(doc)
                        audio.render(wav, doc, 120, [False]*len(ROLES))
                        self.assertEqual(doc, before)
                        with wave.open(str(wav)) as f:
                            self.assertEqual((f.getframerate(), f.getnframes(), f.getsampwidth()),
                                             (audio.RATE, 2*audio.RATE, 2))
                            data = f.readframes(f.getnframes())
                            self.assertTrue(any(data))
                            buffers.append(data)
                    self.assertTrue(buffers[0] != buffers[1])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.desk = SimpleNamespace(tmp=self.tmp, bpm=120, closed=False, running=False, root=Mock())
        self.player = Player(self.desk)
        self.addCleanup(self.player.close)
        self.player.output = Mock(player=None)
        self.notify = Mock()
        self.example = EXAMPLES["motif.repeat"]

    def test_cache_includes_voice_tempo_and_notes(self):
        render = self.player._render
        a, b = self.example.original, self.example.effect
        alt = (("lower", a[0][1]),)
        path = render(a, 120)
        self.assertEqual(path, render(a, 120))
        self.assertEqual(len({p.read_bytes() for p in
                              (path, render(a, 100), render(alt, 120), render(b, 120))}), 4)
        for bpm in range(130, 162):
            render(a, bpm)
        self.assertFalse(path.exists())
        self.assertEqual(len(list(Path(self.tmp.name).glob("*.wav"))), 32)

    def test_late_render_and_rapid_switch(self):
        p = self.player
        started, release = Event(), Event()
        render = p._render

        def slow(clip, bpm):
            started.set()
            release.wait(4)
            return render(clip, bpm)

        with patch.object(p, "_render", slow):
            p.play(self.example.original, "原版", self.notify)
            self.assertTrue(started.wait(2))
            stale = self.desk.root.after.call_args.args[1]
            for _ in range(10):
                p.play(self.example.original, "原版", self.notify)
                p.play(self.example.effect, "效果", self.notify)
            ready = self.desk.root.after.call_args.args[1]
            release.set()
            result = p.job.result(5)
            stale()
            p.output.start.assert_not_called()
            ready()
            p.output.start.assert_called_once_with(result, False)
            self.assertEqual(result, render(self.example.effect, 120))
            p.stop()
            ready()
            p.output.stop.assert_called_once()
            self.assertIsNone(p.job)

    def test_device_failure_and_project_playback(self):
        p = self.player
        self.desk.running = True
        p.play(self.example.original, "原版", self.notify)
        p.output.stop.assert_not_called()
        p.output.start.assert_not_called()
        self.assertIsNone(p.job)
        self.desk.running = False
        p.output.start.side_effect = RuntimeError("no device")
        p.play(self.example.effect, "效果", self.notify)
        if p.job:
            p.job.result(5)
            self.desk.root.after.call_args.args[1]()
        self.assertIn("设备", self.notify.call_args.args[0])
        self.assertFalse(p.playing)
        self.assertIsNone(p.timer)
