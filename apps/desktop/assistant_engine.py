"""Private compiler/model channel. Only clean musical edits can reach the view."""

from copy import deepcopy
from dataclasses import dataclass
import http.client
import json
import os

from session import NAMES, compile_score, make_proposal, theory, RequestIssue, Rejected


@dataclass
class Edit:
    score: dict
    role: str
    summary: str


def local_model(packet):
    # No remote URL or token. The artist explicitly selects an installed local model.
    model = os.environ["CONCORDE_OLLAMA_MODEL"]
    request = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "system",
                "content": (
                    'Propose a musical edit. Return JSON only, {"pitches":{"eventID":60}}. '
                    "Use existing editable IDs only, integer pitches C2..C6. Keep locked and intentional notes. "
                    "Follow the composer request. Fix errors using compiler feedback. Warnings are optional. "
                    "Do not return a report, explanation, or executable code."
                ),
            },
            {"role": "user", "content": json.dumps(packet, ensure_ascii=False)},
        ],
        "options": {"temperature": 0.2, "num_predict": 512},
    }
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=25)
    try:
        conn.request(
            "POST",
            "/api/chat",
            json.dumps(request).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise OSError("Local model unavailable")
        return json.loads(json.loads(response.read(65536))["message"]["content"])
    finally:
        conn.close()


def model_edit(doc, request, role, span, modern, professional, provider):
    a, b = span
    locked = {x["id"] for x in doc["locks"] if x["field"] == "pitch"}
    allowed = {
        n[0] for n in doc[role] if a <= n[1] < b and n[0] not in locked and not n[5]
    }
    if not allowed:
        raise RequestIssue("请选中可修改的音符。")

    def review(d):
        return compile_score(
            {
                "lengthQN": 16,
                "parts": {r: d[r] for r in NAMES},
                "theory": theory(modern),
            },
            "analyze",
        )

    source = review(doc)
    packet = {
        "request": request,
        "target": role,
        "editable": sorted(allowed),
        "columns": ["id", "beat", "duration", "pitch", "velocity", "tie"],
        "score": {r: doc[r] for r in NAMES},
        "context": theory(modern),
        "compiler": source["llm"],
    }
    best = None
    for _ in range(2 if professional else 1):
        try:
            response = provider(packet)
        except (OSError, http.client.HTTPException, KeyError, ValueError, TypeError):
            if best:
                break
            raise RequestIssue("暂时无法改写。可以先用下方的快捷操作。") from None
        changes = response.get("pitches") if isinstance(response, dict) else None
        if (
            not isinstance(changes, dict)
            or not changes
            or set(response) != {"pitches"}
            or not set(changes) <= allowed
            or not all(type(p) is int and 36 <= p <= 84 for p in changes.values())
        ):
            packet["compiler"] = {
                "action": "revise",
                "fix": ["Only integer MIDI pitches 36..84 for editable IDs."],
            }
            continue
        candidate = deepcopy(doc)
        for n in candidate[role]:
            n[3] = changes.get(n[0], n[3])
        if candidate == doc:
            packet["compiler"] = {
                "action": "revise",
                "fix": ["Return a change matching the request."],
            }
            continue
        report = review(candidate)
        packet["candidate"] = changes
        packet["compiler"] = report["llm"]
        if report["verdict"] not in ("pass", "advisory"):
            continue
        # Existing issues on protected notes must not provoke unrelated rewrites.
        issues = [i for i in report["llm"]["fix"] if i["id"] in changes]
        if not best or len(issues) < best[0]:
            best = (
                len(issues),
                Edit(candidate, role, "按要求调整选区内的音高，保留节奏和力度。"),
            )
        if not issues:
            break
    if best:
        return best[1]
    raise RequestIssue("这次没有找到合适的改法，原稿已保留。可以换个选区再试。")


def compose(doc, request, role, span, modern, professional, provider=None):
    """One user action in normal mode. Never expose a diagnostic as a message."""
    if not request.strip() or len(request) > 128:
        raise RequestIssue("请输入 1 到 128 字的改写要求。")
    if provider is None and os.getenv("CONCORDE_OLLAMA_MODEL", "").strip():
        provider = local_model
    try:
        score, target, summary, _ = make_proposal(doc, request, role, span, modern)
        return Edit(score, target, summary)
    except Rejected as failure:
        # Exact operations are contracts. Never substitute a free edit for a failed lock.
        if provider and failure.kind == "unmapped":
            return model_edit(doc, request, role, span, modern, professional, provider)
        raise RequestIssue(failure.hint) from None
