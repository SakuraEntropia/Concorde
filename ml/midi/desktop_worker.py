"""Resident offline MIDI process. One request and response per UTF-8 line.

The host owns timing, permissions and independent score validation. It supplies
training-format prompt/choice strings and, optionally, note slots with several
pitch and velocity options. No executable expressions, model paths or network
addresses are accepted over this channel.
"""

import argparse
import json
import math
import os
from pathlib import Path
import sys


LIMIT = 1536
MAX_LINE = 4 * 1024 * 1024


class Invalid(ValueError):
    pass


def check(ok):
    if not ok:
        raise Invalid("模型请求超出范围，请缩小选区或减少候选。")


def validate(jobs):
    check(type(jobs) is list and 0 < len(jobs) <= 128)
    for job in jobs:
        check(isinstance(job, dict) and type(job.get("prompt")) is str
              and 0 < len(job["prompt"]) <= 8192)
        choices = job.get("choices", [])
        slots = job.get("slots", [])
        check(isinstance(choices, list) and len(choices) <= 16
              and all(type(c) is str and 0 < len(c) <= 8192 for c in choices))
        check(isinstance(slots, list) and len(slots) <= 32 and (slots or choices))
        for row in slots:
            check(isinstance(row, list) and len(row) == 5)
            role, at, pitches, duration, velocities = row
            check(all(type(i) is int for i in (role, at, duration))
                  and 0 <= role <= 18 and 0 <= at < at + duration <= 480 * 256)
            for numbers, low in ((pitches, 0), (velocities, 1)):
                check(isinstance(numbers, list) and 0 < len(numbers) <= 128
                      and all(type(n) is int and low <= n <= 127 for n in numbers))


def groups(rows, key, budget):
    """Sort by width and cap the padded token count, keeping original indices."""
    batch = []
    for row in sorted(rows, key=key):
        if batch and (len(batch) + 1) * key(row) > budget:
            yield batch
            batch = []
        batch.append(row)
    if batch:
        yield batch


class Cursor:
    """Advance over literals and common prefixes until a real model choice."""

    def __init__(self, tok, prompt_ids, slots):
        self.parts = []
        self.answer = []
        self.pending = prompt_ids.copy()

        def part(strings):
            self.parts.append([tok.encode(x, add_special_tokens=False) for x in strings])

        for i, (role, at, pitches, dur, velocities) in enumerate(slots):
            start = '{"op":"add","notes":[[' if i == 0 else ""
            end = "]]}" if i == len(slots) - 1 else "],["
            part([f"{start}{role},{at},"])
            part([f"{p}," for p in pitches])
            part([f"{dur},"])
            part([str(v) + end for v in velocities])
        self.width = len(prompt_ids) + sum(max(map(len, options)) for options in self.parts) + 1
        check(self.width <= LIMIT)
        self.advance()

    def advance(self, token=None):
        while self.parts:
            options = self.parts[0]
            self.allowed = sorted({s[0] for s in options})
            if token is None:
                if len(self.allowed) > 1:
                    return
                token = self.allowed[0]
            self.answer.append(token)
            self.pending.append(token)
            rest = [s[1:] for s in options if s[0] == token]
            if rest[0]:
                self.parts[0] = rest
            else:
                self.parts.pop(0)
            token = None
        self.allowed = []


