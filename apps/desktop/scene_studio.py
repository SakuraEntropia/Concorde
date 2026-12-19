"""Offline scene scoring panel for whole-song arrangement."""
import os
import tkinter as tk
from tkinter import ttk, filedialog
from pathlib import Path
from time import monotonic

from generation_engine import GenerationRequest, RuleEngine, ConcordeMidiEngine
import local_midi
import midi_adapters
from music_ir import MusicIR, marker
from music_render import measurements
from music_theory_catalog import CATALOG
from music_translator import analyze_scene, translate
from performance import PPQ
from scene_controls import (BG, PANEL, UP, MINT, INK, MUTED, RED, FONT, NAMES, SOURCE,
                            Cards, button, label, ruler)
from session import RequestIssue


EXAMPLES = {
    "纪录片": "海岸纪录片，16小节，80 BPM，第12秒开始旁白，第5至8小节主旋律留白，第24秒进鼓。",
    "短剧": "短剧配乐，16小节，108 BPM，前10秒有台词，第14秒突然反转，结尾留悬念。",
    "漫剧": "漫剧配乐，12小节，120 BPM，前6秒有对白，0:08爆发，追逐时紧张。",
    "广告": "广告配乐，8小节，120 BPM，前4秒有旁白，第6秒进鼓，产品特写。",
    "游戏 PV": "游戏PV配乐，16小节，144 BPM，紧张追逐，第10秒进入高潮。",
}

STORIES = {
    "短剧": "女主发现男主一直在骗她，前10秒有对白，第14秒镜头切到戒指，我希望这里突然让人心里一凉，最后留一点悬念。16小节，108 BPM。",
    "漫剧": "前6秒主角被压制，第8秒主角突然觉醒，随后进入激烈战斗，鼓点要有冲击力。120 BPM。",
    "广告": "前4秒有品牌旁白，第6秒产品出现，希望高级、干净、有记忆点，最后Logo出现时干脆收住。",
    "游戏 PV": "开头是废墟和远景，逐渐出现敌人，第10秒进入战斗，第20秒Boss登场，需要压迫感，最后突然黑屏。",
}
PRO_EXAMPLE = "使用半音下行的低音线，弦乐采用 Tremolo，第8小节加入小二度不协和，最后使用 Half Cadence，保留主旋律。"


