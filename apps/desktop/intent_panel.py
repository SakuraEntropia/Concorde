"""Inspect and adjust one whole-song request without changing the project."""

from tkinter import ttk

import cloud_panel
import intent
from session import RequestIssue, ROLES
from song_form import GENRES


FIELDS = dict(
    genre="类型", tension="张力", bars="小节数", bpm="速度 BPM",
    density="密度", light="明暗", space="留白", timing="律动偏移",
    legato="连奏", pedal="踏板", syncopation="切分", ornament="装饰音",
)


def describe(parsed):
    parts = []
    for key, title in FIELDS.items():
        value = getattr(parsed, key)
        if value is None or value == intent.FREE:
            continue
        if key in intent.SWITCHES:
            value = "开" if value else "关"
        parts.append(f"{title} {value}")
    return " · ".join(parts + details_for(parsed))


def edit(desk, draft=None):
    request = desk.entry.get("1.0", "end-1c").strip()
    if draft is None and (desk.composer.visible or desk.composer.locked):
        desk.composer.parameters()
        return
    try:
        parsed = draft.compile().intent if draft else intent.parse(request, desk.genre)
    except RequestIssue as exc:
        desk.status = str(exc)
        desk.entry.focus_set()
        desk.draw()
        return

    w, box = cloud_panel.dialog(desk.root, "Concorde  /  音乐意图")
    ttk.Label(box, text="本次创作", font=("", 16, "bold")).grid(
        row=0, column=0, columnspan=4, sticky="w"
    )
    ttk.Label(
        box, text="数值留空或选择自动时，沿用工程设置或编配默认值。",
    ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 14))
    controls = {}
    for i, (key, title) in enumerate(FIELDS.items()):
        row, col = 2 + i // 2, 2 * (i % 2)
        if key in intent.RANGES:
            lo, hi = intent.RANGES[key]
            title += f"  {lo}–{hi}"
            field = ttk.Entry(box, width=12, name=key)
        else:
            choices = {
                "genre": GENRES[1:], "tension": ("自动", *intent.CURVES),
            }.get(key, ("自动", "开", "关"))
            field = ttk.Combobox(box, values=choices, state="readonly", width=11, name=key)
        ttk.Label(box, text=title).grid(row=row, column=col, sticky="w", padx=(col * 10, 8))
        field.grid(row=row, column=col + 1, sticky="ew", pady=4)
        controls[key] = field

    details = details_for(parsed)
    if details:
        ttk.Label(box, text=" · ".join(details), wraplength=460).grid(
            row=8, column=0, columnspan=4, sticky="w", pady=(10, 0)
        )
    status = ttk.Label(box, wraplength=460)
    status.grid(row=9, column=0, columnspan=4, sticky="w", pady=8)

    def reset():
        status.configure(text="")
        for key, field in controls.items():
            value = getattr(parsed, key)
            if key in intent.RANGES:
                field.delete(0, "end")
                if value is not None:
                    field.insert(0, str(value))
            elif key in intent.SWITCHES:
                field.set({True: "开", False: "关", None: "自动"}[value])
            else:
                field.set(value or "自动")
        initial.update({k: f.get() for k, f in controls.items()})

    def submit():
        try:
            changes = {k: f.get() for k, f in controls.items() if f.get() != initial[k]}
            adjusted = (draft or parsed).with_values(changes)
            if draft:
                adjusted.compile()
        except RequestIssue as exc:
            status.configure(text=str(exc))
            return
        w.destroy()
        if draft:
            desk.composer.update(adjusted)
        else:
            desk.send(request, intent=adjusted)

    initial = {}
    ttk.Button(box, text="恢复解析值", command=reset).grid(row=10, column=0, sticky="w")
    ttk.Button(box, text="取消", command=w.destroy).grid(row=10, column=2, sticky="e", padx=8)
    ttk.Button(box, text="应用到草稿" if draft else "按参数生成",
               command=submit, name="submit").grid(row=10, column=3)
    reset()
    cloud_panel.place(w, controls["bars"])


def details_for(parsed):
    names = dict(zip(ROLES, ("主旋律", "第二轨", "和声", "贝斯", "拨弦", "鼓组")))
    actions = dict(
        enter="第{}小节进入", exit="第{}小节退出", muteFirst="前{}小节静音",
        muteBar="第{}小节静音", onlyFirst="前{}小节独奏", onlyLast="结尾独奏",
        onlyIn="只在{}演奏", enterIn="在{}进入", required="必须出现",
    )
    details = [f"{s} {n} 小节" for s, n in parsed.sections]
    details.extend(parsed.techniques)
    details.extend(scope + curve for scope, curve in parsed.tensionWindows)
    details.extend(f"禁用{names[r]}" for r in parsed.forbidden)
    details.extend(names[r] + actions[a].format(v) for r, a, v in parsed.cues)
    if parsed.preserveFirstBars:
        details.append(f"保留前{parsed.preserveFirstBars}小节")
    if parsed.keepLead:
        details.append("保留主旋律")
    if parsed.singleLine:
        details.append("单声部")
    if parsed.requireLastBar:
        details.append("写满末小节")
    return details
