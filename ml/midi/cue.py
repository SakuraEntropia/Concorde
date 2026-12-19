"""An original two-phrase brief. Melody, timing, note lengths and dynamics use
constrained model sampling. The brief and allowed sets are not model outputs.
"""
import json
from pathlib import Path
import sys
import torch
from transformers import LogitsProcessor, LogitsProcessorList
import preview

# Chords and instrument entrances are specified by the caller, before generation.
HARMONY = [("Am", "Fmaj7", "C", "G"), ("Dm", "F", "E7", "Am")]
PCS = {"Am":(9,0,4), "Fmaj7":(5,9,0,4), "C":(0,4,7), "G":(7,11,2),
       "Dm":(2,5,9), "F":(5,9,0), "E7":(4,8,11,2)}
BPM = 82
ROLES = {
    3: ("main_melody","flute",65,81,62,94),
    0: ("accompaniment","acoustic_piano",48,67,39,69),
    1: ("bass","string_cello",36,50,49,76)
}


def pack(x):
    return json.dumps(x,separators=(",",":"))


def prompt(role, chords):
    kind,inst,*_ = ROLES[role]
    harmony = ",".join(f"{i*48}:{ch}" for i,ch in enumerate(chords))
    return pack({"task":"score","bpm":BPM,"ticks":192,"from":0,"write":[role],"notes":[],
                 "style":f"cinematic|{kind}|{inst}|aminor|{harmony}"})


