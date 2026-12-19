"""Choose a local model, the rule engine or an explicitly enabled cloud service."""

import tkinter as tk
import vault
import local_midi
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor
from api_provider import Client, MODELS
from session import RequestIssue


def dialog(parent, title):
    w = tk.Toplevel(parent)
    w.title(title)
    w.transient(parent)
    w.resizable(False, False)
    box = ttk.Frame(w, padding=22)
    box.pack(fill="both", expand=True)
    box.columnconfigure(0, weight=1)
    w.grab_set()
    w.bind("<Escape>", lambda e: w.destroy())
    return w, box


def place(w, entry):
    w.update_idletasks()
    p = w.master
    x = p.winfo_rootx() + (p.winfo_width() - w.winfo_reqwidth()) // 2
    y = p.winfo_rooty() + (p.winfo_height() - w.winfo_reqheight()) // 2
    w.geometry(f"+{max(0,x)}+{max(0,y)}")
    entry.focus_set()


def select_engine(desk, client, status, *, offline=False):
    # Never forward prior local conversations when opting in to a remote model.
    if desk.local_model and desk.cloud is not client:
        desk.cloud.close()
    if desk.local_model != getattr(client, "local_midi", False) or desk.offline != offline:
        desk.turns.clear()
        desk.turn_log.clear()
        desk.history = ""
    desk.critic = False
    desk.offline = offline
    desk.cloud = client
    desk.status = status
    desk.message = client.setup_hint() if desk.local_model and not client.ready() else ""
    desk.draw()


def settings(desk, parent=None, resume=None):
    if desk.busy or desk.preview:
        return
    parent = parent or desk.root
    w, b = dialog(parent, "Concorde  /  模型设置")
    pool = ThreadPoolExecutor(1)
    local = desk.cloud if desk.local_model else local_midi.Client()
    remote = desk.cloud if not desk.local_model else None
    ttk.Label(b, text="Concorde MIDI   /   本地", font=("", 16, "bold")).grid(sticky="w")
    ttk.Label(
        b, text="本机创作、选区改写与模型建议。无需 API Key。v2 仅供非商业研究。\n"
        + local.setup_hint(), wraplength=455,
    ).grid(sticky="w", pady=8)
    engines = ttk.Frame(b)
    engines.grid(sticky="ew", pady=(0, 12))
    for version in ("v3", "v2"):
        client = local if local.version == version else local_midi.Client(version=version)
        label = client.model + ("" if client.ready() else " · 待配置")
        ttk.Button(
            engines, text=label, command=lambda c=client: choose(c)
        ).pack(side="left", padx=(0, 6))
    ttk.Button(
        engines, text="纯规则编配", command=lambda: choose(None)
    ).pack(side="left")
    ttk.Separator(b).grid(sticky="ew")
    ttk.Label(b, text="云端作曲   /   API Key", font=("", 14, "bold")).grid(sticky="w", pady=(12, 0))
    ttk.Label(
        b,
        text="使用自己的 DeepSeek API Key。生成时发送指令、乐谱和最近六轮采纳对话，不发送音频、插件或工程路径。每次至多四次计费请求。",
        wraplength=455,
    ).grid(sticky="w", pady=10)
    key = ttk.Entry(b, show="●", width=48, exportselection=False)
    key.grid(sticky="ew")
    model = ttk.Combobox(b, values=("快速", "专业"), state="readonly")
    model.current(MODELS.index(remote.model) if remote and remote.model in MODELS else 0)
    model.grid(sticky="ew", pady=10)
    critic = tk.BooleanVar(w, desk.critic)
    ttk.Checkbutton(b, text="独立音乐评论 · 单独评阅候选，最多额外计费一次",
                    variable=critic).grid(sticky="w", pady=(0, 8))
    remember = None
    if vault.SUPPORTED:
        remember = ttk.Checkbutton(b, text="保存到 Mac 钥匙串，用于下次手动连接")
        remember.state(["selected" if desk.remembered else "!selected"])
        remember.grid(sticky="w", pady=(0, 10))
        ttk.Button(b, text="使用钥匙串连接", command=lambda: saved()).grid(sticky="w", pady=(0, 8))
    status = ttk.Label(
        b,
        text=(
            "当前已连接。可输入新 Key 替换。"
            if remote
            else ("正在使用 " + local.model + "。" if desk.local_model else "输入 Key 后验证模型列表。")
        ),
    )
    status.grid(sticky="w")
    actions = ttk.Frame(b)
    actions.grid(sticky="ew", pady=(18, 0))

    def choose(client):
        select_engine(
            desk, client, client.model if client else "本次会话使用纯规则编配",
            offline=client is None,
        )
        w.destroy()
        if resume:
            desk.root.after_idle(resume)

    def saved():
        try:
            client = vault.access()
        except (OSError, ValueError, TypeError):
            client = None
        if not client:
            status.configure(text="未找到可用的云端凭据。")
            return
        remember.state(["selected"])
        finish(client)

    def finish(client):
        keep = bool(client and remember and remember.instate(["selected"]))
        try:
            if keep:
                vault.access("save", client)
            elif desk.remembered or (not client and vault.SUPPORTED):
                vault.access("delete")
        except OSError:
            status.configure(text="钥匙串不可用，请检查系统权限。")
            key.configure(state="normal")
            button.configure(state="normal")
            model.configure(state="readonly")
            return
        desk.remembered = keep
        if client:
            select_engine(desk, client, "云端 AI 已连接")
            desk.critic = critic.get()
        else:
            select_engine(desk, local, "已清除 Key · " + local.model)
        w.destroy()
        if client and resume:
            desk.root.after_idle(resume)

    def verify():
        if str(button["state"]) == "disabled":
            return
        try:
            client = Client(
                key.get().strip() or getattr(remote, "key", ""),
                MODELS[model.current()],
            )
        except RequestIssue as e:
            status.configure(text=str(e))
            return
        key.delete(0, "end")
        key.configure(state="disabled")
        model.configure(state="disabled")
        button.configure(state="disabled")
        status.configure(text="正在验证…")
        future = pool.submit(client.call)

        def poll():
            if not future.done():
                w.after(80, poll)
                return
            try:
                future.result()
            except Exception as err:
                status.configure(
                    text=str(err) if isinstance(err, RequestIssue) else "无法验证连接。"
                )
                key.configure(state="normal")
                model.configure(state="readonly")
                button.configure(state="normal")
                key.focus_set()
            else:
                finish(client)

        poll()

    ttk.Button(actions, text="清除并断开", command=lambda: finish(None)).pack(
        side="left"
    )
    button = ttk.Button(actions, text="验证并连接", command=verify)
    button.pack(side="right")
    ttk.Button(actions, text="取消", command=w.destroy).pack(side="right", padx=8)
    w.bind("<Return>", lambda e: verify())
    w.bind(
        "<Destroy>",
        lambda e: (
            pool.shutdown(wait=False, cancel_futures=True) if e.widget is w else None
        ),
    )
    place(w, key)
    if parent != desk.root:
        parent.wait_window(w)
        if parent.winfo_exists():
            parent.grab_set()


