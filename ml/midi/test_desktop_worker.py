"""Transport and constrained decoding tests. The real-weight test is opt-in."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from . import desktop_worker as worker
else:
    import desktop_worker as worker


HERE = Path(__file__).resolve().parent
PROMPT = '{"task":"score","bpm":90,"ticks":48,"from":0,"write":[3],"notes":[]}'
SLOTS = [[3, 0, [61, 62], 6, [1, 10, 101]], [3, 6, [67], 12, [83]]]


class Characters:
    def encode(self, text, *, add_special_tokens):
        return list(text.encode("ascii"))


def exchange(*requests):
    data = b"".join(json.dumps(r).encode() + b"\n" for r in requests)
    result = subprocess.run([sys.executable, str(HERE / "desktop_worker.py")],
                            input=data, capture_output=True, check=True, timeout=180)
    return [json.loads(row) for row in result.stdout.splitlines()]


class WorkerTests(unittest.TestCase):
    def test_mapped_cpu_adapter_preserves_weights_and_logits(self):
        import torch
        from peft import LoraConfig, get_peft_model
        from transformers import AutoModelForCausalLM, Qwen2Config

        with tempfile.TemporaryDirectory() as tmp, torch.random.fork_rng(devices=[]):
            torch.manual_seed(14)
            folder = Path(tmp)
            config = Qwen2Config(vocab_size=64, hidden_size=16, intermediate_size=32,
                                 num_hidden_layers=2, num_attention_heads=2, num_key_value_heads=1)
            base = AutoModelForCausalLM.from_config(config, attn_implementation="sdpa")
            base = base.to(dtype=torch.bfloat16)
            base.save_pretrained(folder, max_shard_size="4KB", safe_serialization=True)
            original = {p: p.read_bytes() for p in folder.iterdir()}
            mapped = worker.mapped_base(folder)
            for k, v in base.state_dict().items():
                self.assertTrue(torch.equal(v, mapped.state_dict()[k]), k)
            results = []
            for target in (base, mapped):
                torch.manual_seed(37)
                model = get_peft_model(target, LoraConfig(r=2, lora_alpha=4,
                                       target_modules=["q_proj", "v_proj"]))
                for name, param in model.named_parameters():
                    if "lora_" in name:
                        param.data = torch.randn(param.shape, dtype=torch.float32) * .05
                net = worker.merge_adapter(model, torch.bfloat16, target is mapped)
                with torch.inference_mode():
                    results.append(net(torch.tensor([[1, 4, 3]])).logits.clone())
            self.assertTrue(torch.equal(*results))
            self.assertEqual(original, {p: p.read_bytes() for p in folder.iterdir()})

    def test_cpu_int8_merges_lora_and_keeps_cache(self):
        try:
            import torch
            from transformers import Qwen2Config, Qwen2ForCausalLM
            from peft import LoraConfig, get_peft_model
            from peft.tuners.lora import LoraLayer
        except ImportError as exc:
            self.skipTest(str(exc))
        if torch.backends.quantized.engine == "none":
            self.skipTest("needs a CPU quantization backend")
        with torch.random.fork_rng(devices=[]), torch.no_grad():
            torch.manual_seed(123)
            cfg = Qwen2Config(hidden_size=64, intermediate_size=128, num_hidden_layers=2,
                              num_attention_heads=4, num_key_value_heads=2, vocab_size=256)
            base = Qwen2ForCausalLM(cfg).to(torch.bfloat16).eval()
            adapter = LoraConfig(r=8, lora_alpha=16, target_modules=["q_proj", "gate_proj"])
            model = get_peft_model(base, adapter)
            x = torch.arange(20).view(1, -1)
            original = model(x).logits
            for name, p in model.named_parameters():
                if "lora_B" in name:
                    p.fill_(0.15)
            reference = model(x).logits
            net = worker.cpu_int8(model, torch, LoraLayer)
            self.assertFalse(any(isinstance(layer, LoraLayer) for layer in net.modules()))
            out = net(x, use_cache=True)
            self.assertTrue(torch.isfinite(out.logits).all())
            self.assertLess((out.logits-reference).norm(), (original-reference).norm())
            tail = net(torch.tensor([[3]]), past_key_values=out.past_key_values)
            self.assertEqual(tail.logits.shape, (1, 1, 256))

    def test_cursor_chooses_only_legal_digits_and_delimiters(self):
        for velocity in (1, 10, 101):
            prompt_ids = [88]
            cursor = worker.Cursor(Characters(), prompt_ids, SLOTS)
            target = f'{{"op":"add","notes":[[3,0,62,6,{velocity}],[3,6,67,12,83]]}}'
            while cursor.allowed:
                token = ord(target[len(cursor.answer)])
                self.assertIn(token, cursor.allowed)
                cursor.advance(token)
            self.assertEqual(bytes(cursor.answer).decode(), target)
            self.assertEqual(prompt_ids, [88])
            self.assertEqual(cursor.pending, prompt_ids + cursor.answer)

    def test_reject_bad_scopes_and_bounds(self):
        for bad in ([], [[True, 0, [61], 1, [90]]], [[3, 0, [], 1, [90]]],
                    [[3, 0, [62], 0, [90]]], [[3, 0, [62], 1, [0]]], SLOTS * 17):
            with self.assertRaises(worker.Invalid):
                worker.validate([dict(prompt=PROMPT, slots=bad)])
        with self.assertRaises(worker.Invalid):
            worker.Cursor(Characters(), [1] * worker.LIMIT, SLOTS)

    def test_batch_budget(self):
        rows = [40, 5, 8, 9, 1, 10, 11, 29]
        batches = list(worker.groups(rows, lambda x: x, 40))
        self.assertEqual(sum(batches, []), sorted(rows))
        self.assertTrue(all(max(b) * len(b) <= 40 for b in batches))

    def test_error_recovery_before_loading_torch(self):
        replies = exchange(dict(jobs=[]), dict(jobs=[dict(prompt=PROMPT, choices=[])]))
        self.assertEqual(len(replies), 2)
        self.assertTrue(all(set(reply) == {"error"} for reply in replies))

    @unittest.skipUnless(os.getenv("CONCORDE_MIDI_TEST_WEIGHTS") == "1", "needs local base")
    def test_real_model_two_requests(self):
        choices = ['{"op":"add","notes":[[3,0,61,12,50]]}',
                   '{"op":"add","notes":[[3,0,71,24,60],[3,24,72,24,90]]}']
        request = dict(jobs=[dict(prompt=PROMPT, choices=choices),
                             dict(prompt=PROMPT, choices=choices[:1], slots=SLOTS),
                             dict(prompt=PROMPT + " 123" * 70, choices=[], slots=SLOTS[:1])])
        replies = exchange(request, request)
        self.assertEqual(len(replies), 2)
        for reply in replies:
            expected = HERE.parent / "models/concorde-midi-v2/verified.json"
            self.assertEqual(reply["sha256"], json.loads(expected.read_text())["sha256"])
            self.assertEqual(list(map(len, reply["scores"])), [2, 1, 0])
            self.assertEqual(len(json.loads(reply["generated"][2])["notes"]), 1)
            self.assertNotEqual(*reply["scores"][0])
            self.assertTrue(all(n < 0 for n in reply["scores"][0]))
            self.assertIsNone(reply["generated"][0])
            notes = json.loads(reply["generated"][1])["notes"]
            self.assertEqual(len(notes), len(SLOTS))
            for (role, at, pitch, dur, vel), slot in zip(notes, SLOTS):
                self.assertEqual((role, at, dur), (slot[0], slot[1], slot[3]))
                self.assertIn(pitch, slot[2])
                self.assertIn(vel, slot[4])