def mapped_base(folder):
    """Load the already verified v3 BF16 shards into disposable file-backed storage.

    Windows accounts private, copy-on-write mappings against the commit limit.
    Map a temporary *copy* with shared writes instead. Each tensor owns a view
    keeping that mapping alive, never a writable view of the downloaded files.
    """
    import mmap
    import shutil
    import tempfile
    import torch
    from accelerate import init_empty_weights
    from transformers import AutoConfig, AutoModelForCausalLM

    config = AutoConfig.from_pretrained(folder, local_files_only=True)
    with init_empty_weights():
        base = AutoModelForCausalLM.from_config(
            config, torch_dtype=torch.bfloat16, attn_implementation="sdpa")
    index = json.loads((folder / "model.safetensors.index.json").read_bytes())["weight_map"]
    shards = sorted(set(index.values()))
    check(all(Path(name).name == name and name.endswith(".safetensors") for name in shards))
    if shutil.disk_usage(tempfile.gettempdir()).free < sum((folder/name).stat().st_size for name in shards):
        raise Invalid("本地 7B 推理需要约 16 GB 临时磁盘空间。")
    state = {}
    for name in shards:
        # The hashes of the index and every shard are checked by train.base_hash.
        with (folder/name).open("rb") as source, tempfile.TemporaryFile() as scratch:
            size = int.from_bytes(source.read(8), "little")
            check(0 < size <= 16 * 1024 ** 2)
            header = json.loads(source.read(size))
            header.pop("__metadata__", None)
            shutil.copyfileobj(source, scratch, 4 * 1024 ** 2)
            scratch.flush()
            mapping = mmap.mmap(scratch.fileno(), 0, access=mmap.ACCESS_WRITE)
        for key, spec in header.items():
            start, end = spec["data_offsets"]
            count = math.prod(spec["shape"])
            check(index.get(key) == name and key not in state and spec["dtype"] == "BF16"
                  and 0 <= start < end <= len(mapping) and end - start == 2 * count)
            state[key] = torch.frombuffer(mapping, dtype=torch.bfloat16, count=count,
                                          offset=start).reshape(spec["shape"])
    base.load_state_dict(state, strict=True, assign=True)
    return base


def merge_adapter(model, dtype, mapped):
    from peft.tuners.lora import LoraLayer

    # PEFT 0.10 promotes each merged projection to FP32. Recast immediately.
    for layer in model.modules():
        if isinstance(layer, LoraLayer):
            weight = layer.get_base_layer().weight
            backing = weight.detach() if mapped else None
            layer.merge()
            if mapped:
                backing.copy_(weight.detach())
                weight.data = backing
            else:
                layer.get_base_layer().to(dtype=dtype)
    return model.unload().eval()


def cpu_int8(model, torch, lora_type):
    """Merge and pack one projection at a time. Keep embeddings and digit head in BF16."""
    from torch.ao.nn.quantized.dynamic import Linear
    from torch.ao.quantization import per_channel_dynamic_qconfig

    class Projection(torch.nn.Module):
        def __init__(self, layer):
            super().__init__()
            layer.qconfig = per_channel_dynamic_qconfig
            self.packed = Linear.from_float(layer.float())

        def forward(self, x):
            return self.packed(x.float()).to(x.dtype)

    def pack(module):
        for key, layer in module.named_children():
            if isinstance(layer, lora_type):
                layer.merge()
                layer = layer.get_base_layer()
            if isinstance(layer, torch.nn.Linear):
                setattr(module, key, Projection(layer))
            else:
                pack(layer)

    # The PEFT wrapper is no longer needed after replacing each LoRA projection.
    base = model.get_base_model()
    with torch.no_grad():
        pack(base.model)
    return base.eval()