class SceneWindow(Cards, tk.Toplevel):
    def __init__(self, desk):
        super().__init__(desk.root, bg=BG)
        self.withdraw()
        self.desk = desk
        self.title("Concorde  /  卡点配乐")
        self.transient(desk.root)
        self.minsize(670, 590)
        self.protocol("WM_DELETE_WINDOW", self.hide)
        self.bind("<Escape>", lambda _: self.cancel() if self.generating else self.hide())
        self.bind("<Control-Return>", lambda _: self.generate("full"))
        self.bind("<FocusIn>", lambda e: self.reveal(e.widget))
        self.bind("<MouseWheel>", self.wheel)
        self.bind("<Next>", lambda _: self.scroll.yview_scroll(1, "pages"))
        self.bind("<Prior>", lambda _: self.scroll.yview_scroll(-1, "pages"))
        self.analysis = self.ir = self.plan = self.selected_time = None
        self.loaded = self.last_prompt = None
        self.generating = self.pro = self.show_log = False
        self.opened = set()
        self.drafts = {}
        self.values = {}
        body = tk.Frame(self, bg=BG, padx=20, pady=14)
        body.pack(fill="both", expand=True)
        top = tk.Frame(body, bg=BG)
        top.pack(fill="x")
        label(top, "卡点配乐", 21, INK, True).pack(side="left")
        self.midi_engine = None
        self.engines = ("离线规则", "本地 v3 · 7B", "7B · 卡点主旋律", *midi_adapters.names())
        self.engine = ttk.Combobox(top, values=self.engines, state="readonly", width=18)
        self.engine.current({"1": 1, "cue": 2}.get(os.getenv("CONCORDE_SCENE_7B"), 0))
        self.engine.pack(side="left", padx=8)
        self.abort = button(top, "取消生成", self.cancel)
        self.mode = button(top, "专业模式", self.toggle_mode)
        self.mode.pack(side="right")
        button(top, "导出 IR", self.export_ir).pack(side="right", padx=6)
        self.extra = button(top, "更多示例 ▾", self.more)
        self.extra.pack(side="right")
        tabs = tk.Frame(body, bg=BG)
        tabs.pack(fill="x", pady=(10, 7))
        self.tabs = {}
        for name, prompt in {**EXAMPLES, **STORIES}.items():
            tab = button(tabs, name, lambda p=prompt: self.fill(p))
            tab.pack(side="left", expand=True, fill="x", padx=2, ipady=1)
            self.tabs[name] = tab
        self.input = tk.Text(body, bg=UP, fg=INK, relief="flat", insertbackground=MINT,
                             font=(FONT, -15), wrap="char", height=3, width=55,
                             padx=12, pady=8, spacing2=2, undo=True)
        self.input.pack(fill="x")
        self.input.bind("<<Modified>>", self.changed)
        self.tags = label(body, "", 13, MINT)
        self.tags.pack(fill="x", pady=(7, 4))
        self.timeline = tk.Canvas(body, height=112, bg=PANEL, highlightthickness=0)
        self.timeline.pack(fill="x")
        self.timeline.bind("<Configure>", lambda _: self.redraw())
        self.timeline.bind("<Button-1>", self.locate)
        self.hit = label(body, "", 12, MUTED, wraplength=625, justify="left")
        self.hit.pack(fill="x", pady=(3, 5))
        options = tk.Frame(body, bg=BG)
        options.pack(fill="x", pady=(0, 5))
        self.title_label = label(options, "编配建议", 15, INK, True)
        self.title_label.pack(side="left")
        button(options, "时间与检查", self.toggle_log).pack(side="right")
        button(options, "下一卡点", self.next_marker).pack(side="right", padx=6)
        actions = tk.Frame(body, bg=BG)
        actions.pack(side="bottom", fill="x")
        self.buttons = {}
        for key, text in (("write", "生成到工作台"), ("hit", "试听卡点"), ("full", "生成并试听全曲")):
            btn = button(actions, text, lambda k=key: self.generate(k), key == "full")
            btn.pack(side="left", expand=True, fill="x", padx=2, ipady=4)
            self.buttons[key] = btn
        self.info = label(body, "", 12, MUTED, wraplength=625, justify="left", height=2)
        self.info.pack(side="bottom", fill="x", pady=(0, 4))
        self.params = label(body, "", 13, MINT, wraplength=625, justify="left")
        self.params.pack(side="bottom", fill="x", pady=(6, 1))
        viewport = tk.Frame(body, bg=BG)
        viewport.pack(fill="both", expand=True)
        self.scroll = tk.Canvas(viewport, bg=BG, highlightthickness=0, yscrollincrement=12)
        bar = ttk.Scrollbar(viewport, orient="vertical", command=self.scroll.yview)
        bar.pack(side="right", fill="y")
        self.scroll.pack(side="left", fill="both", expand=True)
        self.scroll.configure(yscrollcommand=bar.set)
        self.cards = tk.Frame(self.scroll, bg=BG)
        frame = self.scroll.create_window(0, 0, anchor="nw", window=self.cards)
        self.cards.bind("<Configure>", lambda _: self.scroll.configure(scrollregion=self.scroll.bbox("all")))
        self.scroll.bind("<Configure>", lambda e: self.scroll.itemconfigure(frame, width=e.width))

    def wheel(self, event):
        if event.widget != self.input and self.cards.winfo_height() > self.scroll.winfo_height():
            self.scroll.yview_scroll(-3 if event.delta > 0 else 3, "units")

    def toggle_mode(self):
        if self.can_rebuild():
            self.pro = not self.pro
            self.mode.configure(text="简洁模式" if self.pro else "专业模式")
            self.rebuild()

    def toggle_log(self):
        if self.can_rebuild():
            self.show_log = not self.show_log
            self.rebuild()
            self.scroll.yview_moveto(0)

    def more(self):
        menu = tk.Menu(self, tearoff=0)
        for name, prompt in {**EXAMPLES, "专业术语": PRO_EXAMPLE}.items():
            menu.add_command(label=name + " · " + prompt[:21] + "…", command=lambda p=prompt: self.fill(p))
        menu.tk_popup(self.extra.winfo_rootx(), self.extra.winfo_rooty() + self.extra.winfo_height())

    def export_ir(self):
        if not self.analysis or not self.can_rebuild():
            return
        try:
            raw = self.ir.to_json()
            name = filedialog.asksaveasfilename(parent=self, initialfile="scene.music-ir.json",
                                               defaultextension=".json", filetypes=[("Music IR", "*.json")])
            if name:
                Path(name).write_text(raw, encoding="utf-8")
                self.info.configure(text="已导出 Music IR（含原文与全部卡片）", fg=MINT)
        except (ValueError, OSError) as exc:
            self.info.configure(text=str(exc), fg=RED)

    def show(self):
        d = self.desk
        current = d.entry.get("1.0", "end-1c").strip()
        if d.scene_ir and self.loaded is not d.scene_ir:
            saved = MusicIR.from_packet(d.scene_ir)
            self.loaded = d.scene_ir
            self.last_prompt = current
            self.fill(saved.raw_text, saved)
        elif not self.ir or current and current != self.last_prompt:
            self.last_prompt = current
            self.fill(current or EXAMPLES["纪录片"])
        elif not self.invalid:
            self.refresh()
        if not self.winfo_ismapped() and self.winfo_width() <= 1:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w, h = min(880, sw-60), max(590, min(775, sh-160, d.root.winfo_height()-54))
            x = max(0, min(sw-w-20, d.root.winfo_rootx() + (d.root.winfo_width()-w)//2))
            y = max(0, min(sh-h-108, d.root.winfo_rooty() + (d.root.winfo_height()-h)//2-26))
            self.geometry(f"{w}x{h}+{x}+{y}")
        self.deiconify()
        self.lift()
        self.grab_set()
        self.input.focus_set()

    def hide(self):
        if not self.generating:
            self.grab_release()
            self.withdraw()
            self.desk.root.lift()
            self.desk.c.focus_set()

    def close_engine(self):
        if self.midi_engine is not None:
            self.midi_engine.close()
            self.midi_engine = None

    def selected_engine(self):
        index = self.engine.current()
        if index < 0:
            raise RequestIssue("请重新选择卡点引擎。")
        if not index:
            self.close_engine()
            return RuleEngine()
        name = self.engines[index] if index > 2 else None
        # Reuse a workbench v3 process without changing the workbench's provider.
        active = self.desk.cloud
        shared = active if (name is None and self.desk.local_model
                              and active.model == local_midi.MODELS["v3"]) else None
        old = self.midi_engine
        if old is None or old.adapter_name != name or (not old.owned and old.client is not shared):
            self.close_engine()
            if self.desk.local_model and shared is None:
                active.close()
            self.midi_engine = ConcordeMidiEngine(name, client=shared)
        self.midi_engine.cue_phrases = index == 2
        return self.midi_engine

    def cancel(self):
        if self.generating and self.desk.busy:
            self.desk.cancel()
            self.info.configure(text="已取消生成，原稿已保留。", fg=MINT)

    def fill(self, text, saved=None):
        if self.generating:
            return
        if self.ir:
            self.drafts[self.ir.raw_text] = self.ir
        if len(self.drafts) > 16:
            self.drafts.pop(next(iter(self.drafts)))
        self.ir = saved or self.drafts.get(text)
        self.selected_time = None
        self.opened.clear()
        self.input.delete("1.0", "end")
        self.input.insert("1.0", text)
        self.input.edit_modified(False)
        self.refresh(saved=saved)
        self.scroll.yview_moveto(0)

    def changed(self, event):
        if self.input.edit_modified():
            self.input.edit_modified(False)
            self.refresh()

    def refresh(self, reset=False, saved=None):
        text = self.input.get("1.0", "end-1c")
        for name, tab in self.tabs.items():
            active = text in (STORIES.get(name), EXAMPLES[name])
            tab.configure(style="Keep.TButton" if active else "Drop.TButton")
        try:
            self.analysis = analyze_scene(text, "配乐", self.desk.bpm)
            self.ir = saved or translate(text, analysis=self.analysis, project=self.desk.doc,
                                         previous=None if reset else self.ir)
        except (RequestIssue, ValueError) as exc:
            self.analysis = self.plan = None
            self.tags.configure(text="请写下画面、时间和情绪")
            self.hit.configure(text="")
            self.params.configure(text="")
            self.info.configure(text=str(exc), fg=RED)
            self.timeline.delete("all")
            for btn in self.buttons.values():
                btn.state(["disabled"])
        self.rebuild()

    def selected(self):
        return set(self.ir.accepted_suggestions)

    def redraw(self):
        if self.analysis and self.plan:
            cues = self.plan.intent.cues if self.plan.intent else self.ir.track_constraints["cues"]
            ruler(self.timeline, self.ir, self.plan.events, self.selected_time, cues)

    def locate(self, event):
        if self.analysis and self.ir.time_markers:
            sec = (event.x-68) * self.ir.seconds / max(1, self.timeline.winfo_width()-92)
            self.selected_time = min((m["target_seconds"] for m in self.ir.time_markers), key=lambda t: abs(t-sec))
            self.describe()

    def next_marker(self):
        if self.analysis and self.ir.time_markers:
            times = [m["target_seconds"] for m in self.ir.time_markers]
            self.selected_time = times[(times.index(self.selected_time)+1) % len(times)] if self.selected_time in times else times[0]
            self.describe()

    def describe(self):
        ir = self.ir
        plan = self.plan = ir.compile()
        active = self.selected()
        self.title_label.configure(text=f"编配建议    {len(active)} / {len(ir.timeline_events)}")
        self.tags.configure(text=f"{ir.scene['type']}    /    {ir.bpm} BPM    ·    {ir.bars} 小节    ·    "
                                 f"4/4    ·    {ir.seconds:.3f} 秒    ·    480 PPQ")
        log = []
        for e in ir.timeline_events:
            c = CATALOG[e["concept_id"]]
            source = SOURCE[e["origin"]]
            if e["source"] != e["origin"]:
                source += " → " + SOURCE[e["source"]]
            scope = "全曲" if c["time_scope"] == "global" else f"{e['start']:.3f} – {e['end']:.3f} s"
            desc = f"{c['audible_effect']}    /    {scope}"
            if self.pro or e["id"] in self.opened:
                desc += f"    ·    {NAMES[e['track']]}    ·    {source}"
            if e["locked"]:
                desc += "    ·    已锁定"
            self.details[e["id"]].configure(text=desc)
            if e["id"] in active:
                log.append(f"{c['name_zh']}  ·  {scope}  ·  {NAMES[e['track']]}  ·  {source}")
        times = [m["target_seconds"] for m in ir.time_markers]
        hits = [e for e in plan.events if e["concept_id"] == "hit_point"]
        if self.selected_time not in times:
            self.selected_time = hits[0]["start"] if hits else times[0] if times else None
        cues = plan.intent.cues if plan.intent else ir.track_constraints["cues"]
        cue = next((n for r, op, n in cues if op == "enter"), None)
        self.focus_bar = cue
        actual = {}
        if self.desk.scene_ir and self.desk.bpm == ir.bpm and self.desk.scene_ir["raw_text"] == ir.raw_text:
            for e in measurements(self.desk.doc, plan):
                if e["actual_tick"] is not None:
                    actual[e["id"]] = e["actual_tick"] * 60 / PPQ / ir.bpm
                    log.append(f"谱面实测  {CATALOG[e['concept_id']]['name_zh']}  {actual[e['id']]:.3f} s")
        hint = "点击时间轴选择卡点，或在原文输入“第 8 秒进鼓”"
        if self.selected_time is not None:
            s = self.selected_time
            m = marker(s, ir.bpm, ir.bars)
            self.focus_bar = m["bar"]
            hint = f"原文 {s:.3f} s    /    第 {m['bar']} 小节  {m['bar_seconds']:.3f} s（{m['deviation']:+.3f} s）"
            for e in hits:
                if e["start"] == s or len(hits) == 1 and e["start"] not in times:
                    hint += f"    /    重音目标 {e['start']:.3f} s · {e['target_tick']} tick"
                    if e["id"] in actual:
                        hint += f"    ·    实测 {actual[e['id']]:.3f} s"
            if not hits and cue:
                self.focus_bar = cue
        self.hit.configure(text=hint)
        self.redraw()
        summary = []
        if plan.intent:
            i = plan.intent
            for name, value in (("密度", i.density), ("留白", i.space), ("明暗", i.light), ("律动", i.timing)):
                if value is not None:
                    summary.append(f"{name} {value}")
            summary.extend(filter(None, [i.tension, *i.techniques, "切分" if i.syncopation else "",
                                         "保留主旋律" if i.keepLead else ""]))
            summary.extend("禁用" + NAMES[r] for r in i.forbidden)
            for r, op, n in i.cues:
                name = {"enter":"进入", "exit":"退出", "muteFirst":"前段静音", "muteBar":"静音"}.get(op, op)
                summary.append(f"{NAMES[r]} {name} · {n}")
                if op == "enter" and self.desk.scene_ir and self.desk.doc[r]:
                    log.append(f"当前工程 {NAMES[r]} 首音  {self.desk.doc[r][0][1]*60/self.desk.bpm:.3f} s")
        summary.append(f"{len(plan.events)} 个时间事件")
        if plan.references:
            summary.append(f"{len(plan.references)} 项不执行")
        self.params.configure(text="   ·   ".join(summary[:8]))
        issues = list(plan.conflicts)
        if self.invalid:
            issues.insert(0, "请修正红色参数")
        log += [f"原文 {m['target_seconds']:.3f} s  →  第 {m['bar']} 小节  {m['bar_seconds']:.3f} s"
                f"（{m['deviation']:+.3f} s）  ·  {m['target_tick']} tick" for m in ir.time_markers]
        self.log.configure(text="\n".join(issues + plan.warnings + log))
        status = issues or plan.warnings
        self.info.configure(text="  ·  ".join(status[:2]) if status else
                            "生成整曲，可撤销。空格暂停，F8 返回。时间轴蓝线为原文，黄色区间为休止。", fg=RED if issues else MUTED)
        for key, btn in self.buttons.items():
            disabled = self.generating or issues or (key == "hit" and not self.focus_bar)
            btn.state(["disabled" if disabled else "!disabled"])

    def generate(self, mode):
        d = self.desk
        if not self.analysis or not self.can_rebuild() or d.busy or d.preview or d.pending_block or d.control:
            return
        try:
            displayed = self.ir.compile().checked()
            confirmed = MusicIR.from_packet(self.ir.packet())
            for e in confirmed.timeline_events:
                confirmed.select(e["id"], e["id"] in self.selected())
            if displayed != confirmed.compile().checked():
                self.ir = confirmed
                self.rebuild()
                self.info.configure(text="确认卡片后全曲参数发生变化，请核对下方摘要，再次点击生成。", fg=RED)
                return
            request = GenerationRequest.from_ir(d.doc, confirmed, modern=d.modern)
            engine = self.selected_engine()
        except ValueError as exc:
            self.info.configure(text=str(exc), fg=RED)
            return
        d.stop()
        self.generating = True
        self.engine.configure(state="disabled")
        self.abort.pack(side="left")
        self.describe()
        self.info.configure(text="正在生成并检查六轨乐谱…", fg=MINT)
        self.input.configure(state="disabled")
        self.scroll.pack_forget()
        self.last_prompt = self.ir.raw_text
        d.entry.delete("1.0", "end")
        d.entry.insert("1.0", self.last_prompt)
        before = d.last_run
        started = monotonic()
        d.send(self.last_prompt, intent=request.intent, scene_request=request, scene_engine=engine)

        def finish():
            if d.busy:
                self.info.configure(text=f"{d.status} · {int(monotonic()-started)} 秒 · 可按 Esc 取消", fg=MINT)
                self.after(120, finish)
                return
            self.generating = False
            self.engine.configure(state="readonly")
            self.abort.pack_forget()
            self.scroll.pack(side="left", fill="both", expand=True)
            self.input.configure(state="normal")
            self.loaded = d.scene_ir
            self.describe()
            if d.preview:
                self.hide()
                return
            if before is d.last_run:
                self.info.configure(text=d.message or d.status, fg=RED)
                return
            self.ir = confirmed
            self.hide()
            d.genre = request.intent.genre
            meta = d.last_run["input"]["generation"]
            label = "离线编配" if meta["model"] is None else self.engine.get() + " · " + meta["sha256"][:8]
            if meta.get("runtime"):
                label += " · " + meta["runtime"]
            d.message = (f"{label} · {meta['elapsed_seconds']:.1f} 秒 · {len(self.plan.events)} 个时间事件"
                         f" · {len(self.plan.references)} 项仅作参考 · F8 查看实测")
            d.head = max(0, (self.focus_bar - 3) * 4) if mode == "hit" and self.focus_bar else 0
            d.head = min(d.head, max(0, d.doc["lengthQN"] - 4))
            d.draw()
            if mode != "write":
                d.play()

        self.after(40, finish)
