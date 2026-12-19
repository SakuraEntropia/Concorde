"""Translate desktop scopes into precise MIDI score tasks.

Only this side of the pipe holds project IDs, permissions and the original score.
The worker chooses notes within a finite vocabulary or compares complete edits.
"""
from copy import deepcopy
import json
import math
import re

import arrangement
from assistant_engine import Edit
import deepseek
from edit_contract import TrackIssue
import local_midi
import midi_selection
import phrase_plan
from performance import PPQ
from session import ROLES, RequestIssue, review


CHANNEL = dict(upper=3, lower=4, keys=0, bass=1, pluck=5, drums=2)
PART = dict(upper="main_melody|flute", lower="sub_melody|string_viola",
            keys="accompaniment|acoustic_piano", bass="bass|string_cello",
            pluck="accompaniment|harp", drums="rhythm|timpani")


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def tick(value):
    return round(value * PPQ)


def events(notes, role, start, stop):
    return sorted(([CHANNEL[role], tick(t) - start, p, min(tick(d), stop - tick(t)), v]
                   for _, t, d, p, v, _ in notes if start <= tick(t) < stop),
                  key=lambda n: (n[1], n[2]))


def prompt(doc, role, bpm, start, stop):
    # Keep context from all other parts, even in dense polyphonic passages.
    parts = [events(doc[r], r, start, stop) for r in ROLES if r != role]
    context = sorted([n for i in range(24) for rows in parts for n in rows[i:i+1]][:24],
                     key=lambda n: (n[1], n[0], n[2]))
    changes = []
    bar_length = 4 * PPQ
    for bar in range(start // bar_length, (stop + bar_length - 1) // bar_length):
        label = doc["harmony"][bar]
        if label != "N":
            symbol = label.replace(":maj", "" if label.endswith(":maj") else "maj")
            symbol = symbol.replace(":min", "m").replace(":", "")
            changes.append(f"{max(0, bar * bar_length - start) // (PPQ // 12)}:{symbol}")
    style = "ensemble"
    if changes:
        key = "aminor" if changes[0].startswith("0:Am") else "cmajor"
        style = f"cinematic|{PART[role]}|{key}|" + ",".join(changes)
    return pack({"task": "score", "bpm": bpm, "ticks": stop - start, "from": 0,
                 "write": [CHANNEL[role]], "notes": context, "style": style})


def check(ok):
    if not ok:
        raise RequestIssue("模型响应与乐谱范围不匹配，原稿已保留。")


def active(cancel):
    if cancel.is_set():
        raise RequestIssue("已取消生成。")


def wire(job, model):
    """Only v2 sees a low-resolution copy. Preserve native timestamps even on v2."""
    q = json.loads(job["prompt"])
    if local_midi.is_v3(model):
        # The desk exposes six roles. Do not invent 10 tracks by duplicating them.
        layout = [[i + 1, program] for i, program in enumerate((0, 33, 128, 40, 48, 25))]
        return dict(job, prompt=pack({"task": "score", "bpm": q["bpm"], "ppq": PPQ,
                    "ticks": q["ticks"], "from": 0, "write": q["write"],
                    "tracks": layout, "notes": q["notes"]}))
    check(model == local_midi.MODEL)
    scale = PPQ // 12
    end = q["ticks"] = max(1, round(q["ticks"] / scale))

    def legacy(row):
        r, t, p, d, v = row
        pos = min(end - 1, round(t / scale))
        return [r, pos, p, max(1, round((t+d) / scale) - pos), v]

    q["notes"] = list(map(legacy, q["notes"]))
    batch = dict(prompt=pack(q), choices=[
        pack(dict(op="add", notes=list(map(legacy, json.loads(c)["notes"]))))
        for c in job["choices"]])
    if job.get("slots"):
        batch["slots"] = list(map(legacy, job["slots"]))
    return batch


def infer(client, jobs, cancel, progress, title, *, batch_size=80):
    check(0 < len(jobs) <= 4096)
    answers = []
    for offset in range(0, len(jobs), batch_size):
        active(cancel)
        batch = [wire(job, client.model) for job in jobs[offset:offset+batch_size]]
        if progress is not None:
            label = client.model.split("@")[0]
            progress.put(f"{label} · {title} {offset // batch_size + 1}/{math.ceil(len(jobs)/batch_size)}")
        res = client.call({"jobs": batch}, cancel=cancel, progress=progress)
        active(cancel)
        check(isinstance(res, dict) and res.get("sha256") == local_midi.checksum(client.model))
        for key in ("scores", "generated"):
            check(type(res.get(key)) is list and len(res[key]) == len(batch))
        for job, scores, raw in zip(batch, res["scores"], res["generated"]):
            check(type(scores) is list and len(scores) == len(job["choices"])
                  and all(type(v) in (int, float) and math.isfinite(v) for v in scores))
            rows = []
            if "slots" in job:
                try:
                    data = json.loads(raw)
                except (TypeError, ValueError):
                    raise RequestIssue("本地模型未返回有效音符。") from None
                check(type(data) is dict and set(data) == {"op", "notes"} and data["op"] == "add")
                rows = data["notes"]
                check(type(rows) is list and len(rows) == len(job["slots"]))
                for n, (r, t, ps, d, vs) in zip(rows, job["slots"]):
                    check(type(n) is list and len(n) == 5 and all(type(v) is int for v in n)
                          and n[:2] == [r, t] and n[2] in ps and n[3] == d and n[4] in vs)
            else:
                check(raw is None)
            answers.append((scores, rows))
    return answers


def spans(tracks, start, stop, maximum):
    # Split at attacks, never split a simultaneous chord into separate prompts.
    while start < stop:
        end = min(stop, start + 8 * PPQ)
        for track in tracks:
            attacks = [tick(n[1]) for n in track if start <= tick(n[1]) < end]
            if len(attacks) > maximum:
                end = attacks[maximum]
        check(end > start)
        yield start, end
        start = end


def slot_job(doc, role, bpm, start, stop, notes, pitches):
    slots = []
    for n, allowed in zip(notes, pitches):
        _, t, d, _, v, _ = n
        slots.append([CHANNEL[role], tick(t) - start, sorted(allowed),
                      min(tick(d), stop - tick(t)), [v]])
    return dict(prompt=prompt(doc, role, bpm, start, stop), choices=[], slots=slots)


def variation(doc, edits, role, bpm, client, cancel, progress):
    """Let the model combine permitted pitches, preserving IDs, durations and dynamics."""
    if role in ("keys", "drums"):
        return
    before = doc[role]
    variants = [e.score[role] for e in edits if len(e.score[role]) == len(before)
                and all(x[:3] + x[4:] == y[:3] + y[4:] for x, y in zip(before, e.score[role]))]
    if len(variants) < 3 or not before:
        return
    options = {n[0]: {v[i][3] for v in variants} for i, n in enumerate(before)}
    score = deepcopy(doc)
    changed = [n for n in score[role] if len(options[n[0]]) > 1]
    if not changed:
        return
    jobs, groups = [], []
    for a, b in spans([changed], tick(changed[0][1]), tick(changed[-1][1]+changed[-1][2]), 12):
        rows = [n for n in changed if a <= tick(n[1]) < b]
        if rows:
            jobs.append(slot_job(doc, role, bpm, a, b, rows, [options[n[0]] for n in rows]))
            groups.append(rows)
    for notes, (_, result) in zip(groups, infer(client, jobs, cancel, progress, "推敲乐句")):
        for note, row in zip(notes, result):
            note[3] = row[2]
    if score != doc and all(e.score != score for e in edits):
        alt = Edit(score, role, "按邻近声部调整旋律走向，保留节奏和力度。")
        alt.contract = midi_selection.Selection(deepcopy(doc), role, deepcopy(score[role]))
        edits.append(alt)


def select(client, inputs, cancel, progress):
    doc, role = inputs["doc"], inputs["role"]
    a, b = inputs["span"]
    ids = inputs["block"]
    suggest = inputs["suggest"]
    edits = midi_selection.candidates(doc, inputs["request"], role, (a, b),
                                      None if ids is None else set(ids), inputs["modern"], suggest)
    variation(doc, edits, role, inputs["bpm"], client, cancel, progress)
    # Score the complete target part inside each changed window, including rests.
    # A literal edit (e.g. move the final onset) has exactly one legal outcome.
    tracks = [e.score[role] for e in edits] + [doc[role]]
    jobs = []
    for first, last in spans(tracks, tick(a), tick(b), 24):
        choices = [pack(dict(op="add", notes=events(track, role, first, last))) for track in tracks]
        if len(set(choices)) > 1:
            jobs.append(dict(prompt=prompt(doc, role, inputs["bpm"], first, last), choices=choices))
    results = infer(client, jobs, cancel, progress, "比较局部写法")
    totals = [sum(scores[i] for scores, _ in results) for i in range(len(tracks))]
    for idx in sorted(range(len(edits)), key=lambda i: -totals[i]):
        edit = edits[idx]
        edit.contract.verify(doc, edit.score)
        deepseek.validate(edit.score)
        active(cancel)
        if review(edit.score, inputs["modern"])["verdict"] in ("pass", "advisory"):
            verb = "建议" if suggest else "改稿"
            label = arrangement.LABELS[ROLES.index(role)]
            edit.summary = f"{label}{verb} · {edit.summary}"
            return edit
    raise RequestIssue("没有通过乐谱检查的候选，原稿已保留。")


def anchors(doc):
    """Keep a recalled motif and its source together, including cadence targets."""
    fixed = set()
    for phrase in phrase_plan.inspect(doc):
        if phrase["headRetained"]:
            for t in (phrase["startQN"], phrase["sourceQN"]):
                fixed.update(n[0] for n in doc["upper"] if t <= n[1] < t + 4)
        if phrase["cadenceMet"]:
            fixed.update(n[0] for n in doc["upper"] if phrase["endQN"]-4 <= n[1] < phrase["endQN"])
    return fixed


def pitches(doc, role, note, fixed, literal):
    ident, t, _, pitch, _, _ = note
    if literal or ident in fixed or role in ("drums", "keys") or (role == "bass" and t % 4 == 0):
        return {pitch}
    _, tones = arrangement.CHORDS.get(doc["harmony"][int(t // 4)], (0, (0, 2, 4, 5, 7, 9, 11)))
    low, high = max(36, pitch - 4), min(84, pitch + 4)
    if role in ("upper", "lower"):
        other = "upper" if role == "lower" else "lower"
        for _, at, dur, p, _, _ in doc[other]:
            if at < t + note[2] and t < at + dur:
                if role == "lower":
                    high = min(high, (pitch + p - 1) // 2)
                else:
                    low = max(low, (pitch + p + 2) // 2)
    return {pitch} | {p for p in range(low, high+1) if p % 12 in {v % 12 for v in tones}}


def cue_ranges(scene, first, stop):
    """Return non-overlapping ticks from two beats before to six after each confirmed hit."""
    ranges = []
    for hit in sorted(e["target_tick"] for e in scene.events if e["concept_id"] == "hit_point"):
        a, b = max(first, hit - 2*PPQ), min(stop, hit + 6*PPQ)
        if a >= b:
            continue
        if ranges and a < ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], max(b, ranges[-1][1]))
        else:
            ranges.append((a, b))
    if not ranges:
        raise RequestIssue("卡点乐句需要勾选重音卡片，或改用本地 7B 整曲生成。")
    return ranges


def arrange(client, inputs, intent, cancel, progress, *, contract=None, scene=None):
    doc, control, focus = inputs["doc"], inputs["control"], inputs["role"]
    span = tuple(inputs["span"])
    draft = Edit(*arrangement.arrange(doc, intent, focus, span, inputs["modern"],
                                      control, inputs["genre"], contract=contract))
    score = draft.score
    caps = []
    if scene is not None:
        from music_render import apply_windows
        # Write exact sync points once. They become immutable context for the decoder.
        apply_windows(doc, score, scene, inputs["modern"])
        caps = [event for event in scene.events if event["concept_id"] == "dialogue_underscoring"]
    contract = contract or intent.contract()
    locked = {lock["id"] for lock in doc["locks"]}
    first, stop = span if control else (contract.preserveFirstBars * 4, score["lengthQN"])
    fixed = anchors(score)
    focused = inputs.get("cue_phrases", False)
    ranges = (cue_ranges(scene, tick(first), tick(stop)) if focused
              else [(tick(first), tick(stop))])
    jobs, groups = [], []
    # Use the arranger for form, rhythmic scaffold, instrumentation and hard motifs.
    # Decode all writable voices. Protected notes never appear as decoder slots.
    for role in (("upper",) if focused else arrangement.scope(control, focus)):
        if role == "upper" and contract.keepLead:
            continue
        notes = [n for n in score[role] if n[0] not in locked and not n[5]
                 and not (scene is not None and n[0].startswith("spot:"))
                 and first <= n[1] and n[1] + n[2] <= stop + 1e-9]
        literal = bool({"倒影", "模仿", "逆行", "赋格"} & set(intent.techniques))
        if role == "bass" and "持续低音" in intent.techniques:
            literal = True
        windows = ((a, b, right) for left, right in ranges
                   for a, b in spans([notes], left, right, 12))
        for a, b, right in windows:
            rows = [n for n in notes if a <= tick(n[1]) < b and tick(n[1]+n[2]) <= right]
            if not rows:
                continue
            options = [pitches(score, role, n, fixed, literal) for n in rows]
            job = slot_job(score, role, inputs["bpm"], a, b, rows, options)
            for slot, n in zip(job["slots"], rows):
                maximum = min((e["parameters"]["velocity"] for e in caps
                               if e["track"] in ("all", role)
                               and e["target_tick"] <= tick(n[1]) < e["end_tick"]), default=127)
                slot[4] = sorted({max(1, min(maximum, n[4]+k)) for k in (-6, -3, 0, 3, 6)})
            jobs.append(job)
            groups.append(rows)
    if not jobs:
        raise RequestIssue("没有可供模型写作的音符，请扩大选区或检查锁定范围。")
    result = infer(client, jobs, cancel, progress, "卡点主旋律" if focused else "按声部写谱",
                   batch_size=max(4, math.ceil(len(jobs)/64)) if scene is not None else 80)
    for rows, (_, generated) in zip(groups, result):
        for note, row in zip(rows, generated):
            note[3:5] = [row[2], row[4]]
    active(cancel)
    for role in ROLES:
        for note in doc[role]:
            if note[0] in locked:
                check(note in score[role])
    if not control:
        draft.contract = contract
        try:
            contract.verify(doc, score, bpm=inputs["bpm"])
        except TrackIssue as exc:
            raise exc.user_issue() from exc
    deepseek.validate(score)
    check(review(score, inputs["modern"])["verdict"] in ("pass", "advisory"))
    prefix = "起稿建议" if inputs["suggest"] else score["genre"]
    label = "卡点主旋律" if focused else "模型"
    draft.summary = f"{prefix} · {score['lengthQN']//4} 小节，{label}写入 {sum(map(len, groups))} 个音符。"
    return draft


def generate(client, inputs, intent, cancel, progress, *, contract=None, scene=None):
    active(cancel)
    q, control = inputs["request"], inputs["control"]
    # Explicit blocks and suggestions have narrower authority than the track slider.
    selected = inputs["block"] is not None or (
        inputs["suggest"] and any(inputs["doc"][r] for r in ROLES))
    local_action = re.search(
        r"逆行|反转|上移|下移|升高|降低|八度|最高点|小二度|摩擦|模仿|倒影|末音|最后一|"
        r"推迟|提前|延后|ticks?|reverse|transpose|invert|imitate", q, re.I)
    if selected or (control and (local_action or (
            control == 100 and not re.search("编配|编曲|生成", q)))):
        return select(client, inputs, cancel, progress)
    return arrange(client, inputs, intent, cancel, progress, contract=contract, scene=scene)
