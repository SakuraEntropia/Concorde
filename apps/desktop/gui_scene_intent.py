"""Windowed regression for optional scene analysis and offline whole-score generation."""

import time
import tkinter as tk
from unittest.mock import Mock, patch

import cloud_panel
import local_midi
from main import Desk


def smoke():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    root.geometry("1020x650")

    def labels():
        return {desk.c.itemcget(i, "text") for i in desk.c.find_all() if desk.c.type(i) == "text"}

    try:
        cloud_panel.select_engine(desk, None, "纯规则编配", offline=True)
        root.update()
        assert "拆解建议" in labels() and "00:00" in labels()
        desk.open_intent_card()
        assert desk.pending_intent is None and desk.entry.winfo_ismapped()
        assert "请输入" in desk.status

        text = "写16小节配乐，前10秒有台词别太吵，第14秒反转进鼓"
        desk.entry.insert("1.0", text)
        desk.open_intent_card()
        root.update()
        analysis = desk.pending_intent
        assert analysis and analysis.time_markers == ((10.0, 5), (14.0, 7))
        assert 3 <= len(analysis.suggestions) <= 5
        assert desk.selected_suggestions == {s.id for s in analysis.suggestions if s.default_selected}
        assert not desk.entry.winfo_ismapped() and not desk.submit.winfo_ismapped()
        visible = labels()
        assert {"意图拆解 · 勾选后生成", "00:14 ≈ 第7小节", "返回修改", "按此方案生成"} <= visible
        assert all(s.label in visible and s.theory_tag in visible for s in analysis.suggestions)
        assert "拆解建议" not in visible

        desk.c.focus_force()
        root.update()
        desk.c.event_generate("<Escape>")
        root.update()
        assert desk.pending_intent is None and not desk.selected_suggestions
        assert desk.entry.get("1.0", "end-1c") == text
        assert desk.entry.winfo_ismapped() and desk.submit.winfo_ismapped()

        desk.open_intent_card()
        sid = next(s.id for s in analysis.suggestions if "density" in s.patch)
        assert sid in desk.selected_suggestions
        desk.toggle_suggestion(sid)
        assert sid not in desk.selected_suggestions
        desk.confirm_intent_card()
        assert desk.pending_intent is None
        deadline = time.monotonic() + 15
        while desk.busy and not errors and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        root.update()
        assert not errors and not desk.busy and not desk.preview, (errors, desk.status)
        assert desk.last_run and desk.last_run["model"] is None, desk.message
        inputs = desk.last_run["input"]
        assert inputs["prompt"] == text and inputs["intent"]["density"] == analysis.parsed.density
        assert "休止" in inputs["intent"]["techniques"]
        assert desk.doc["lengthQN"] == 64 and min(n[1] for n in desk.doc["drums"]) == 24
        assert {"00:00", "00:09", "00:18", "拆解建议"} <= labels()
        desk.tempo(12)
        root.update()
        assert "00:08" in labels() and "00:09" not in labels()
        for provider in (local_midi.Client("v3"), Mock(local_midi=False, model="stub")):
            cloud_panel.select_engine(desk, provider, "测试卡点配乐")
            with patch.object(provider, "call", side_effect=AssertionError("unexpected model")) as call:
                desk.c.focus_force()
                root.update()
                desk.c.event_generate("<F8>")
                root.update()
                panel = desk.panel_scene
                assert panel.winfo_ismapped()
                panel.tabs["纪录片"].invoke()
                assert panel.analysis.time_markers == ((12.0, 5), (24.0, 9))
                before = desk.last_run
                panel.buttons["write"].invoke()
                deadline = time.monotonic() + 20
                while panel.generating and not errors and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.02)
                root.update()
                assert not errors and not panel.generating, errors
                assert desk.last_run is not before and desk.last_run["model"] is None, desk.message
                assert desk.bpm == 80 and desk.doc["drums"][0][1] == 32
                assert not any(n[1] < 32 and n[1]+n[2] > 16 for n in desk.doc["upper"])
                assert desk.cloud is provider and not desk.offline and not desk.turns
                call.assert_not_called()
                desk.undo()
        assert not errors, errors
        print("Scene analysis, Escape, F8, offline generation, model isolation, voiceover, drum cue and ruler OK")
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