def score_code(desk):
    """One event per selectable source line. Capture IDs, never parse canvas geometry."""
    if desk.busy or desk.preview:
        return
    from session import ROLES
    from arrangement import LABELS

    role = ROLES[desk.role]
    notes = desk.doc[role]
    if not notes:
        desk.message = "这条轨道还没有音符。请先选择有音符的轨道。"
        desk.draw()
        return
    w, b = dialog(desk.root, "Concorde  /  乐谱代码")
    ttk.Label(
        b, text=LABELS[desk.role] + "   ·   选中几行，写下改法", font=("", 16, "bold")
    ).grid(sticky="w")
    ttk.Label(
        b, text="按整行修改。未选事件与锁定音保持原样。起拍从 0 计算，单位为四分音符。"
    ).grid(sticky="w", pady=7)
    area = ttk.Frame(b)
    area.grid(sticky="ew")
    code = tk.Text(
        area,
        width=67,
        height=15,
        wrap="none",
        font="TkFixedFont",
        bg="#171a20",
        fg="#e2e5ea",
        selectbackground="#23645e",
        inactiveselectbackground="#245e63",
        exportselection=False,
        padx=9,
        pady=9,
    )
    bar = ttk.Scrollbar(area, orient="vertical", command=code.yview)
    code.configure(yscrollcommand=bar.set)
    code.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    locked = {l["id"] for l in desk.doc["locks"]}
    first = None
    for i, (ident, t, d, p, v, _) in enumerate(notes, 1):
        code.insert(
            "end",
            f"{i:03}  {'LOCK' if ident in locked else 'note'}  at {t:7.3f}  dur {d:5.3f}  pitch {p:>2}  vel {v:>3}\n",
        )
        if (
            desk.span != (0, desk.doc["lengthQN"])
            and desk.span[0] <= t
            and t + d <= desk.span[1]
        ):
            code.tag_add("sel", f"{i}.0", f"{i+1}.0")
            first = first or i
    code.configure(state="disabled")
    if first:
        code.see(f"{first}.0")
    prompt = ttk.Entry(b)
    prompt.grid(sticky="ew", pady=9)
    label = ttk.Label(b, text="例如　把选中的音改成一句轻一点的回答。")
    label.grid(sticky="w")

    def submit(suggest=False):
        if not desk.cloud:
            settings(desk, w)
            if not desk.cloud:
                return
        if not code.tag_ranges("sel") or (not suggest and not prompt.get().strip()):
            label.configure(text="请框选乐谱。" if suggest else "请框选乐谱并填写修改要求。")
            return
        lo = int(code.index("sel.first").split(".")[0]) - 1
        hi = int(code.index("sel.last -1c").split(".")[0])
        rows = [n for n in notes[lo:hi] if n[0] not in locked and not n[5]]
        if not rows:
            label.configure(text="选区内没有可修改的音符。")
            return
        value = prompt.get().strip()
        w.destroy()
        desk.span = (
            int(min(n[1] for n in rows)),
            int(-(-max(n[1] + n[2] for n in rows) // 1)),
        )
        bounds = (min(n[1] for n in rows), max(n[1] + n[2] for n in rows))
        desk.send(value, block=({n[0] for n in rows}, bounds), suggest=suggest)

    actions = ttk.Frame(b)
    actions.grid(sticky="ew", pady=(9, 0))
    ttk.Button(actions, text="取消", command=w.destroy).pack(side="left")
    if desk.local_model:
        ttk.Button(actions, text="模型建议", command=lambda: submit(True)).pack(side="left", padx=8)
    ttk.Button(actions, text="只改选中代码  ↵", command=submit).pack(side="right")
    prompt.bind("<Return>", lambda e: submit())
    place(w, code)


def autoconnect(desk, show=False):
    try:
        client = vault.access()
    except (ValueError, TypeError, OSError):
        desk.status = "无法读取钥匙串，请重新连接"
        client = None
    if client:
        desk.remembered = True
        select_engine(desk, client, "云端作曲 · 已载入凭证")
    elif show:
        settings(desk)
