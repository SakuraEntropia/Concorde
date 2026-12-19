"""First-run walkthrough. All steps point at the current workspace, with no score edits."""

import tkinter as tk
import projects

STEPS = [
    (
        "先听一个场景",
        "点「纪录片 / 潮线」，按空格试听。点左上方「时间表」，双击「口述」，听 12 秒处怎样让出旁白空间。",
        "播放",
    ),
    (
        "写下镜头里的转折",
        "先选本地 MIDI、纯规则编配或自带 Key 的云端模型。输入「纪录片配乐，16 小节，前 8 小节无鼓」，点「分析意图」检查要求。",
        "编曲",
    ),
    (
        "在时间轴上画张力",
        "六条音轨下面就是自动化。选「张力」，点一下加节点，拖动调整，右键删除。点「节点」可切到连画。",
        "张力",
    ),
    (
        "给动机画一条走向",
        "切到「动机」，向上画让主旋律升高，向下画让它降低。中线保留原音。空格重播，点「旁通」可暂时关闭这一条。",
        "动机",
    ),
    (
        "保留你喜欢的版本",
        "Shift 拖选钢琴窗，右键看「下一步建议」。试听 A/B 后采纳或放弃。用「文件」保存工程，右上角可导出 MIDI 或 WAV。",
        "保存",
    ),
]


def marker():
    return projects.recent_path().with_name("walkthrough-v1.json")


def first_run(desk):
    if not marker().is_file():
        show(desk)


def highlight(desk):
    k = getattr(desk, "guide_step", None)
    if k is None:
        return
    S, H, W = desk.split, desk.height, desk.split + desk.sidebar
    x, y, a, b = [
        (4, 56, S - 3, desk.track_end - 1),
        (S + 6, 103, W - 6, H - 32),
        (4, desk.track_end + 1, S - 3, desk.divider - 3),
        (4, desk.track_end + 1, S - 3, desk.divider - 3),
        (145, 6, W - 14, 49),
    ][k]
    desk.c.create_rectangle(
        x, y, a, b, outline="#c7afff" if k == 3 else "#7de3c2", width=2
    )


def show(desk):
    window = getattr(desk, "guide", None)
    if window and window.winfo_exists():
        window.lift()
        return window
    if desk.busy or desk.preview:
        return
    win = desk.guide = tk.Toplevel(desk.root)
    win.title("Concorde · 新手教程")
    win.transient(desk.root)
    win.resizable(False, False)
    win.configure(bg="#171c24")
    canvas = tk.Canvas(win, width=440, height=239, bg="#171c24", highlightthickness=0)
    canvas.pack()
    previous = (desk.auto_open, desk.auto_key)

    def close():
        desk.guide_step = None
        desk.auto_open, desk.auto_key = previous
        win.destroy()
        desk.guide = None
        try:
            projects.atomic(marker(), {"seen": True})
        except OSError:
            desk.status = "教程偏好未保存"
        desk.draw()
        desk.c.focus_set()

    def page(i):
        if i >= len(STEPS):
            close()
            return
        desk.guide_step = i = max(i, 0)
        if i in (2, 3):
            desk.auto_open = True
            desk.auto_key = "tension" if i == 2 else "motif"
        desk.draw()
        x = desk.root.winfo_rootx() + max(8, (desk.split - 440) // 2)
        y = desk.root.winfo_rooty() + (
            74 if i in (2, 3) and desk.track_end > 320 else desk.divider + 8
        )
        if i in (1, 4):
            y = desk.root.winfo_rooty() + 112
        y = min(y, win.winfo_screenheight() - 275)
        win.geometry(f"+{max(0, x)}+{max(y, 36)}")
        title, text, tag = STEPS[i]
        color = "#c7afff" if i == 3 else "#7de3c2"
        canvas.delete("all")

        def label(x, y, t, size, ink, weight="normal", anchor="w", width=0):
            return canvas.create_text(
                x,
                y,
                text=t,
                anchor=anchor,
                fill=ink,
                width=width,
                font=("Helvetica", -size, weight),
            )

        label(23, 26, f"CONCORDE    /    0{i + 1}   {tag}", 12, color, "bold")
        for j in range(len(STEPS)):
            a = 25 + j * 78
            canvas.create_rectangle(
                a, 45, a + 73, 48, fill=color if j <= i else "#343e50", outline=""
            )
        label(23, 78, title, 22, "#f1f4fc", "bold")
        label(23, 105, text, 15, "#c5cfdf", anchor="nw", width=388)

        def button(a, b, t, fn, focus=False):
            key = "button" + str(a)
            canvas.create_rectangle(
                a, 185, b, 221, fill=color if focus else "#262e3b", outline="", tags=key
            )
            canvas.addtag_withtag(
                key,
                label(
                    (a + b) / 2,
                    203,
                    t,
                    13,
                    "#12171d" if focus else "#dce3f2",
                    "bold",
                    "center",
                ),
            )
            canvas.tag_bind(key, "<Button-1>", lambda e: fn())
            canvas.tag_bind(key, "<Enter>", lambda e: canvas.config(cursor="hand2"))
            canvas.tag_bind(key, "<Leave>", lambda e: canvas.config(cursor=""))

        button(24, 103, "跳过", close)
        if i:
            button(194, 288, "上一步", lambda: page(i - 1))
        button(
            296,
            415,
            "开始配乐" if i == len(STEPS) - 1 else "下一步  →",
            lambda: page(i + 1),
            True,
        )

    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda e: close())
    win.bind("<Return>", lambda e: page(desk.guide_step + 1))
    win.bind("<Right>", lambda e: page(desk.guide_step + 1))
    win.bind("<Left>", lambda e: page(desk.guide_step - 1))
    win.bind("<space>", lambda e: desk.play())
    page(0)
    win.focus_set()
    return win
