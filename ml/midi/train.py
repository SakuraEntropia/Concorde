"""Single GPU SFT. Only answer and end-of-message tokens receive a loss."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import random
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("BITSANDBYTES_NOWELCOME", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
import torch
from torch.nn import functional as F
import transformers
from transformers import AutoModelForCausalLM, AutoTokenizer
import peft
from peft import LoraConfig, PeftModel, get_peft_model

LOCAL = Path(".concorde-local")
BASE = LOCAL / "Qwen2.5-1.5B-Instruct"
LARGE = LOCAL / "Qwen2.5-7B-Instruct"
DATA = LOCAL / "score-data"
RUN = Path("ml/runs/cinematic")
WEIGHTS = {"commu": 68, "tanner": 12, "original": 10, "POP909": 5, "Groove": 4, "BabySlakh": 1}
SYSTEM = ("Concorde MIDI. Reply with one compact JSON operation. "
          "add notes=[role,start,pitch,duration,velocity], 12 ticks per beat. "
          "Only write listed roles from the boundary. Respect locks.")
MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "up_proj", "down_proj", "gate_proj"]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prefix(prompt):
    system = SYSTEM
    if '"ppq"' in prompt and json.loads(prompt).get("ppq") == 480:
        system = SYSTEM.replace("12 ticks", "480 ticks").replace(
            "role,start", "track,start") + " Track indexes refer to tracks=[source index,GM program], 128=drums."
    return (f"<|im_start|>system\n{system}<|im_end|>\n"
            f"<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n")


def base_hash(folder):
    if folder == BASE:
        return digest(folder/"model.safetensors")
    from fetch_7b import FILES
    hashes = {}
    for name, (_, expected) in sorted(FILES.items()):
        if name in ("README.md", "LICENSE", "configuration.json"):
            continue
        actual = digest(folder/name)
        if actual != expected:
            raise ValueError("Wrong 7B base file: " + name)
        if name.startswith("model"):
            hashes[name] = actual
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def load_base(folder=BASE):
    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(folder, local_files_only=True,
        use_safetensors=True, low_cpu_mem_usage=True,
        torch_dtype=torch.bfloat16, attn_implementation="sdpa").to("cuda")
    model.config.use_cache = False
    return model, tokenizer


def records(split, data=DATA):
    with (data / f"{split}.jsonl").open(encoding="utf8") as f:
        return [json.loads(s) for s in f]


def sample(rows, count, seed, weights=WEIGHTS):
    """Draw source, task, work and then window. Cycle through alternatives without replacement."""
    rng = random.Random(seed)
    pool = defaultdict(lambda:defaultdict(lambda:defaultdict(list)))
    for r in rows:
        # Each ComMU MIDI ID is a short piece. Family is a stricter split block.
        group = r.get("work") or (r["id"].split("/")[0] if r["source"] == "commu" else r["family"])
        pool[r["source"]][r["task"]][group].append(r)
    def draw(values):
        saved = list(values)
        while True:
            rng.shuffle(saved)
            yield from saved
    if not weights or sum(weights.values())!=100 or any(type(w)!=int or w<=0 for w in weights.values()):
        raise ValueError("Expected positive source percentages summing to 100")
    sources = [key for key in weights for _ in range(weights[key])]
    tasks, groups, items = {}, {}, {}
    for s in weights:
        tasks[s] = draw(pool[s])
        if not pool[s]:
            raise ValueError(f"No training rows for {s}")
        for t, by_piece in pool[s].items():
            groups[s,t] = draw(by_piece)
            for g, examples in by_piece.items():
                items[s,t,g] = draw(examples)
    output = []
    for _ in range(math.ceil(count / len(sources))):
        rng.shuffle(sources)
        for s in sources:
            t = next(tasks[s])
            g = next(groups[s,t])
            output.append(next(items[s,t,g]))
    return output[:count]


def evaluation_set(rows, seed):
    out = []
    rng = random.Random(seed)
    for source, limit in (("commu",48), ("tanner",16), ("original",12), ("POP909",8), ("Groove",8),
                          ("commu_more",24), ("maestro",12), ("game",12),
                          ("orchestra",48)):
        subset = [r for r in rows if r["source"] == source]
        rng.shuffle(subset)
        out.extend(subset[:limit])
    return out


def encode(tokenizer, rows):
    result = []
    for pos in range(0, len(rows), 256):
        block = rows[pos:pos+256]
        x = tokenizer([prefix(r["prompt"]) for r in block], add_special_tokens=False)["input_ids"]
        y = tokenizer([r["answer"]+"<|im_end|>" for r in block], add_special_tokens=False)["input_ids"]
        for a,b,r in zip(x,y,block):
            assert b[-1] == tokenizer.eos_token_id and len(a)+len(b) <= 1536
            result.append((a+b, len(a), r["source"], r["id"]))
    return result


def forward(model, batch, pad):
    # Only materialize the 152k-way vocabulary on supervised positions.
    longest = (max(len(x[0]) for x in batch)+7)//8*8
    inputs, labels = [], []
    for ids, begin, _, _ in batch:
        padding = longest-len(ids)
        inputs.append(ids + [pad]*padding)
        labels.append([-100]*(begin-1) + ids[begin:] + [-100]*(padding+1))
    x = torch.tensor(inputs, device="cuda")
    y = torch.tensor(labels, device="cuda")
    # Right padding is never visible from a supervised position under causal SDPA.
    base = model.get_base_model()
    hidden = base.model(input_ids=x, use_cache=False, return_dict=True).last_hidden_state
    chosen = y != -100
    logits = base.lm_head(hidden[chosen])
    loss = F.cross_entropy(logits.float(), y[chosen])
    return loss, logits.shape[0]


@torch.inference_mode()
def evaluate(model, valid, pad):
    model.eval()
    scores = {}
    for s in sorted(set(x[2] for x in valid)):
        subset = sorted([x for x in valid if x[2]==s],key=lambda x:len(x[0]))
        total, tokens = 0,0
        for i in range(0,len(subset),4):
            loss,n = forward(model, subset[i:i+4], pad)
            tokens += n
            total += loss.item()*n
        scores[s] = dict(nll=round(total/tokens,6), tokens=tokens, examples=len(subset))
    model.train()
    return scores


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(path)


def restore_adapter(base, checkpoint, trainable):
    """Keep float32 adapter precision on a BF16 backbone with PEFT 0.10."""
    from peft import set_peft_model_state_dict
    from safetensors.torch import load_file
    file = checkpoint / "adapter_model.safetensors"
    if digest(file) != json.loads((checkpoint/"verified.json").read_text())["sha256"]:
        raise ValueError("Adapter checksum mismatch")
    model = PeftModel.from_pretrained(base,checkpoint,is_trainable=trainable)
    for name, p in model.named_parameters():
        if "lora_" in name:
            p.data = p.data.float()
    weights = load_file(str(file))
    missing = set_peft_model_state_dict(model,weights)
    if missing.unexpected_keys or any("lora_" in k for k in missing.missing_keys):
        raise ValueError("Adapter keys do not match base model")
    return model


def run():
    p = argparse.ArgumentParser()
    p.add_argument("--large", action="store_true", help="Train a fresh 7B rank-8 adapter")
    p.add_argument("--steps",type=int,default=1000)
    p.add_argument("--batch",type=int,default=6)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--lr",type=float,default=0.0002)
    p.add_argument("--every",type=int,default=100)
    p.add_argument("--run",type=Path,default=RUN)
    p.add_argument("--resume",type=Path)
    p.add_argument("--parent",type=Path,help="Initialize a new dataset stage from a verified adapter")
    p.add_argument("--data",type=Path,default=DATA)
    args = p.parse_args()
    out = args.run
    out.mkdir(exist_ok=True,parents=True)
    if (out/"config.json").exists() and not args.resume:
        raise ValueError("Existing run. Select --resume <checkpoint> or another --run")
    torch.manual_seed(args.seed)
    torch.set_num_threads(4)
    torch.backends.cuda.matmul.allow_tf32 = True
    if not torch.cuda.is_bf16_supported():
        raise RuntimeError("Use a BF16-capable CUDA GPU")
    print("Loading", torch.cuda.get_device_name(), flush=True)
    folder = LARGE if args.large else BASE
    rank = 8 if args.large else 16
    model_hash = base_hash(folder)
    base, tok = load_base(folder)
    if args.resume or args.parent:
        model = restore_adapter(base,args.resume or args.parent,True)
    else:
        model = get_peft_model(base,LoraConfig(task_type="CAUSAL_LM",r=rank,lora_alpha=2*rank,
                                              target_modules=MODULES,lora_dropout=0.0,bias="none"))
    if args.large:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant":False})
    for name, param in model.named_parameters():
        if param.requires_grad:
            assert "lora_" in name
            param.data = param.data.float()
    model.print_trainable_parameters()
    params = [p for p in model.parameters() if p.requires_grad]
    optim = torch.optim.AdamW(params,lr=args.lr,betas=(.9,.95),weight_decay=.01,fused=True)
    data = args.data
    manifest = json.loads((data/"manifest.json").read_text(encoding="utf8"))
    weights = manifest.get("weights",WEIGHTS)
    if args.large and weights != {"orchestra":100}:
        raise ValueError("Use the 10-19 sounding track corpus from orchestral.py")
    for split,h in manifest["partitions"].items():
        if digest(data/f"{split}.jsonl") != h:
            raise ValueError(f"Wrong data digest: {split}")
    cfg = dict(seed=args.seed, batch=args.batch, steps=args.steps, lr=args.lr, modules=MODULES,
               rank=rank, alpha=2*rank, dropout=0, source_percent=weights, trainable=sum(p.numel() for p in params),
               optimizer="AdamW-fused", base="Qwen/"+folder.name,
               model_sha256=model_hash, tokenizer=digest(folder/"tokenizer.json"),
               manifest=digest(data/"manifest.json"), rules=digest(Path("datasets/rules.json")),
               script=digest(Path(__file__)), torch=torch.__version__, transformers=transformers.__version__,
               peft=peft.__version__, feedback_rounds=0, precision="bf16 + fp32 adapter")
    if args.large:
        cfg.update(ppq=480, sounding_tracks=[10,19])
    offset = 0
    if args.parent:
        info = json.loads((args.parent/"verified.json").read_text())
        previous = json.loads((args.parent.parent/"config.json").read_text())
        for key in ("model_sha256","tokenizer","modules","rank","alpha","trainable"):
            if cfg[key] != previous[key]:
                raise ValueError("Incompatible parent: "+key)
        offset = info["step"]
        cfg.update(parent_sha256=info["sha256"], parent_step=offset, optimizer_restart=True)
    if args.resume:
        if json.loads((out/"config.json").read_text(encoding="utf8"))!=cfg:
            raise ValueError("Resume configuration mismatch")
    else:
        write(out/"config.json",cfg)
    rows, held = records("train", data), records("validation", data)
    if args.large:
        if not held or {r["family"] for r in rows} & {r["family"] for r in held}:
            raise ValueError("Missing or overlapping held-out works")
        for row in rows + held:
            q = json.loads(row["prompt"])
            if q.get("ppq") != 480 or not 10 <= len(q["tracks"]) <= 19:
                raise ValueError("Expected native 480 PPQ multi-track data")
    selected = sample(rows, args.steps*args.batch, args.seed, weights)
    valid = encode(tok,evaluation_set(held,args.seed))
    train = encode(tok,selected)
    # Length buckets in small randomized blocks. No truncation, no cross-example packing.
    batches = []
    rng = random.Random(args.seed)
    block = 24*args.batch
    for start in range(0,len(train),block):
        seq = sorted(train[start:start+block],key=lambda r:len(r[0]))
        sliced = [seq[i:i+args.batch] for i in range(0,len(seq),args.batch)]
        rng.shuffle(sliced)
        batches.extend(sliced)
    write(out/"samples.json",dict(validation=[r[3] for r in valid],
                                   batches=[[r[3] for r in b] for b in batches]))
    def log(**fields):
        fields["step"] += offset
        fields["local_time"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        s = json.dumps(fields)
        with (out/"metrics.jsonl").open("a",encoding="utf8") as f:
            f.write(s+"\n")
        print(s,flush=True)
    first = 0
    if args.resume:
        state = torch.load(args.resume/"state.pt",map_location="cpu",weights_only=True)
        optim.load_state_dict(state["optim"])
        first = state["step"]
        torch.set_rng_state(state["cpu"])
        torch.cuda.set_rng_state(state["gpu"])
        log(step=first,resumed=True)
    else:
        log(step=0,validation=evaluate(model,valid,tok.pad_token_id))
    model.train()
    warmup = max(1,min(40,args.steps//10))
    tick = time.monotonic()
    sum_loss, count = 0,0
    for idx in range(first,args.steps):
        batch = batches[idx]
        step = idx+1
        factor = min(step/warmup, .55+.45*math.cos(math.pi*max(0,step-warmup)/max(1,args.steps-warmup)))
        optim.param_groups[0]["lr"] = args.lr * factor
        optim.zero_grad(set_to_none=True)
        # Dense polyphonic windows have more supervised tokens than the lead.
        # Split oversized batches without changing the per-token objective.
        width = max(len(row[0]) for row in batch)
        micro = max(1, 3200 // width) if args.large else len(batch)
        n = sum(len(row[0])-row[1] for row in batch)
        batch_loss = 0
        for j in range(0, len(batch), micro):
            loss, size = forward(model,batch[j:j+micro],tok.pad_token_id)
            (loss * (size / n)).backward()
            batch_loss += loss.item()*size
        grad = torch.nn.utils.clip_grad_norm_(params,1.0,error_if_nonfinite=True)
        optim.step()
        sum_loss += batch_loss
        count += n
        if step in (1,5) or step%10==0 or step==args.steps:
            log(step=step, train_nll=round(sum_loss/count,5), lr=round(args.lr*factor,8),
                grad=round(grad.item(),4), supervised_tokens=count, seconds=round(time.monotonic()-tick,2),
                peak_GiB=round(torch.cuda.max_memory_allocated()/2**30,2))
            sum_loss,count,tick=0,0,time.monotonic()
        if step==25 or step%args.every==0 or step==args.steps:
            dest = out / f"step-{step+offset:05d}"
            dest.mkdir(exist_ok=False)
            model.save_pretrained(dest, safe_serialization=True, save_embedding_layers=False)
            torch.save(dict(optim=optim.state_dict(),step=step,cpu=torch.get_rng_state(),
                            gpu=torch.cuda.get_rng_state()),dest/"state.pt")
            metadata = dict(step=step, sha256=digest(dest/"adapter_model.safetensors"),
                            validation=evaluate(model,valid,tok.pad_token_id))
            write(dest/"verified.json",dict(metadata,step=step+offset))
            write(out/"latest.json",dict(metadata,step=step+offset))
            log(**metadata)
            tick=time.monotonic()
    log(step=args.steps, finished=True, samples=Counter(x[2] for batch in batches for x in batch))


if __name__ == "__main__":
    run()