class Engine:
    def __init__(self, version, adapter=None, expected_sha256=None):
        import torch
        import listen
        import train

        torch.set_num_threads(min(6, os.cpu_count() or 1))
        self.torch = torch
        self.prefix = train.prefix
        self.cuda = (os.getenv("CONCORDE_MIDI_DEVICE") != "cpu"
                     and torch.cuda.is_available() and torch.cuda.is_bf16_supported())
        path = Path("ml/models") / f"concorde-midi-{version}"
        large = version == "v3"
        if large and self.cuda and not os.getenv("CONCORDE_MIDI_DEVICE"):
            # Allow room for a merged BF16 base, KV cache and temporary projections.
            self.cuda = torch.cuda.mem_get_info()[0] >= 17 * 1024**3
        mapped = large and not self.cuda and os.getenv(
            "CONCORDE_MIDI_MAPPED", "1" if sys.platform == "win32" else "0") == "1"
        if adapter is not None:
            check(large)
            sys.path.append(str(Path(__file__).resolve().parents[2] / "apps/desktop"))
            import midi_adapters
            try:
                path = midi_adapters.resolve(adapter)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                raise Invalid("本地 LoRA 权重或配置校验失败，原稿已保留。") from exc
        dtype = torch.bfloat16 if self.cuda or large else torch.float32
        self.sha = train.digest(path / "adapter_model.safetensors")
        if expected_sha256 is not None and self.sha != expected_sha256:
            raise Invalid("本地模型权重与选择的版本不一致，原稿已保留。")
        if self.cuda:
            model, self.tok = listen.load(path)
        else:
            from transformers import AutoModelForCausalLM, AutoTokenizer

            cfg = json.loads((path / "training.json").read_text(encoding="utf8"))
            folder = train.LARGE if large else train.BASE
            if (train.base_hash(folder) != cfg["model_sha256"]
                    or train.digest(folder / "tokenizer.json") != cfg["tokenizer"]):
                raise Invalid(f"基座校验失败，请重新下载 Concorde MIDI {version} 基座。")
            self.tok = AutoTokenizer.from_pretrained(folder, local_files_only=True)
            base = mapped_base(folder) if mapped else AutoModelForCausalLM.from_pretrained(
                folder, local_files_only=True, torch_dtype=dtype, low_cpu_mem_usage=True,
                attn_implementation="sdpa", use_safetensors=True,
            )
            model = train.restore_adapter(base, path, False)
        if large and not self.cuda and os.getenv("CONCORDE_MIDI_CPU_INT8") == "1":
            from peft.tuners.lora import LoraLayer

            self.net = cpu_int8(model, torch, LoraLayer)
            self.runtime = "cpu-int8"
        else:
            self.net = merge_adapter(model, dtype, mapped)
            self.runtime = "cuda-bf16" if self.cuda else ("cpu-bf16" if large else "cpu-fp32")
        self.device = self.net.device
        self.pad = self.tok.pad_token_id

    def score(self, batch, scores):
        # Right padding is invisible to supervised positions in causal attention.
        torch = self.torch
        width = max(len(ids) for _, _, ids, _ in batch)
        sequences = []
        labels = []
        sizes = []
        for _, _, ids, first in batch:
            pad = width - len(ids)
            sequences.append(ids + [self.pad] * pad)
            labels.append([-1] * (first - 1) + ids[first:] + [-1] * (pad + 1))
            sizes.append(len(ids) - first)
        x = torch.tensor(sequences, device=self.device)
        y = torch.tensor(labels, device=self.device)
        hidden = self.net.model(input_ids=x, use_cache=False).last_hidden_state
        mask = y != -1
        # Chunk the 152k-class projection. Only answers and EOS contribute.
        losses = []
        for h, target in zip(hidden[mask].split(192), y[mask].split(192)):
            logits = self.net.lm_head(h).float()
            losses.append(torch.nn.functional.cross_entropy(logits, target, reduction="none"))
        means = torch.stack([chunk.mean() for chunk in torch.cat(losses).split(sizes)])
        for (i, j, _, _), value in zip(batch, means.tolist()):
            if not math.isfinite(value):
                raise Invalid("模型评分无效，请重新加载模型。")
            scores[i][j] = -value

    def decode(self, batch, generated):
        torch = self.torch
        cursors = [cursor for _, cursor in batch]
        mask = torch.empty((len(batch), 0), dtype=torch.long, device=self.device)
        cache = None
        while any(c.allowed for c in cursors):
            # Send each deterministic run in one pass, caching preceding notes.
            # Gaps in the cache are masked and do not increment rotary positions.
            width = max(len(c.pending) if c.allowed else 0 for c in cursors)
            rows, active, last = [], [], []
            for c in cursors:
                new = c.pending if c.allowed else []
                pad = width - len(new)
                # Cached SDPA in Transformers 4.38 cannot unmask a left prefix
                # longer than the next query. Right-pad and gather each true end.
                rows.append(new + [self.pad] * pad)
                active.append([1] * len(new) + [0] * pad)
                last.append(max(0, len(new)-1))
                c.pending = []
            mask = torch.cat((mask, torch.tensor(active, device=self.device)), dim=1)
            positions = (mask.cumsum(1) - 1).clamp(min=0)[:, -width:]
            out = self.net.model(input_ids=torch.tensor(rows, device=self.device),
                                 attention_mask=mask, position_ids=positions,
                                 past_key_values=cache, use_cache=True)
            cache = out.past_key_values
            # Only digits and, for variable-length numbers, delimiters compete.
            options = [c.allowed or [self.pad] for c in cursors]
            count = max(map(len, options))
            ids = [opts + [opts[-1]] * (count - len(opts)) for opts in options]
            weights = self.net.lm_head.weight[torch.tensor(ids, device=self.device)]
            hidden = out.last_hidden_state[torch.arange(len(last), device=self.device),
                                           torch.tensor(last, device=self.device)]
            logits = torch.bmm(weights, hidden.unsqueeze(-1)).squeeze(-1)
            for c, index in zip(cursors, logits.argmax(-1).tolist()):
                if c.allowed:
                    c.advance(c.allowed[index])
        for i, c in batch:
            generated[i] = self.tok.decode(c.answer, clean_up_tokenization_spaces=False)

    def run(self, jobs):
        rows, cursors, scores = [], [], []
        generated = [None] * len(jobs)
        for i, job in enumerate(jobs):
            x = self.tok.encode(self.prefix(job["prompt"]), add_special_tokens=False)
            choices = job.get("choices", [])
            scores.append([None] * len(choices))
            for j, choice in enumerate(choices):
                y = self.tok.encode(choice, add_special_tokens=False) + [self.tok.eos_token_id]
                check(len(x) + len(y) <= LIMIT)
                rows.append((i, j, x + y, len(x)))
            if job.get("slots"):
                cursors.append((i, Cursor(self.tok, x, job["slots"])))
        with self.torch.inference_mode():
            for batch in groups(rows, lambda r: len(r[2]), 4096 if self.cuda else LIMIT):
                self.score(batch, scores)
            for batch in groups(cursors, lambda r: r[1].width, 8192 if self.cuda else LIMIT):
                self.decode(batch, generated)
        return dict(scores=scores, generated=generated, sha256=self.sha, runtime=self.runtime)


