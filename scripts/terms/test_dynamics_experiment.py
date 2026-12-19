"""Protocol/learning checks only. Do not create a model client or run a worker."""

import json
import unittest
from unittest.mock import patch

if __package__:
    from . import dynamics_experiment as d
else:
    import dynamics_experiment as d


class OfflineChecks(unittest.TestCase):
    def setUp(self):
        self.train, self.holdout = d.corpus()
        self.scores = {p.name: d.simulated_scores(p) for p in self.train + self.holdout}

    def test_wire_is_term_blind_and_only_velocity_differs(self):
        for p in self.train + self.holdout:
            packet = d.midi.wire(p.job, d.local_midi.MODELS["v3"])
            self.assertEqual(set(packet), {"prompt", "choices"})
            prompt = json.loads(packet["prompt"])
            self.assertEqual(set(prompt), {"task", "bpm", "ppq", "ticks", "from",
                                           "write", "tracks", "notes"})
            self.assertEqual(prompt["ppq"], 480)
            self.assertEqual(len(packet["choices"]), 3)
            variants = [json.loads(s)["notes"] for s in packet["choices"]]
            for i, notes in enumerate(variants):
                self.assertEqual([n[:4] for n in notes], [n[:4] for n in variants[0]])
                self.assertEqual(tuple(n[4] for n in notes), p.curves[i])
                self.assertTrue(all(1 <= n[4] <= 127 for n in notes))

    def test_independent_holdout_does_not_change_updates(self):
        for field in (lambda row: tuple(d.steps(row[3])), lambda row: row[4]):
            self.assertTrue(set(map(field, d.TRAIN)).isdisjoint(map(field, d.HOLDOUT)))
        base = d.experiment(self.train, self.holdout, self.scores)
        for p in self.holdout:
            self.scores[p.name] = [-2., -1., 0.]
        changed = d.experiment(self.train, self.holdout, self.scores)
        self.assertEqual(base["trace"], changed["trace"])
        self.assertEqual(base["weights"], changed["weights"])

    def test_hard_examples_and_stopping(self):
        weights, trace = d.train_weights(self.train, self.scores)
        self.assertLessEqual(len(trace), d.MAX_ROUNDS + 1)
        self.assertTrue(all(w > 0 for w in weights))
        self.assertFalse(trace[-1]["mistakes"])
        for step in trace:
            failures = []
            for p in self.train:
                for direction, term in d.TERMS.items():
                    top, _ = d.rank(p, self.scores[p.name], direction, step["weights"])
                    if p.labels[top] != direction:
                        failures.append([p.name, term, top, p.labels.index(direction)])
            self.assertEqual(step["mistakes"], failures)
        with patch.object(d, "MAX_ROUNDS", 1):
            _, short = d.train_weights(self.train, self.scores)
            self.assertEqual(len(short), 2)
            self.assertTrue(short[-1]["mistakes"])

    def test_simulation_cannot_silently_call_a_real_model(self):
        with (patch.object(d.local_midi, "Client", side_effect=AssertionError),
              patch.object(d.midi, "infer", side_effect=AssertionError)):
            result = d.simulate()
            self.assertEqual(result, d.simulate())
        self.assertIsNone(result["adapter"])
        self.assertEqual(result["modelScoreCount"], 0)
        self.assertIn("SIMULATED", result["mode"])
        for split in ("train", "holdout"):
            correct = result[split]["correct"]
            self.assertEqual(correct["rule"], result[split]["tasks"])
            self.assertLessEqual(correct["raw"], result[split]["tasks"] // 2)
            self.assertGreater(correct["reranked"], correct["raw"])

    def test_invalid_scores_fail_closed(self):
        for bad in ([], [1., 2., float("nan")]):
            self.scores[self.train[0].name] = bad
            with self.assertRaisesRegex(ValueError, "Invalid scores"):
                d.experiment(self.train, self.holdout, self.scores)

    def test_reference_report_and_local_adapter_wire(self):
        expected = json.loads((d.HERE / "simulated-report.json").read_bytes())
        self.assertEqual(json.loads(json.dumps(d.simulate())), expected)
        name = "concorde-midi-v3/fixture@" + "a" * 64
        self.assertEqual(d.local_midi.checksum(name), "a" * 64)
        for p in self.train + self.holdout:
            self.assertEqual(d.midi.wire(p.job, name), d.midi.wire(p.job, d.local_midi.MODELS["v3"]))


if __name__ == "__main__":
    unittest.main()