class Line:
    """Token grammar over the frozen Qwen tokenizer. Every complete line spans four bars."""
    def __init__(self,tok,role,chords):
        self.role, self.chords = role, chords
        self.notes = []
        self.row = []
        self.fixed = tok.encode('{"op":"add","notes":[[',add_special_tokens=False)
        self.comma,self.more,self.last,self.close = [tok.convert_tokens_to_ids(t)
                                                    for t in (",", "],[", "]]", "}")]
        self.digits = {tok.convert_tokens_to_ids(str(i)):str(i) for i in range(10)}
        self.eos = tok.eos_token_id
        self.current = ""
        self.done = False
        self.allowed = None

    def options(self):
        col = len(self.row)
        _,_,low,high,vmin,vmax = ROLES[self.role]
        bass, lead = self.role==1,self.role==3
        if col==0:
            return [self.role]
        if col==1:
            if not self.notes:
                return [0,6,12] if lead else [0]
            last = self.notes[-1]
            at = last[1]+last[3]
            return [at,at+6] if lead and at%48 not in (0,42) else [at]
        at = self.row[1]
        chord = self.chords[at//48]
        if col==2:
            tones = PCS[chord]
            if bass and at%48==0:
                tones = tones[:1]
            elif lead and at%12:
                tones = (0,2,4,5,7,9,11) if chord!="E7" else (8,11,2,4,5)
            if lead and at>=168 and self.chords==HARMONY[-1]:
                tones = (9,0,4)
            values = [n for n in range(low,high+1) if n%12 in tones]
            if self.notes:
                prev = self.notes[-1][2]
                close = [n for n in values if abs(n-prev)<=(7 if lead else 12)]
                values = close or values
                if len(values)>1 and (not bass or len(self.notes)>1):
                    if not lead or len(self.notes)>1 and self.notes[-2][2]==prev:
                        values = [n for n in values if n!=prev]
            return values
        if col==3:
            tail = 48-at%48
            if bass:
                values = [24,36,48]
            elif lead:
                values = [6,12,18,24,30,36,48]
            else:
                values = [6,12,18,24]
            if at>=168 and self.chords==HARMONY[-1] and lead:
                return [tail]
            return sorted({min(n,tail) for n in values})
        return range(vmin,vmax+1)

    def next_ids(self):
        if self.fixed:
            return [self.fixed[0]]
        if self.done:
            return [self.eos]
        if self.allowed is None:
            self.allowed = [str(x) for x in self.options()]
        ids = [k for k,v in self.digits.items()
               if any(x.startswith(self.current+v) for x in self.allowed)]
        if self.current in self.allowed:
            if len(self.row)<4:
                ids.append(self.comma)
            else:
                ids.append(self.last if self.row[1]+self.row[3]==192 else self.more)
        if not ids:
            raise ValueError("empty token set")
        return ids

    def accept(self,token):
        if self.fixed:
            if token!=self.fixed.pop(0):
                raise ValueError("syntax")
        elif self.done:
            return
        elif token in self.digits:
            self.current += self.digits[token]
        else:
            self.row.append(int(self.current))
            self.current = ""
            self.allowed = None
            if len(self.row)==5:
                self.notes.append(self.row)
                self.row=[]
                if token==self.last:
                    self.fixed=[self.close]
                    self.done=True


class Mask(LogitsProcessor):
    def __init__(self,lines):
        self.lines = lines
        self.started = False

    def __call__(self,input_ids,scores):
        if self.started:
            for line,last in zip(self.lines,input_ids[:,-1].tolist()):
                line.accept(last)
        self.started=True
        # A single index operation, even when some of the rows are finished.
        indexes=[(i,k) for i,line in enumerate(self.lines) for k in line.next_ids()]
        a,b = torch.tensor(indexes,device=scores.device).T
        selected = scores[a,b]
        scores.fill_(-float("inf"))
        scores[a,b] = selected
        return scores


def save_cue(drafts,out):
    # Independent checks for each write scope, then check the aggregate once more.
    combined = []
    for draft in drafts:
        notes = preview.validate(draft["prompt"],draft["answer"])
        for r,t,p,d,v in notes:
            combined.append([r,t+192*draft["phrase"],p,d,v])
    combined.sort(key=lambda x:(x[1],x[0],x[2]))
    request = pack({"task":"score","bpm":BPM,"ticks":384,"from":0,"write":[3],
                    "notes":[n for n in combined if n[0]!=3],"style":"cinematic|main_melody|flute"})
    answer = pack(dict(op="add",notes=[n for n in combined if n[0]==3]))
    report = preview.export_midi(request,answer,out/"After-Rain.mid",instruments={1:42})
    if not report["desktop"]:
        raise ValueError("MIDI failed native reimport")
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"apps"/"desktop"))
    try:
        import midi_import, mixing, projects
        from render import render
        project = midi_import.read(out/"After-Rain.mid")
        doc = project["score"]
        doc["genre"] = "配乐"
        doc["harmony"] = ["A:min","F:maj7","C:maj","G:maj","D:min","F:maj","E:7","A:min"]
        doc["sections"] = [
            dict(name="雨声渐远",role="主题",theme="A",startQN=0,endQN=16,energy=44),
            dict(name="天光",role="回应",theme="B",startQN=16,endQN=32,energy=58)]
        doc["mix"] = dict(mixing.BASE,upper=[-2,.18,.1],keys=[-2,-.22,.1],bass=[-3,0,.05])
        projects.save(out/"After-Rain.concorde",project)
        assert projects.read(out/"After-Rain.concorde")==project
        render(out/"After-Rain.mid",out/"After-Rain.wav")
    finally:
        sys.path.pop(0)
    return report


def create(model,tok,generate,path,out,seed):
    conditions = [(i,r,h) for i,h in enumerate(HARMONY) for r in ROLES]
    lines = [Line(tok,r,h) for _,r,h in conditions]
    prompts = [prompt(r,h) for _,r,h in conditions]
    answers = generate(model,tok,prompts,limit=630,sampling=True,
                       processor=LogitsProcessorList([Mask(lines)]))
    drafts = [dict(phrase=i,prompt=p,answer=a) for (i,_,_),p,a in zip(conditions,prompts,answers)]
    meta = dict(checkpoint=path.name,seed=seed,mode="constrained",drafts=drafts)
    log = out/"After-Rain.json"
    log.write_text(json.dumps(meta,indent=2),encoding="utf8")
    meta["check"] = save_cue(drafts,out)
    log.write_text(json.dumps(meta,indent=2),encoding="utf8")
    print("Wrote",out,"notes",meta["check"]["notes"],flush=True)