def main():
    parser = argparse.ArgumentParser(description="Concorde MIDI desktop worker")
    parser.add_argument("--version", choices=("v2", "v3"), default="v2")
    parser.add_argument("--adapter", help="Registered v3 model identifier, never a filesystem path")
    parser.add_argument("--expected-sha256", help="Verify the selected LoRA before loading the base")
    args = parser.parse_args()
    version = args.version
    # Some native libraries print during import. Keep the protocol on its own FD.
    output = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    engine = None
    while line := sys.stdin.buffer.readline(MAX_LINE + 1):
        try:
            check(len(line) <= MAX_LINE)
            data = json.loads(line.decode("utf8"))
            jobs = data.get("jobs") if isinstance(data, dict) else None
            validate(jobs)
            if engine is None:
                engine = Engine(version, args.adapter, args.expected_sha256)
            reply = engine.run(jobs)
        except Invalid as exc:
            reply = dict(error=str(exc))
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            reply = dict(error="本地模型请求格式不正确。")
        except ImportError:
            reply = dict(error="请先按 ml/midi/README.md 安装本地模型依赖。")
        except FileNotFoundError:
            script = "fetch_7b.py" if version == "v3" else "fetch.py --only model"
            reply = dict(error=f"本地 {version} 权重或基座缺失，基座下载命令为 python ml/midi/{script}。")
        except Exception as exc:
            if os.getenv("CONCORDE_MIDI_DEBUG"):
                import traceback
                traceback.print_exc()
            print("MIDI worker:", type(exc).__name__, str(exc), file=sys.stderr)
            reply = dict(error="本地模型推理失败，请检查基座与权重校验值、内存和显存。")
        output.write((json.dumps(reply, ensure_ascii=False, allow_nan=False) + "\n").encode("utf8"))
        output.flush()
        if len(line) > MAX_LINE:
            return


if __name__ == "__main__":
    main()
