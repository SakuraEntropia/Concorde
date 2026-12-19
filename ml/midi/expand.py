"""Append new sources without moving any old work across splits.

Run prepare.py once before this stage. The two manifests are kept separately.
"""
from collections import Counter, defaultdict
import json
import re

import commu_more
import game
import piano
from prepare import DATA, LOCAL, pack, sha, signature
from preview import validate

OUT = LOCAL/"score-data-v2"
WEIGHTS = {"commu_more":37,"commu":25,"game":12,"tanner":6,"maestro":8,
           "original":6,"POP909":3,"Groove":2,"BabySlakh":1}


def phrases(r):
    if r["source"]=="original":
        return
    notes = json.loads(r["answer"])["notes"]
    for i in range(len(notes)-9):
        _,at,root,*_ = notes[i]
        yield tuple((s-at,p-root if k!=2 else p,d,k==2) for k,s,p,d,v in notes[i:i+10])


def harmony(r):
    return json.loads(r["prompt"])["style"].split("|")[-1]


def load_v1():
    m = json.loads((DATA/"manifest.json").read_text(encoding="utf8"))
    for split,h in m["partitions"].items():
        path = DATA/(split+".jsonl")
        if sha(path)!=h:
            raise ValueError(split)
        with path.open(encoding="utf8") as f:
            yield from map(json.loads,f)


def mix(old, extra):
    # Prioritize the existing split. New validation examples have priority over
    # matching new train examples. Exclude unseen variants of old held-out phrases.
    seen,ids,progressions = set(),set(),set()
    owners = defaultdict(set)
    held = set()
    rejected = Counter()
    output = {"train":[],"validation":[]}
    def keep(row,one,pair):
        split = row["split"]
        if row["id"] in ids:
            raise ValueError("Repeated window ID: "+row["id"])
        ids.add(row["id"])
        seen.add(pair)
        owners[one].add(split)
        owners[row["family"]].add(split)
        if split=="validation":
            held.update(phrases(row))
            if row["source"]=="commu":
                progressions.add(harmony(row))
        output[split].append(row)
    for row in old:
        keep(row,*signature(row))
    # Only the extra rows are filtered. Raw targets of the first stage stay frozen.
    for row in sorted(extra, key=lambda r:r["split"]=="train"):
        validate(row["prompt"],row["answer"])
        split,src = row["split"],row["source"]
        one,pair = signature(row)
        if any(owners[key]-{split} for key in (row["family"],one)):
            rejected["split_collision"]+=1
            continue
        if pair in seen:
            rejected["repeat"]+=1
            continue
        if split=="train" and any(p in held for p in phrases(row)):
            rejected["held_fragment"]+=1
            continue
        if src=="commu_more":
            row["work"]=row["id"].split("/")[0]
            if split=="train" and harmony(row) in progressions:
                rejected["held_chords"]+=1
                continue
        keep(row,one,pair)
    if any(len(parts)>1 for parts in owners.values()):
        raise ValueError("cross-partition group")
    return output,rejected


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    manifest = {"parent":sha(DATA/"manifest.json"), "weights":WEIGHTS,
                "files":{"freedoom":game.verify(),"maestro_jsb":piano.PIECES_SHA256},
                "partitions":{}, "counts":{}, "meters":{}, "works":{}}
    old = list(load_v1())
    extra = []
    for name,module in (("freedoom",game),("commu_more",commu_more),("maestro",piano)):
        data = list(module.rows())
        print(name,Counter(r["split"] for r in data),flush=True)
        extra.extend(data)
    mixed,manifest["rejected"] = mix(old,extra)
    for split,rows in mixed.items():
        counts=Counter(r["source"] for r in rows)
        if not set(counts)>=set(WEIGHTS)-{"BabySlakh"}:
            raise ValueError("missing source")
        path = OUT/f"{split}.jsonl"
        with path.open("w",encoding="utf8",newline="\n") as out:
            for r in rows:
                out.write(pack(r)+"\n")
        manifest["counts"][split]=counts
        meters=Counter()
        works=defaultdict(set)
        for r in rows:
            if r["source"]=="commu_more":
                meter = re.search(r"meter=([0-9/]+)",r["prompt"])
                meters[meter.group(1) if meter else "4/4"]+=1
            if r["source"] in ("game","maestro","commu_more"):
                works[r["source"]].add(r["id"].rsplit("/",1)[0])
        manifest["meters"][split]=meters
        manifest["works"][split]={s:len(files) for s,files in works.items()}
        manifest["partitions"][split]=sha(path)
        print(split,len(rows),counts,meters,manifest["works"][split])
    print(manifest["rejected"])
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
