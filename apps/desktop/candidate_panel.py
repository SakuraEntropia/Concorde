"""The Composer take browser and six-track source matrix, drawn with Desk primitives."""

from arrangement import LABELS
from change_summary import bars
from preview_panel import COLORS, MINT, MUTED, SELECTED, TEXT, UP
from session import ROLES

DIM = "#24272e"
LINE = "#39414a"
GOLD = "#ffda78"


def choice(d, x, y, w, text, fn, active=False, h=25):
    d.button(
        x, y, w, h, text, fn, SELECTED if active else UP, MINT if active else TEXT, 11
    )


def selector(d, y):
    x, w = d.split + 18, d.sidebar - 36
    d.txt(x, y + 13, "方案数", MUTED, 12)
    width = (w - 125) / 4
    for i, title in enumerate(("快速", "1", "2", "3")):
        choice(
            d,
            x + 46 + i * width,
            y,
            width - 4,
            title,
            lambda j=i: d.set_count(j),
            d.count == i,
        )
    choice(
        d,
        x + w - 75,
        y,
        75,
        f"锁轨 {len(d.protected)} ▾",
        d.protect_menu,
        bool(d.protected),
    )


def chart(d, take, x, y, w, h):
    a, b = take.intent.span
    count = max(8, int(w / 5))
    bins = [0] * count
    for changes in take.diff.by_role.values():
        for c in changes:
            slot = max(0, min(count - 1, int((c.start - a) * count / (b - a))))
            bins[slot] += 1
    peak = max(1, max(bins))
    for i, n in enumerate(bins):
        height = max(2, h * (n / peak) ** 0.6)
        d.rect(
            x + i * w / count,
            y + h - height,
            w / count - 2,
            height,
            MINT if n else LINE,
        )


def headline(take):
    """Only describe measured features of the actual take."""
    a, b = take.intent.span
    if not take.intent.exact and take.params["mode"] == 2 and b - a >= 4:
        for role, title in (
            ("drums", "鼓点"),
            ("keys", "和声"),
            ("pluck", "拨弦"),
            ("bass", "低音"),
        ):
            if role not in take.diff.roles:
                continue
            hits = [n[1] for n in take.score[role] if a <= n[1] < b]
            first = sum(t < (a + b) / 2 for t in hits)
            last = len(hits) - first
            if first and last > first:
                return f"{title}从前半 {first} 音增至 {last} 音"
    if "drums" in take.diff.roles and take.summary[-1].short.startswith("鼓点"):
        return take.summary[-1].short
    index = max(range(len(ROLES)), key=lambda i: len(take.diff.by_role[ROLES[i]]))
    fact = take.summary[index]
    return fact.label + " · " + fact.short


def card(d, take, x, y, w, h):
    k = take.label
    on = k == d.selected and not d.before
    d.rect(x, y, w, h, "#1e3333" if on else DIM, MINT if on else LINE, 9)
    d.buttons.append((x, y, x + w, y + h, lambda: d.select_take(k)))
    d.txt(x + 12, y + 19, f"{k}   {take.name}", MINT if on else TEXT, 14, True)
    d.txt(
        x + w - 50,
        y + 19,
        ("试听中 · " if on and d.running else "") + d.readiness.get(k, "按需准备"),
        MINT if on else MUTED,
        11,
        anchor="e",
    )
    d.button(
        x + w - 39,
        y + 5,
        30,
        27,
        "★" if take.favorite else "☆",
        lambda: d.bookmark(take),
        UP,
        GOLD,
        16,
    )
    facts = [item for item in take.summary if item.bounds]
    d.txt(x + 12, y + 44, headline(take), TEXT, 11)
    chart(d, take, x + w - 98, y + 34, 86, 19)
    d.buttons.append((x + 9, y + 31, x + w - 8, y + 57, lambda: d.details(k)))
    if h >= 128:
        line = bars(take.diff.bounds) + "   /   " + "、".join(s.label for s in facts)
        d.txt(
            x + 12,
            y + 73,
            line
            if len(line) * 11 < w - 100
            else f"{bars(take.diff.bounds)}   /   {len(facts)} 轨有变化",
            MUTED,
            11,
        )
        choice(d, x + w - 95, y + 61, 83, "修改说明 ▾", lambda: d.details(k), False, 24)
    step = (w - 18) / 3
    choice(d, x + 10, y + h - 35, step - 4, "▶  试听", lambda: d.listen(k), on, 26)
    choice(
        d,
        x + 10 + step,
        y + h - 35,
        step - 4,
        "重做 " + k if not take.intent.exact else "唯一结果",
        lambda: d.redo_candidate(k),
        False,
        26,
    )
    choice(
        d,
        x + 10 + 2 * step,
        y + h - 35,
        step - 4,
        "采纳 " + k,
        lambda: d.adopt_card(k),
        False,
        26,
    )


