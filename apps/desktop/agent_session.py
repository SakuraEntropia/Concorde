"""Tk orchestration of compose, preview, acceptance, cancellation and undo boundaries."""

from queue import SimpleQueue
import threading

from arrangement import LABELS as TRACKS
import cloud_panel
import deepseek
from performance import PPQ
import harness_replay
import orchestra
import score_agent
import semantic_intent
from selection_panel import selection_menu
from session import ROLES as NAMES, RequestIssue
from song_form import AUTO


def _generate_scene(request, engine, previous, cancel, progress):
    if engine is None:
        from generation_engine import RuleEngine
        engine = RuleEngine()
    result = engine.generate(request, previous=previous, cancel=cancel, progress=progress)
    return result.edit, result.run


class AgentSession:
    selection_menu = selection_menu

    def focus(self):
        if self.pending_intent:
            self.cancel_intent_card()
            return
        if not self.preview and not self.busy:
            role = NAMES[self.role]
            span = self.span
            if self.sel:
                n = next((n for n in self.doc[role] if n[0] == self.sel), None)
                if not n:
                    return
                end = round((n[1]+n[2])*PPQ)/PPQ
                span = (n[1], end if self.local_model else max(end, 4*(1+int(n[1]//4))))
            try:
                region = score_agent.select(self.doc, role, span, self.protected,
                                            {self.sel} if self.sel else None)
                if not region.ids and not region.blocked and span == (0, self.doc["lengthQN"]):
                    self.all()
                    self.entry.focus_set()
                    return
                self.pending_block = region.block()
            except RequestIssue as exc:
                self.pending_block = None
                self.status = str(exc)
                self.draw()
                return
            self.inline = True
            self.draw()
            self.entry.focus_set()
            self.entry.see("insert")

    def toggle_part(self, role):
        if self.manager:
            return
        if not self.preview or self.preview["lengthQN"] != self.doc["lengthQN"]:
            return
        playing = self.running
        self.stop()
        self.clear_hold()
        source = self.proposal if self.preview[role] == self.doc[role] else self.doc
        self.preview = {**self.preview, role: source[role]}
        if role == "keys":
            self.preview["harmony"] = source["harmony"]
        self.before = False
        self.refresh_changes()
        self.select_track(NAMES.index(role))
        self.status = "已更新 B 版"
        if self.proposal_contract:
            self.checks = self.proposal_contract.checks(self.doc, self.preview, bpm=self.active_bpm())
            problem = next((x for x in self.checks if x.problem), None)
            if problem:
                self.status = "当前组合未满足要求 · 请查看冲突"
                self.message = problem.problem
            else:
                self.message = "已更新组合，可试听或采纳。"
        if playing:
            self.play(resume=True)
        else:
            self.draw()

    def prompt(self, text):
        if self.preview or self.busy:
            return
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", text)
        self.send(text)

    def selected_block(self):
        role = NAMES[self.role]
        span, ids = self.span, None
        if self.sel:
            note = next((row for row in self.doc[role] if row[0] == self.sel), None)
            if not note or note[5] or self.locked(self.sel):
                raise RequestIssue("所选音符已锁定、连音或失效，请重新选择。")
            span = (note[1], round((note[1] + note[2])*PPQ)/PPQ)
            ids = {self.sel}
        return score_agent.select(self.doc, role, span, self.protected, ids).block()

    def suggest(self):
        self.send(suggest=True)

    def local_request(self, value, block, suggest, populated):
        """Bind free-form local requests without widening an explicit event selection."""
        control = self.control
        suggest = suggest or any(
            word in value.lower() for word in ("建议", "怎么改好", "如何改进", "suggest")
        )
        if suggest:
            if not populated:
                return value or "给我一个配乐起稿建议", None, 0, True
            value = value or "给这条轨道一些建议"
        local_scope = any(
            word in value for word in (
                "选区", "选中", "这个音", "这几个音", "当前轨", "这条轨", "这一轨", "这段"
            )
        )
        note_edit = self.sel and any(
            word in value for word in (
                "移", "升高", "降低", "拉长", "缩短", "提前", "延后", "推迟", "力度", "音高",
                "轻一点", "换个音", "重一点", "改成", "延长", "柔和",
            )
        )
        if block is None and (suggest or local_scope or note_edit or (control == 100 and self.sel)):
            block = self.selected_block()
        return value, block, control, suggest

    def send(self, text=None, *, shape=None, block=None, intent=None, suggest=False,
             rules_only=False, scene_request=None, scene_engine=None):
        if self.preview or self.busy or self.pending_intent:
            return
        # F8 generates an offline cue without changing the selected provider.
        scene = scene_request is not None
        client = None if rules_only or scene else self.cloud
        local = getattr(client, "local_midi", False) is True
        # The ruler selects playback. Only an explicit block narrows ordinary chat.
        value = (text if text is not None else self.entry.get("1.0", "end-1c")).strip()
        semantic = isinstance(intent, semantic_intent.Document)
        control = self.control
        populated = any(self.doc[r] for r in NAMES)
        if self.pending_block and block is None:
            block = self.pending_block
        if local:
            if shape is None and intent is None:
                try:
                    value, block, control, suggest = self.local_request(
                        value, block, suggest, populated
                    )
                except RequestIssue as exc:
                    self.status = str(exc)
                    self.draw()
                    return
        elif suggest:
            self.status = "请先切换到本地 MIDI 模型"
            self.draw()
            return
        if not control and not block and self.composer.locked and not semantic:
            self.composer.open()
            self.status = "已有锁定要求，请按确认意图生成，或先解锁再直接生成"
            self.draw()
            return
        if not value and shape is None and not semantic:
            self.status = "先输入音乐要求"
            self.entry.focus_set()
            self.draw()
            return
        if block is not None:
            try:
                region = score_agent.select(self.doc, NAMES[self.role], block[1], self.protected, block[0])
                block = region.block()
            except RequestIssue as exc:
                self.status = str(exc)
                self.draw()
                return
        if local and not client.ready():
            self.status = "本地模型待配置"
            self.message = client.setup_hint()
            self.draw()
            return
        if not client and not (self.offline or rules_only or scene):
            cloud_panel.settings(
                self, resume=lambda: self.send(text, shape=shape, block=block, intent=intent)
            )
            return
        if block and not client:
            self.status = "局部改写需要连接 AI"
            self.draw()
            return
        self._separate_prompt = text is not None and block is not None
        self.pending_block = None
        self.history = intent.compile().request if semantic else value
        if (
            not self.control
            and not self.history
            and (shape or self.doc.get("shape") or self.doc.get("automation"))
        ):
            self.history = self.doc["genre"] if self.genre == AUTO else self.genre
        self.inline = False
        self.c.focus_set()
        self.busy = True
        self.checks = ()
        self.status = "正在改写…" if control or block else "正在配乐…"
        self.message = ""
        self.draw()
        original = self.doc
        self.cancel_cloud = threading.Event()
        self.progress = SimpleQueue()
        if client:
            self.status = "理解创作意图…"
            self.draw()
        if scene:
            f = self.pool.submit(_generate_scene, scene_request, scene_engine,
                                 self.last_run, self.cancel_cloud, self.progress)
        else:
            f = self.pool.submit(
                harness_replay.record,
                client,
                original if shape is None else dict(original, shape=shape),
                self.history,
                NAMES[self.role],
                block[1] if block else self.span,
                self.modern,
                control,
                self.genre if intent is None or semantic else intent.genre,
                self.bpm,
                self.cancel_cloud,
                block[0] if block else None,
                self.turns[-6:],
                self.progress,
                intent=intent,
                previous=self.last_run if shape is None else None,
                critic=bool(client and self.critic and not local), suggest=suggest,
            )
        self.future = f

        def done():
            if self.closed or self.future is not f:
                return
            if not f.done():
                if not self.progress.empty():
                    self.status = self.progress.get()
                    self.draw()
                self.root.after(40, done)
                return
            self.busy = False
            self.future = None
            try:
                edit, run = f.result()
            except RequestIssue as ex:
                self.pending_block = block
                self.checks = getattr(ex, "checks", ())
                self.message = str(ex)
                self.status = "原稿已保留"
            except Exception as exc:
                self.pending_block = block
                self.message = (f"卡点生成失败（{type(exc).__name__}），请检查本地引擎后重试。"
                                if scene else "暂时无法完成这次改写。请稍后重试。")
                self.status = "原稿已保留"
            else:
                if (original != self.doc or block is not None and region.role != NAMES[self.role]
                        or any(edit.score[r] != original[r] for r in self.protected)):
                    self.status = "乐谱已更改，请重新提交"
                    self.draw()
                    return
                self.stop()
                self.remember_monitor()
                self.role = NAMES.index(edit.role)
                self.sel = None
                self.before = False
                self.plan = getattr(edit, "plan", None) or {}
                self.pending_run = run
                self.pending_suggestion = suggest
                self.proposal = edit.score
                self.preview = self.proposal.copy()
                self.proposal_contract = getattr(edit, "contract", None)
                self.checks = getattr(edit, "checks", ())
                if block:
                    self.span = block[1]
                self.message = edit.summary
                if block and not local:
                    self.message = f"仅改{TRACKS[self.role]}所选片段，其余音符已保护。"
                self.head = self.span[0] if self.control or block else 0
                if (
                    not control and not block and not suggest
                    and (not populated if local else
                         not client or (not self.turns and not self.path))
                ):
                    self.span = (0, self.doc["lengthQN"])
                    self.role = (
                        next((i for i, r in enumerate(NAMES) if edit.score[r]), 0)
                        if client
                        else 1
                    )
                    self.fit(False)
                    self.accept()
                    if not self.preview:
                        return
                self.refresh_changes()
                self.roll.length = self.diff.length
                if self.preview["lengthQN"] != original["lengthQN"]:
                    self.span = (0, self.diff.length)
                if self.diff.targets:
                    self.head, self.role, note = self.diff.targets[0]
                    self.fit(False)
                    self.roll.reveal(self.head, note)
                if not any(x.problem for x in self.checks):
                    self.status = "改稿待确认"
            self.draw()

        done()

    def accept(self):
        if not self.preview:
            return
        if self.manager:
            return self.accept_candidate()
        candidate = self.preview
        bpm = self.take_bpm(False)
        scene_ir = self.pending_run["input"].get("music_ir") if self.pending_run else None
        changed = (candidate != self.doc or bpm != self.bpm
                   or scene_ir is not None and scene_ir != self.scene_ir)
        contract = getattr(self, "proposal_contract", None)
        used_model = self.pending_run and self.pending_run.get("model") is not None
        offline_song = (scene_ir is not None or not used_model) and not self.control
        try:
            if contract:
                self.checks = contract.verify(self.doc, candidate, bpm=bpm)
            if used_model and self.local_model and changed:
                deepseek.validate(candidate)
            if changed or offline_song:
                self.last_run = harness_replay.accepted(
                    self.pending_run, self.proposal, candidate
                )
        except ValueError as exc:
            self.checks = getattr(exc, "checks", ())
            self.status = "当前组合与保护范围冲突，请重新选择音轨"
            self.message = next((x.problem for x in self.checks if x.problem),
                                "组合后的工程无效，请切回改稿或放弃本次修改。")
            self.draw()
            return
        self.pending_run = None
        self.end_preview(restore=False)
        self.c.focus_set()
        if not changed:
            self.stop()
            self.status = self.message = "已复现当前乐谱" if offline_song else "已保留所有原轨"
            self.draw()
            return
        summary = self.message
        self.message = (
            "已采纳所选轨道，可撤销。"
            if self.control
            else ("AI · " if used_model else "")
            + f"写好了，共 {candidate['lengthQN'] // 4} 小节。按空格听听。"
        )
        self.head = self.span[0]
        if used_model and scene_ir is None:
            changed = "、".join(
                TRACKS[i] for i, r in enumerate(NAMES) if candidate[r] != self.doc[r]
            )
            if changed:
                self.message = f"已改{changed} · 可撤销"
            if self.pending_suggestion:
                self.message = summary
            elif getattr(self, "plan", {}).get("motif"):
                self.message = self.plan["motif"]
            self.turns.append((self.history, self.message))
            # A right-click instruction can coexist with an unrelated chat draft.
            if self.entry.get("1.0", "end-1c").strip() == self.history or not self._separate_prompt:
                self.entry.delete("1.0", "end")
                self.entry.edit_reset()
        rack = orchestra.arrange(
            self.rack, candidate, getattr(self, "plan", {}).get("patches", {})
        )
        self.commit(candidate, self.message, rack, bpm=bpm, version="采纳改稿",
                    **({"scene_ir": scene_ir} if scene_ir is not None else {}))
        self.programs.pop(id(candidate), None)

    def cancel(self):
        if self.pending_intent:
            self.cancel_intent_card()
            return
        if self.composer.visible and not self.busy and not self.preview:
            self.composer.hide()
            return
        if not self.busy and self.pending_lane is not None:
            self.pending_lane = self.drag = None
            self.draw()
            return
        if self.inline:
            self.pending_block = None
            self.inline = False
            self.c.focus_set()
            self.draw()
            return
        if not self.busy and self.preview is None:
            return
        if self.cancel_cloud:
            self.cancel_cloud.set()
        if self.future:
            self.future.cancel()
        self.future = None
        self.busy = self.before = False
        self.pending_run = None
        if self.previous_view:
            self.end_preview(restore=True)
        self.checks = ()
        self.status = "已放弃改稿，保留原版"
        self.message = self.status
        self.c.focus_set()
        self.draw()
