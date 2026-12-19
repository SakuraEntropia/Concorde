"""The A/B sidebar and the shared notation for overview and piano roll."""

from arrangement import LABELS
from change_summary import bars
from session import ROLES

BG = "#131417"
UP = "#292d35"
TEXT = "#edf0f6"
MUTED = "#a9b2c0"
MINT = "#7de3c2"
SELECTED = "#20403d"
COLORS = {
    "added": "#76e7a4",
    "removed": "#ff8998",
    "modified": "#ffda78",
    None: "#98a1ae",
}
SYMBOLS = {"added": "+", "removed": "−", "modified": "╱", None: "•"}


def draw_panel(d, track_colors):
    x, w, h = d.split + 16, d.sidebar - 32, d.height
    half = (w - 8) / 2
    third = (w - 12) / 3
    run = d.pending_run or {}
    suggestion = run.get("input", {}).get("suggest")
    title = run["model"].removeprefix("Concorde ") + " 建议" if suggestion else "改稿对比"
    d.txt(x, 79, title, TEXT, 13 if suggestion else 16, True)
    label = "A  原版" if d.before else "B  改稿"
    d.txt(
        x + w,
        79,
        ("正在播放  " if d.stamp is not None else "当前试听  ") + label,
        MINT,
        14,
        True,
        anchor="e",
    )
    d.rect(x, 100, w, 1, "#34373f")
    d.txt(
        x,
        118,
        f"{bars(d.diff.bounds)}  ·  {len(d.diff.roles)} 轨有变化",
        TEXT,
        12,
        True,
    )
    d.button(
        x + w - 82,
        105,
        82,
        26,
        "隐藏标记" if d.show_marks else "显示标记",
        d.mark_mode,
        UP,
        MINT if d.show_marks else TEXT,
        11,
    )

    def control(i, y, title, callback, on=False):
        d.button(
            x + i * (third + 6),
            y,
            third,
            29,
            title,
            callback,
            SELECTED if on else UP,
            MINT if on else TEXT,
            11,
        )

    control(0, 141, "‹ 上一处", lambda: d.jump(-1))
    control(1, 141, "下一处 ›", lambda: d.jump(1))
    control(2, 141, "只听改动轨", d.changed_tracks, d.only_changes)
    control(
        0, 177, "循环改动", lambda: d.loop_region("changes"), d.range_mode == "changes"
    )
    control(
        1,
        177,
        "循环选区",
        lambda: d.loop_region("selection"),
        d.range_mode == "selection",
    )
    control(2, 177, f"前后各 {d.padding} 拍", d.cycle_padding, bool(d.padding))
    d.txt(x, 225, "点说明定位到改动", MUTED, 11)
    resized = d.doc["lengthQN"] != d.preview["lengthQN"]
    d.txt(x + w, 225, "曲长不同 · 整曲采纳" if resized else "B 版采用", MUTED, 11, anchor="e")
    for j, (r, item) in enumerate(zip(ROLES, d.descriptions)):
        y = 245 + j * 31
        chosen = d.preview[r] != d.doc[r]
        available = d.proposal[r] != d.doc[r]
        width = w - 86
        d.button(
            x,
            y,
            width,
            26,
            "",
            lambda j=j: d.locate_track(j),
            "#343945" if j == d.role else "#24272e",
        )
        d.txt(x + 7, y + 13, LABELS[j], track_colors[j], 11, True)
        short = item.short
        if len(short) > 13 and w < 330:
            short = short[:12] + "…"
        d.txt(x + 53, y + 13, short, TEXT if item.bounds else MUTED, 11)
        if available and not resized:
            d.button(
                x + width + 6,
                y,
                80,
                26,
                "✓ 改稿" if chosen else "原版",
                lambda r=r: d.toggle_part(r),
                SELECTED if chosen else UP,
                MINT if chosen else TEXT,
                11,
            )
        else:
            d.txt(x + w - 40, y + 13, "随整曲" if available else "—", MUTED, 12, anchor="center")

    detail = d.descriptions[d.role]
    if h >= 735:
        d.rect(x, 437, w, h - 645, "#15191f", r=6)
        d.txt(x + 10, 446, detail.detail, TEXT, 12, anchor="nw", width=w - 20)
        if h >= 795:
            d.txt(x + 10, h - 227, "实心为当前试听，虚线为另一版", MUTED, 11)
        d.txt(x, h - 194, f"A  {d.take_bpm(True)} BPM   /   B  {d.take_bpm(False)} BPM", MUTED, 11)
    else:
        d.txt(x, 430, detail.detail, TEXT, 10, anchor="nw", width=w)
    for i, (title, original) in enumerate([("A   原版", True), ("B   改稿", False)]):
        on = d.before == original
        d.button(
            x + i * (half + 8),
            h - 178,
            half,
            34,
            ("▶   " if on else "") + title,
            lambda original=original: d.compare(original),
            SELECTED if on else UP,
            MINT if on else TEXT,
            13,
        )
    d.drop.place(x=x, y=h - 128, width=half, height=38)
    d.keep.place(x=x + half + 8, y=h - 128, width=half, height=38)
    d.drop.lift()
    d.keep.lift()
    if any(item.problem for item in d.checks):
        d.txt(x, h - 70, "当前组合未满足要求，请点底栏「查看冲突」", COLORS["removed"], 11)
    else:
        d.txt(x, h - 70, "采纳始终写入 B，按住 R 临时听 A", TEXT, 11)
    d.txt(x, h - 46, "Esc  恢复原版", MUTED, 11)
    d.txt(x + w, h - 46, "Ctrl / ⌘ + Enter  采纳 B", MUTED, 11, anchor="e")


