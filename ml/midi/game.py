"""Use original level music from Freedoom 0.13.0 as a multitrack infilling source."""
from collections import Counter
import random
import re
import subprocess

import tanner
from prepare import EXTRA, make, sha

ROOT = EXTRA/"freedoom"
REV = "cfb8644b1a8dc7d7d2177e6a892ccaa2922bdaae"
# Explicitly exclude remixes, secondary adaptations, and non-level pieces.
EXCLUDE = set("e1m5 e1m6 e1m9 map06 map11 map12 map19 map21 map24 map26 dm19 dm20".split())


def verify(root=ROOT):
    rev = subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    if rev!=REV or subprocess.check_output(["git","-C",str(root),"status","--porcelain","--","musics"]):
        raise ValueError("Expected unmodified Freedoom v0.13.0 music")
    return {p.name:sha(p) for p in sorted((root/"musics").glob("*.mid"))}


def rows(root=ROOT):
    seen = set()
    for path in sorted((root/"musics").glob("d_*.mid")):
        name = path.stem[2:]
        if not re.fullmatch(r"e[1-4]m[1-9]|(?:dm|map)\d\d",name) or name in EXCLUDE:
            continue
        digest = sha(path)
        if digest in seen:
            continue
        seen.add(digest)
        try:
            ppq,length,tempos,raw = tanner._score(path)
        except ValueError:
            continue
        family = f"freedoom/{name}"
        split = "validation" if int(digest,16)%9==0 else "train"
        rng = random.Random(family)
        counts = Counter()
        # Separate two-bar windows, allowing several different target roles per window.
        offsets = list(range(0,length-8*ppq+1,8*ppq))
        rng.shuffle(offsets)
        for at in offsets:
            bpm = tempos[max(t for t in tempos if t<=at)]
            if any(at<t<at+8*ppq and tempo!=bpm for t,tempo in tempos.items()):
                continue
            parts = {}
            for (role,_),events in sorted(raw.items()):
                notes = tanner._window(role,events,at,ppq)
                if 2<=len(notes)<=40 and len(notes)>len(parts.get(role,())):
                    parts[role] = notes
            options = list(tanner._candidates(parts))
            rng.shuffle(options)
            options.sort(key=lambda x:(counts[x[0]], -len({v[0] for v in x[1]})))
            written = set()
            for role,ctx,target in options:
                if role in written or len(ctx)+len(target)>50:
                    continue
                if len(target)>24 or role==2 and counts[role]>=10:
                    continue
                if all(x[0]==2 for x in ctx):
                    continue
                uid = f"{family}/bar{at//(4*ppq)}-r{role}"
                yield make("game",uid,family,split,"score",bpm,96,0,[role],ctx,target,"game|ensemble")
                written.add(role)
                counts[role]+=1
                if len(written)==2 or sum(counts.values())>=75:
                    break
            if sum(counts.values())>=75:
                break


if __name__=="__main__":
    verify()
    data = list(rows())
    print(Counter(r["split"] for r in data))
    print(Counter(split for split,work in {(r["split"],r["family"]) for r in data}))
