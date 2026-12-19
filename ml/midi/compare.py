"""Compare the published stage with its parent. Local-only prompts and outputs."""
import argparse
from collections import Counter, defaultdict
import gc
import json
from pathlib import Path
import random

from expand import OUT, phrases, harmony
from listen import PUBLISHED, generate, load, verdict
from train import RUN, digest, encode, evaluate, records, torch, write
from check_drafts import verify


def held_out(folder=OUT):
    manifest = json.loads((folder/"manifest.json").read_text(encoding="utf8"))
    for split,h in manifest["partitions"].items():
        if digest(folder/f"{split}.jsonl") != h:
            raise ValueError("Wrong corpus file: "+split)
    train = records("train",folder)
    known = {r["prompt"] for r in train}
    patterns = {harmony(r) for r in train if r["source"] in {"commu","commu_more"}}
    fragments = {x for r in train for x in phrases(r)}
    keep = defaultdict(list)
    for r in records("validation",folder):
        src = r["source"]
        if src not in {"commu","commu_more","game","tanner","maestro"}:
            continue
        if r["prompt"] in known or any(x in fragments for x in phrases(r)):
            continue
        if src in {"commu","commu_more"} and harmony(r) in patterns:
            continue
        keep[src].append(r)
    # Do not let auxiliary piano dominate runtime. Use at most one row per family there.
    keep["maestro"] = list({r["family"]:r for r in keep["maestro"]}.values())
    return keep


def draw(held):
    rng = random.Random(321)
    subset = []
    for name,n in (("commu",16),("tanner",8),("game",8)):
        subset += rng.sample(held[name],n)
    return subset


def run_one(path,held,subset,cap):
    model,tok = load(path)
    print("Loaded",path,flush=True)
    valid = encode(tok,[r for rows in held.values() for r in rows])
    scores = evaluate(model,valid,tok.pad_token_id)
    print("Validation",scores,flush=True)
    # Both adapters follow the same merge and greedy decoding path.
    merged = model.merge_and_unload().to(dtype=torch.bfloat16).eval()
    raw = []
    for i in range(0,len(subset),8):
        batch = subset[i:i+8]
        outputs = generate(merged,tok,[r["prompt"] for r in batch],limit=cap)
        for r,a in zip(batch,outputs):
            raw.append(dict(id=r["id"],source=r["source"],prompt=r["prompt"],output=a,
                            verdict=verdict(r["prompt"],a)))
    print("First drafts",Counter(r["verdict"] for r in raw),flush=True)
    return dict(sha256=digest(path/"adapter_model.safetensors"),validation=scores,raw=raw)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--parent",type=Path,default=RUN/"step-01000")
    p.add_argument("--checkpoint",type=Path,default=PUBLISHED)
    p.add_argument("--out",type=Path,required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(4)
    held = held_out()
    subset = draw(held)
    cfg = json.loads((args.checkpoint/"training.json").read_text())
    if cfg["parent_sha256"] != digest(args.parent/"adapter_model.safetensors"):
        raise ValueError("Unexpected parent adapter")
    if cfg["manifest"] != digest(OUT/"manifest.json"):
        raise ValueError("Training manifest mismatch")
    result = dict(budget=1,cap=384,seed=321,repairs=0,
                  validation_ids=[r["id"] for rows in held.values() for r in rows])
    for label,path in [("base",args.parent),("lora",args.checkpoint)]:
        result[label] = run_one(path,held,subset,result["cap"])
        write(args.out/"comparison.json",result)
        gc.collect()
        torch.cuda.empty_cache()
    verify(args.out)
    checks = json.loads((args.out/"roundtrip.json").read_text(encoding="utf8"))
    public = {k:result[k] for k in ("budget","cap","seed","repairs")}
    for label,name in (("base","parent"),("lora","continued")):
        summary = {}
        entry = result[label]
        valid = {r["id"]:r["desktop"] for r in checks[label]}
        for source in ("commu","tanner","game"):
            rows = [r for r in entry["raw"] if r["source"]==source]
            summary[source] = dict(n=len(rows),schema=sum(r["verdict"]=="pass" for r in rows),
                                   native=sum(valid[r["id"]] for r in rows))
        public[name] = dict(sha256=entry["sha256"],validation=entry["validation"],drafts=summary)
    write(args.out/"metrics.json",public)
    print(json.dumps(public,indent=2))


if __name__=="__main__":
    main()
