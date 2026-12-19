"""Compare first drafts, or audition a new condition with a local adapter."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random

from train import (BASE, LARGE, base_hash, DATA, digest, encode, evaluate, load_base,
                   prefix, records, restore_adapter, torch, write)
from transformers import GenerationConfig
import preview

PUBLISHED = Path("ml/models/concorde-midi-v2")


def best(run):
    states = [json.loads(p.read_text()) for p in run.glob("step-*/verified.json")]
    if not states:
        raise ValueError("No verified checkpoints in " + str(run))
    def score(s):
        val = s["validation"]
        return .85 * val["commu"]["nll"] + .15 * val["tanner"]["nll"]
    s = min(states, key=score)
    return run / ("step-%05d" % s["step"])


def load(path):
    meta = json.loads((path/"verified.json").read_text())
    if digest(path/"adapter_model.safetensors") != meta["sha256"]:
        raise ValueError("adapter checksum")
    config = path/"training.json" if (path/"training.json").is_file() else path.parent/"config.json"
    cfg = json.loads(config.read_text(encoding="utf8"))
    folder = LARGE if cfg["base"] == "Qwen/"+LARGE.name else BASE
    if base_hash(folder) != cfg["model_sha256"] or digest(folder/"tokenizer.json") != cfg["tokenizer"]:
        raise ValueError("base/tokenizer checksum")
    base,tok = load_base(folder)
    tok.padding_side = "left"
    return restore_adapter(base,path,False).eval(), tok


@torch.inference_mode()
def generate(model,tok,prompts,limit=384,sampling=False,processor=None):
    inputs = tok([prefix(p) for p in prompts],return_tensors="pt",padding=True,
                 add_special_tokens=False).to("cuda")
    config = GenerationConfig(max_new_tokens=limit,do_sample=sampling,use_cache=True,
        pad_token_id=tok.pad_token_id, eos_token_id=tok.eos_token_id,
        **(dict(temperature=.88,top_p=.96) if sampling else {}))
    ids = model.generate(**inputs,generation_config=config,logits_processor=processor)
    return tok.batch_decode(ids[:,inputs.input_ids.size(1):],skip_special_tokens=True,
                            clean_up_tokenization_spaces=False)


def verdict(prompt,answer):
    try:
        preview.validate(prompt,answer)
        return "pass"
    except json.JSONDecodeError:
        return "json"
    except ValueError as e:
        return str(e)


def strict_scores():
    """Disallow exact prompt repeats, familiar progressions and shared long fragments."""
    def chunks(r):
        notes = json.loads(r["answer"])["notes"]
        for i in range(len(notes)-9):
            _,at,root,*_ = notes[i]
            yield tuple((s-at,p-root if k!=2 else p,d,k==2) for k,s,p,d,v in notes[i:i+10])
    def harmony(r):
        return json.loads(r["prompt"])["style"].split("|")[-1]
    train = [r for r in records("train") if r["task"]=="score"]
    known = {r["prompt"] for r in train}
    common = {harmony(r) for r in train if r["source"]=="commu"}
    fragments = {x for r in train for x in chunks(r)}
    rows = []
    for r in records("validation"):
        if r["task"]!="score" or r["prompt"] in known:
            continue
        if r["source"]=="commu" and harmony(r) in common:
            continue
        if any(x in fragments for x in chunks(r)):
            continue
        rows.append(r)
    return rows


def audit(model,tok,path,dest):
    # No compiler corrections. Rescore a more conservative validation subset.
    manifest = json.loads((DATA/"manifest.json").read_text())
    assert digest(DATA/"validation.jsonl")==manifest["partitions"]["validation"]
    rows = strict_scores()
    valid = encode(tok,rows)
    rng = random.Random(321)
    subset = []
    for src, count in (("commu",16),("tanner",8)):
        subset.extend(rng.sample([r for r in rows if r["source"]==src],count))
    result = dict(checkpoint=path.name, budget=1, cap=384, seed=321, repairs=0,
                  validation_ids=[r["id"] for r in rows])
    def evaluate_one(label):
        entry = dict(validation=evaluate(model,valid,tok.pad_token_id), raw=[])
        model.eval()
        for i in range(0,len(subset),12):
            batch = subset[i:i+12]
            answers = generate(model,tok,[r["prompt"] for r in batch])
            for r,answer in zip(batch,answers):
                entry["raw"].append(dict(id=r["id"],source=r["source"],prompt=r["prompt"],
                    output=answer, verdict=verdict(r["prompt"],answer)))
        entry["verdicts"] = dict(Counter(r["verdict"] for r in entry["raw"]))
        print(label, entry["validation"],entry["verdicts"],flush=True)
        result[label] = entry
        write(dest,result)
    with model.disable_adapter():
        evaluate_one("base")
    evaluate_one("lora")


def main():
    parser = argparse.ArgumentParser()
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--run",type=Path)
    selection.add_argument("--checkpoint",type=Path)
    parser.add_argument("--audit",action="store_true")
    parser.add_argument("--demo",action="store_true")
    parser.add_argument("--prompt",type=Path)
    parser.add_argument("--json-only",action="store_true",help="Save raw drafts without a 4/4 desktop export")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--seed",type=int,default=190)
    args = parser.parse_args()
    if not (args.audit or args.demo or args.prompt):
        parser.error("Specify --audit, --demo and/or --prompt request.json")
    if args.json_only and not args.prompt:
        parser.error("--json-only requires --prompt")
    torch.set_num_threads(4)
    torch.manual_seed(args.seed)
    path = args.checkpoint or (best(args.run) if args.run else PUBLISHED)
    print("Using",path,flush=True)
    model,tok = load(path)
    args.out.mkdir(parents=True,exist_ok=True)
    if args.audit:
        audit(model,tok,path,args.out/"comparison.json")
    if args.demo or args.prompt:
        # PEFT 0.10 can promote merged linear weights to float32 but leave biases BF16.
        model = model.merge_and_unload().to(dtype=torch.bfloat16).eval()
    if args.prompt:
        prompt = json.dumps(json.loads(args.prompt.read_text(encoding="utf-8-sig")),separators=(",",":"))
        outputs = generate(model,tok,[prompt]*4,limit=800,sampling=True)
        attempts = [{"answer":answer,"verdict":verdict(prompt,answer)} for answer in outputs]
        write(args.out/"drafts.json",dict(checkpoint=path.name,prompt=prompt,attempts=attempts))
        accepted = next((x for x in attempts if x["verdict"]=="pass"),None)
        if not accepted:
            raise ValueError("All four drafts failed. No MIDI written.")
        if not args.json_only:
            report = preview.export_midi(prompt,accepted["answer"],args.out/"draft.mid")
            write(args.out/"draft-check.json",report)
    if args.demo:
        from cue import create
        torch.manual_seed(args.seed)
        create(model,tok,generate,path,args.out,args.seed)


if __name__=="__main__":
    main()
