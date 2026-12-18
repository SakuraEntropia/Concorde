"""Private compiler/model channel. Only clean musical edits can reach the view."""

from copy import deepcopy
from arrangement import arrange
from phrase_plan import inspect as phrase_checks
from song_form import AUTO
from dataclasses import dataclass
import http.client
import json
import os

from session import (
    make_proposal,
    score_packet,
    review as inspect_score,
    RequestIssue,
    Rejected,
)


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
        n[0]
        for n in doc[role]
        if a <= n[1] and n[1] + n[2] <= b and n[0] not in locked and not n[5]
    }
    if not allowed:
        raise RequestIssue("请选中可修改的音符。")

    def review(d):
        return inspect_score(d, modern)

    context = score_packet(doc, modern)
    source = review(doc)
    packet = {
        "request": request,
        "target": role,
        "editable": sorted(allowed),
        "columns": ["id", "beat", "duration", "pitch", "velocity", "tie"],
        "score": context["parts"],
        "context": context["theory"],
        "compiler": source["llm"],
    }
    if "orchestration" in context["theory"]:
        packet["compiler"]["arrangement"] = {
            "phrases": context["theory"]["phraseRelations"],
            "texture": context["theory"]["orchestration"],
            "partWriting": context["theory"]["partWriting"],
            "preserve": ["entries", "rests", "theme_recall", "cadences"],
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


def compose(
    doc,
    request,
    role,
    span,
    modern,
    professional,
    provider=None,
    *,
    control=None,
    genre=AUTO,
):
    """One user action in normal mode. Never expose a diagnostic as a message."""
    limit = 512 if control == 0 else 128
    if not request.strip() or len(request) > limit:
        raise RequestIssue(f"请写下你的想法，最多 {limit} 字。")
    if provider is None and os.getenv("CONCORDE_OLLAMA_MODEL", "").strip():
        provider = local_model
    if control is not None:
        exact = any(
            k in request.lower()
            for k in (
                "逆行",
                "反转",
                "上移",
                "下移",
                "升高",
                "降低",
                "降八度",
                "升八度",
                "最高点",
                "小二度",
                "摩擦",
                "模仿",
                "倒影",
                "reverse",
                "transpose",
                "invert",
                "imitate",
            )
        )
        if (
            control == 0
            or any(k in request for k in ("编配", "编曲", "生成"))
            or (not exact and (control < 100 or "重写" in request))
        ):
            draft = Edit(*arrange(doc, request, role, span, modern, control, genre))
            if provider and control == 0:
                # A model may refine only the developed melody. The entire
                # validated arrangement remains available if it cannot do so.
                try:
                    developed = model_edit(
                        draft.score,
                        request,
                        "upper",
                        (8, draft.score["lengthQN"] - 4),
                        modern,
                        False,
                        provider,
                    )
                except RequestIssue:
                    draft.summary += " · 使用本地编配"
                else:
                    before, after = (
                        phrase_checks(draft.score),
                        phrase_checks(developed.score),
                    )
                    if not any(
                        a[k] is True and b[k] is False
                        for a, b in zip(before, after)
                        for k in ("cadenceMet", "headRetained")
                    ):
                        draft.score = developed.score
                        draft.summary += " · 已润色旋律"
            return draft
    try:
        score, target, summary, _ = make_proposal(doc, request, role, span, modern)
        if control is not None and target != role:
            raise RequestIssue("这条指令需要修改对位轨。请先选择对位轨。")
        return Edit(score, target, summary)
    except Rejected as failure:
        # Exact operations are contracts. Never substitute a free edit for a failed lock.
        if provider and failure.kind == "unmapped":
            return model_edit(doc, request, role, span, modern, professional, provider)
        raise RequestIssue(failure.hint) from None