def legend(d, y):
    for i, (kind, name) in enumerate(zip(COLORS, ("新增", "删除", "修改", "未变"))):
        d.txt(
            d.split - 260 + i * 64,
            y,
            SYMBOLS[kind] + " " + name,
            COLORS[kind],
            11,
            True,
        )


def mark(d, kind, x, y, w, h, ghost=False):
    """Solid notes belong to the audible take. Outlines show the opposite take."""
    c, ink = d.c, COLORS[kind]
    tag = "diff-" + (kind or "same")
    edge = max(1, w)
    if ghost:
        c.create_rectangle(x, y, x + edge, y + h, outline=ink, dash=(3, 2), tags=tag)
    else:
        c.create_rectangle(x, y, x + edge, y + h, fill=ink, outline="", tags=tag)
    if not kind:
        return
    stroke = ink if ghost else BG
    mid = y + h / 2
    if kind == "removed":
        c.create_line(x, mid, x + edge, mid, fill=stroke, dash=(4, 2), tags=tag)
    elif kind == "added":
        cx = x + min(5, edge / 2)
        c.create_line(cx, y, cx, y + h, fill=stroke, tags=tag)
        c.create_line(x, mid, min(x + edge, x + 10), mid, fill=stroke, tags=tag)
    else:
        c.create_line(x, y + h, min(x + edge, x + 7), y, fill=stroke, width=2, tags=tag)


def overview(d, role, notes, top, height):
    ghosts = d.diff.ghosts[role, d.before]
    pitches = [n[3] for n in notes] + [n[3] for n, _ in ghosts]
    low, high = min(pitches, default=0), max(pitches, default=0)

    def draw(n, kind, ghost=False):
        x = d.left + n[1] * d.w
        y = top + height - 8 - (height - 14) * (n[3] - low) / max(1, high - low)
        width = max(2, n[2] * d.w - 1)
        if kind:
            mark(d, kind, x, y, width, 4, ghost)
        else:
            d.rect(x, y + 1, width, 2, COLORS[None])

    for n, kind in ghosts:
        draw(n, kind, True)
    for n in notes:
        draw(n, d.diff.marks[role, d.before].get(n[0]))