def cards(d, x, w):
    choices = list(d.manager.versions.values())[1:]
    space = d.height - 96 - 260
    d.card_limit = limit = min(len(choices), max(1, int(space // 107)))
    d.card_offset = min(d.card_offset, len(choices) - limit)
    y = 240
    if len(choices) > limit:
        for i, (arrow, delta) in enumerate((("↑", -1), ("↓", 1))):
            choice(
                d,
                x + w - 60 + 32 * i,
                y - 12,
                28,
                arrow,
                lambda j=delta: d.scroll_cards(j),
            )
    msg = d.notice or "1–4 切换  ·  按住 R 对照原版  ·  ☆ 本轮收藏"
    available = w - (66 if limit < len(choices) else 0)
    if len(msg) > available // 11 * 2:
        msg = msg[: int(available // 11 * 2) - 1] + "…"
    d.txt(
        x,
        y - 10,
        msg,
        MUTED if not d.notice else GOLD,
        11,
        anchor="nw",
        width=available,
    )
    step = min(155, int(space / limit))
    for i, take in enumerate(choices[d.card_offset : d.card_offset + limit]):
        card(d, take, x, 260 + i * step, w, step - 7)
    top = 260 + limit * step + 4
    if d.height - 100 - top >= 75:
        d.txt(x, top + 7, "修改说明   /   点击定位", MUTED, 11)
        for i, item in enumerate(d.descriptions):
            if top + 51 + 27 * i > d.height - 100:
                break
            choice(
                d,
                x,
                top + 23 + 27 * i,
                w,
                item.label + "   ·   " + item.short,
                lambda j=i: d.locate_track(j),
                d.role == i,
                23,
            )


def advice(d, take, x, y, w):
    result = take.validation
    if result.errors:
        d.txt(
            x,
            y + 8,
            "无法采纳 · " + result.errors[0],
            COLORS["removed"],
            12,
            anchor="nw",
            width=w,
        )
    elif not result.ok:
        d.txt(x, y + 17, "正在检查选区、声部和音符锁…", MUTED)
    elif take.uid in d.dismissed:
        choice(d, x, y + 6, w, "已保留当前效果   ·   再看建议", d.keep_effect, True)
    elif not result.advice:
        d.txt(x, y + 17, "✓  规则检查通过，未发现明显冲突", MINT)
    else:
        item = d.issue()
        n = len(result.advice)
        d.txt(
            x,
            y + 13,
            f"可选建议   /   第 {int(item.beat // 4) + 1} 小节",
            GOLD,
            12,
            True,
        )
        choice(d, x + w - 84, y, 84, f"{d.issue_index % n + 1} / {n}   ›", d.next_issue)
        d.txt(x, y + 38, item.text, TEXT, 11)
        step = (w + 4) / 4
        for i, (title, action) in enumerate(
            (
                ("定位", lambda: d.visit_issue(False)),
                ("听这段", lambda: d.visit_issue(True)),
                (
                    "尝试调整" if item.suggested is not None else "换轨建议",
                    d.adjust_issue,
                ),
                ("保留效果", d.keep_effect),
            )
        ):
            choice(d, x + step * i, y + 54, step - 4, title, action)


def matrix(d, x, w, colors):
    mix = d.manager.mix
    take = mix.current
    letters = list(d.manager.versions)
    y = 227
    dy = min(40, (d.height - 463) // 6)
    start = x + 64
    step = (w - 95) / len(letters)
    d.txt(x, y + 12, "整列选用", MUTED, 11)
    for j, key in enumerate(letters):
        choice(
            d,
            start + j * step,
            y,
            step - 4,
            "全 " + key,
            lambda k=key: d.choose_source(k),
        )
    d.txt(x + w - 13, y + 12, "独奏", MUTED, 10, anchor="center")
    y += 30
    old = False
    for i, (r, title) in enumerate(zip(ROLES, LABELS, strict=True)):
        row = y + dy * i
        source, uid = take.params["sources"][r]
        protected = r not in take.intent.tracks
        d.txt(x, row + 12, title + (" · 锁" if protected else ""), colors[i], 11, True)
        for j, key in enumerate(letters):
            on = source == key
            earlier = on and uid != d.take(key).uid
            old |= earlier
            marked = on and r in take.params["adjusted"]
            partial = on and any(
                r in m["tracks"] for m in take.params.get("regions", [])
            )
            label = (
                ("● " if on else "")
                + key
                + ("*" if earlier else "")
                + ("+" if marked else "")
                + ("·段" if partial else "")
            )
            choice(
                d,
                start + j * step,
                row,
                step - 4,
                label,
                lambda k=key, role=r: d.choose_source(k, role),
                on,
            )
        choice(
            d,
            x + w - 27,
            row,
            27,
            "S",
            lambda j=i: d.solo_track(j),
            r in d.solo and not d.only_changes,
        )
    y += 6 * dy + 2
    step = (w + 5) / 3
    choice(
        d, x, y, step - 5, "撤销选择", lambda: d.update_mix(mix.undo), bool(mix.history)
    )
    choice(
        d,
        x + step,
        y,
        step - 5,
        "★ 已收藏" if take.uid in d.manager.saved else "☆ 存组合",
        lambda: d.bookmark(take),
    )
    choice(
        d, x + step * 2, y, step - 5, f"本轮收藏 {len(d.manager.saved)} ▾", d.saved_menu
    )
    advice(d, take, x, y + 35, w)
    if d.height - 96 > y + 145:
        d.txt(
            x,
            y + 137,
            "* 留用重做前的版本   ·   + 已调音"
            if old
            else "全 A 恢复原版   ·   + 已调音   ·   S 独奏",
            MUTED,
            11,
        )
    elif old:
        d.txt(x, d.height - 102, "* 重做前的版本", GOLD, 10)


def draw_panel(d, colors):
    x, w, h = d.split + 14, d.sidebar - 28, d.height
    active = "A" if d.before else d.selected
    mixed = d.selected == "M"
    half = (w - 6) / 2
    step = (w + 4) / 4
    for j, (title, action, on) in enumerate(
        (
            ("候选方案", lambda: d.select_take(d.last_card), not mixed),
            ("自由组合", d.show_mix, mixed),
            ("局部组合", d.show_regions, False),
            ("帮我选", d.show_recommendations, False),
        )
    ):
        choice(d, x + step * j, 65, step - 4, title, action, on, 30)
    letters = list(d.manager.versions) + ["M"]
    step = (w + 5) / len(letters)
    for i, key in enumerate(letters):
        label = {"A": "A 原版", "M": "组合"}.get(key, key)
        choice(
            d,
            x + i * step,
            103,
            step - 5,
            "▶ " + label,
            lambda k=key: d.listen(k),
            key == active,
            27,
        )
    current = "组合" if active == "M" else active
    d.txt(
        x,
        145,
        ("播放 " if d.stamp is not None else "试听 ")
        + current
        + " · "
        + d.readiness.get(active, "按需准备"),
        MINT,
        12,
        True,
    )
    d.txt(x + w, 145, bars(d.span), MUTED, 11, anchor="e")
    step = (w + 5) / 3
    for i, (label, fn, on) in enumerate(
        (
            (
                "循环选区",
                lambda: d.loop_region("selection"),
                d.range_mode == "selection",
            ),
            ("循环改动", lambda: d.loop_region("changes"), d.range_mode == "changes"),
            (f"前后 {d.padding} 拍", d.cycle_padding, bool(d.padding)),
            ("只听改动轨", d.changed_tracks, d.only_changes),
            ("改动标记", d.mark_mode, d.show_marks),
            ("下一处 ›", lambda: d.jump(1), False),
        )
    ):
        choice(d, x + (i % 3) * step, 161 + (i // 3) * 30, step - 5, label, fn, on)
    if mixed:
        matrix(d, x, w, colors)
    else:
        cards(d, x, w)
    name = (
        ("组合 · 含局部片段" if d.take().params.get("regions") else "组合")
        if mixed
        else d.selected + " · " + d.take().name
    )
    d.txt(
        x,
        h - 80,
        "试听 A · 返回目标版本后可采纳"
        if d.before
        else "待采纳  " + name + "   /   仅写入所选版本",
        MUTED,
        11,
    )
    d.keep.configure(
        text="采纳" + ("组合" if mixed else " " + d.selected),
        state="normal" if d.can_adopt() else "disabled",
    )
    d.drop.place(x=x, y=h - 65, width=half, height=33)
    d.keep.place(x=x + half + 6, y=h - 65, width=half, height=33)
    d.drop.lift()
    d.keep.lift()
