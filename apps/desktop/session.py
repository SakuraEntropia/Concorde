"""Offline editor state. Pitch, placement and constraints go through one Node compiler."""

from copy import deepcopy
from pathlib import Path
import json
import re
import subprocess
import shutil

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "compiler" / "cli.mjs"
SAMPLE = ROOT / "compiler" / "examples" / "peak.json"
NAMES = ("upper", "lower")
ROLES = NAMES + ("keys", "bass", "pluck", "drums")


class RequestIssue(ValueError):
    """Approved short instruction for the artist."""


class Rejected(ValueError):
    def __init__(self, kind, hint, feedback=None):
        super().__init__(hint)
        self.kind = kind
        self.hint = hint
        self.feedback = feedback


def compile_score(data, mode="pair"):
    node = shutil.which("node")
    if not node:
        raise RequestIssue("请安装 Node.js 24 后重新启动工作台。")
    result = subprocess.run(
        [node, str(CLI), mode, "-"],
        input=json.dumps(data, ensure_ascii=False),
        capture_output=True,
        encoding="utf-8",
        timeout=40,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise ValueError(result.stderr.strip()[:240])
    return json.loads(result.stdout)


def starter():
    d = json.loads(SAMPLE.read_text())
    d.pop("exception")
    d["lengthQN"] = 16
    for r, ps in zip(
        NAMES, [[72, 71, 69, 67, 65, 67, 69, 67], [64, 62, 60, 59, 57, 59, 60, 55]]
    ):
        d[r] += [
            [r[0].upper() + str(t + 1), t, 1, p, 76 + (t * 13) % 22, 0]
            for t, p in enumerate(ps, 8)
        ]
    return d


def theory(modern):
    return {
        "key": "C:maj",
        "sections": [[0, 8, "A"], [8, 16, "A"]],
        "chords": [[0, 4, "G:7"], [4, 8, "C:maj"], [8, 12, "A:min7"], [12, 16, "G:7"]],
        "enabled": ["harmony", "counterpoint", "form", "orchestration"]
        + (["modern"] if modern else []),
        "instruments": {"upper": {"range": [48, 84]}, "lower": {"range": [36, 76]}},
        "policy": {
            "counterpoint.parallel": "observe" if modern else "soft",
            "harmony.tendency": "soft",
            "orchestration.range": "soft",
            "modern.offbeat": "observe",
        },
    }


def score_packet(doc, modern):
    plan = theory(modern)
    if "harmony" in doc:
        plan["sections"] = [
            [s["startQN"], s["endQN"], s["name"]] for s in doc["sections"]
        ]
        from phrase_plan import inspect
        from orchestration import facts
        from part_writing import features

        plan["partWriting"] = features(doc)
        plan["keyAreas"] = doc.get("keyAreas", [])
        plan["shape"] = doc.get("shape", {})
        plan["automation"] = doc.get("automation", {})

        plan["orchestration"] = facts(doc)

        plan["phraseRelations"] = inspect(doc)
        plan["sectionThemes"] = [s["theme"] for s in doc["sections"]]
        plan["songForm"] = {"genre": doc["genre"], "sections": doc["sections"]}
        plan["chords"] = [
            [i * 4, i * 4 + 4, label] for i, label in enumerate(doc["harmony"])
        ]
    return {
        "lengthQN": doc["lengthQN"],
        "parts": {r: doc[r] for r in ROLES if r in doc},
        "theory": plan,
    }


def review(doc, modern):
    return compile_score(score_packet(doc, modern), "analyze")


def make_proposal(doc, request, role="lower", span=(0, 16), modern=True):
    q = request.lower().strip()
    if len(q) > 128:
        raise RequestIssue("请将指令缩短至 128 字以内。")
    if not q:
        raise RequestIssue("请输入改写要求")
    if any(s in q for s in ("别", "不要", "禁止", "不许", "not ")):
        raise RequestIssue("请先锁定要保留的音符，再描述想改的部分。")
    a, b = span
    if not 0 <= a < b <= doc["lengthQN"]:
        raise RequestIssue("选区无效")
    local = {"lengthQN": b - a, "locks": []}
    for name in NAMES if role in NAMES else (*NAMES, role):
        local[name] = [
            [n[0], n[1] - a, *n[2:]]
            for n in doc[name]
            if a <= n[1] and n[1] + n[2] <= b
        ]
    ids = {n[0] for n in local["lower"]}
    local["locks"] = [x for x in doc["locks"] if x["id"] in ids]
    target = "lower"
    if any(w in q for w in ("小二度", "摩擦", "最高", "peak", "紧张")):
        local["exception"] = {"anchor": {"kind": "firstHighest"}, "afterQN": 1}
        explanation = "低声部在首个最高点靠近至小二度，下一拍下行全音。"
    elif any(
        w in q for w in ("复调", "模仿", "倒影", "answer", "imitate", "invert", "canon")
    ):
        inv = "倒影" in q or "invert" in q
        k = min(2, len(local["upper"]), len(local["lower"]))
        if k < 2:
            raise RequestIssue("至少需要两个源音与两个回答音")
        # Match a delayed answer to the existing lower rhythm. Leave earlier notes untouched.
        start = local["upper"][0][1] + 1
        local["lower"] = [n for n in local["lower"] if n[1] >= start]
        local["locks"] = [
            x for x in local["locks"] if x["id"] in {n[0] for n in local["lower"]}
        ]
        local["motif"] = {
            "kind": "invert" if inv else "transpose",
            "count": k,
            "shift": -7,
            "first": local["upper"][0][3] - 7,
            "delayQN": 1,
        }
        explanation = "下声部晚一拍回答，首音下移纯五度，第二音" + (
            "反转音程方向。" if inv else "保留原音程。"
        )
    else:
        target = role
        seq = local[role]
        ps = [n[3] for n in seq]
        if "逆行" in q or "反转" in q or "reverse" in q:
            ps.reverse()
            explanation = "反转所选音高顺序，保留时值。"
        elif any(
            w in q
            for w in ("上移", "下移", "升高", "降低", "降八度", "升八度", "transpose")
        ):
            d = re.search(r"([+-]?\d+)", q)
            step = (
                int(d.group()) if d else 12 if "八度" in q else 2 if "全音" in q else 1
            )
            if "下移" in q or "降" in q:
                step = -abs(step)
            ps = [p + step for p in ps]
            explanation = f"移调 {step:+d} 半音，保留节奏与力度。"
        else:
            raise Rejected(
                "unmapped", "试试模仿、倒影、最高点摩擦、逆行或上移 2 半音。"
            )
        for n, p in zip(seq, ps):
            n[3] = p
    if target not in NAMES:
        result = {"lower": local["lower"]}
    else:
        result = compile_score(local)
    if "lower" not in result:
        c = next((x for x in result["checks"] if x["status"] != "pass"), {"id": "SYS"})
        hint = {
            "SYS-003": "选区里有锁定音，原稿已保留。可以换一个选区。",
            "EXC-003": "请让最高音保持两拍，并给低声部留出下一拍。",
            "EXC-002": "可以缩小选区，只保留一次靠近的机会。",
            "MOT-001": "请在选区内给回答声部多留一拍。",
        }.get(c["id"], "这个选区暂时无法这样改写，试试扩大选区。")
        raise Rejected("pair", hint, result)
    pitches = {
        n[0]: n[3] for n in (result["lower"] if target == "lower" else local[target])
    }
    out = deepcopy(doc)
    for n in out[target]:
        n[3] = pitches.get(n[0], n[3])
        if not 36 <= n[3] <= 84:
            raise RequestIssue("音域超出 C2–C6，请减小移调距离。")
    for lock in doc["locks"]:
        if lock["field"] == "pitch" and any(
            n[0] == lock["id"] and n[3] != lock["value"]
            for r in ROLES
            if r in out
            for n in out[r]
        ):
            raise RequestIssue("改动与手工音高锁冲突。")
    if out == doc:
        raise RequestIssue("选区已符合指令。")
    report = review(out, modern)
    if report["verdict"] in ("fail", "unknown"):
        raise Rejected(
            "score", "这次改写会影响受保护的音符，原稿已保留。", report["llm"]
        )
    return out, target, explanation, report
