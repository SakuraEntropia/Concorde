"""Synthetic feedback and held-out keyword slates. No user files or network."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import json

import composer
import preferences as pref
import suggestions
from test_semantic_intent import find
from test_suggestions import RAIN, row

REST, ARP = "rhythm.rest", "texture.arpeggio"
PAIR = ("prefer", REST, ARP)
HELD_OUT = "雨夜，钢琴"


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "preferences.json"
        self.store = pref.Store(self.path)
        self.doc = composer.analyze(HELD_OUT)
        self.base = suggestions.pending(self.doc)

    def rank(self):
        return pref.rank(self.doc, self.store.read())

    def test_default_pause_restart_reset_and_delete(self):
        self.assertFalse(self.store.record(*PAIR))
        self.assertFalse(self.path.parent.exists())
        self.assertEqual(self.rank(), (self.base, {}))
        self.store.set_enabled(True)
        for _ in range(3):
            self.assertTrue(self.store.record(*PAIR))
        second = pref.Store(self.path)
        self.assertEqual(second.read().events, (PAIR,) * 3)
        second.set_enabled(False)
        frozen = self.path.read_bytes()
        self.assertFalse(self.store.record("accept", REST))
        self.assertEqual(self.path.read_bytes(), frozen)
        self.assertEqual(self.rank(), (self.base, {}))
        second.set_enabled(True)
        self.assertEqual(self.rank()[0][0].value.concept, REST)
        self.store.reset()
        self.assertEqual(second.read(), pref.Profile(True))
        self.assertEqual(self.rank(), (self.base, {}))
        self.store.record(*PAIR)
        self.store.delete()
        self.assertFalse(second.record(*PAIR))
        self.assertFalse(self.path.exists())
        self.assertEqual(self.rank(), (self.base, {}))

    def test_held_out_cold_start_opposites_and_diversity(self):
        training = composer.analyze(RAIN)
        for key in (REST, ARP):
            self.assertIn(find(training, key), suggestions.pending(training))
        self.store.set_enabled(True)
        self.assertEqual(self.base[0].value.concept, ARP)
        for _ in range(2):
            self.store.record(*PAIR)
            self.assertEqual(self.rank(), (self.base, {}))
        self.store.record("accept", REST)
        self.store.record("reject", ARP)
        ranked, why = self.rank()
        self.assertEqual((ranked[0].value.concept, ranked[-1].value.concept), (REST, ARP))
        self.assertEqual(why[ranked[0].ref], ("优先", "本地偏好 · 支持 3 / 反对 0"))
        self.assertEqual(why[ranked[-1].ref], ("后移", "本地偏好 · 支持 0 / 反对 3"))
        self.assertCountEqual(ranked, self.base)
        self.assertEqual(ranked[1:-1], tuple(i for i in self.base if i.ref not in why))
        for _ in range(3):
            self.store.record("prefer", ARP, REST)
        self.assertEqual(self.rank(), (self.base, {}))
        for _ in range(2):
            self.store.record("prefer", ARP, REST)
        reversed_order, _ = self.rank()
        self.assertEqual((reversed_order[0].value.concept, reversed_order[-1].value.concept), (ARP, REST))

    def test_constraints_locks_rejections_and_stale_draft(self):
        doc = composer.analyze("孤独，雨夜，钢琴开头，大调，摇滚，禁止鼓组，不要连奏")
        doc = doc.decide(find(doc, "instrument.piano").ref, "lock")
        doc = doc.decide(find(doc, ARP).ref, "reject")
        doc = composer.analyze(doc.raw, doc)
        blocked = ("instrument.drums", "harmony.minor", "melody.legato", "instrument.piano", ARP)
        profile = pref.Profile(True, tuple(("accept", k) for k in blocked) * 4)
        ranked, why = pref.rank(doc, profile)
        self.assertTrue(set(blocked).isdisjoint(i.value.concept for i in ranked))
        self.assertFalse(why)
        self.assertTrue(find(doc, "instrument.piano").decision.locked)
        self.assertIn("drums", doc.compile().intent.forbidden)
        stale = self.doc.add("不要休止")
        self.assertEqual(pref.rank(stale, pref.Profile(True, (PAIR,) * 3)),
                         (suggestions.pending(stale), {}))

    def test_display_only_and_no_cloud_feedback(self):
        client = Mock(model="mock")
        def snapshot():
            return (self.doc.packet(), self.doc.compile(), suggestions.preview(self.doc),
                    suggestions.payload(client, self.doc, {}, change=True))
        before = snapshot()
        profile = pref.Profile(True, (PAIR,) * 3)
        ranked, why = pref.rank(self.doc, profile)
        self.assertTrue(why)
        self.assertNotEqual(ranked, self.base)
        self.assertEqual(snapshot(), before)
        cloud = suggestions.decode(self.doc, dict(suggestions=[row(ARP), row(REST)]))
        self.assertEqual(pref.rank(cloud, profile), (suggestions.pending(cloud), {}))
        self.assertFalse(any(map(pref.eligible, suggestions.pending(cloud))))
        self.assertFalse(pref.eligible(find(composer.analyze(RAIN), "rhythm.tempo")))

    def test_strict_minimal_storage_and_bound(self):
        self.store.set_enabled(True)
        for invalid in (("listen", REST), ("view", REST), ("accept", "secret"),
                        ("accept", REST, ARP), ("prefer", REST, REST), ("prefer", REST),
                        ("reject", {}), ("accept", "rhythm.tempo")):
            self.assertFalse(self.store.record(*invalid))
        with patch.object(pref, "LIMIT", 2):
            self.store.record("reject", ARP)
            self.store.record("accept", REST)
            self.store.record(*PAIR)
        self.assertEqual(json.loads(self.path.read_text("utf-8")),
                         dict(schema=pref.SCHEMA, enabled=True, events=[["accept", REST], list(PAIR)]))

    def test_untrusted_or_unreadable_store_never_enables(self):
        self.store.set_enabled(True)
        for data in (b"{", b"x" * 65537, json.dumps(dict(schema=pref.SCHEMA, enabled=1,
                                                          events=[])).encode(),
                     json.dumps(dict(schema=pref.SCHEMA, enabled=True,
                                     events=[["accept", "unknown"]])).encode()):
            self.path.write_bytes(data)
            self.assertTrue(self.store.read().unreadable)
            self.assertFalse(self.store.record(*PAIR))
            self.assertEqual(self.rank(), (self.base, {}))
            self.assertEqual(self.path.read_bytes(), data)
        self.store.delete()
        self.assertEqual(self.store.read(), pref.Profile())
