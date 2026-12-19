"""Audition transport for the Tk desk. All UI state changes run on the Tk thread."""

import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import audio
import plugin_host
from audio_cache import RenderCache
from change_summary import summaries
from score_diff import ScoreDiff, merge_ranges
from session import ROLES


def monitor_mutes(mutes, solo, changed=None):
    """Mute always wins. The temporary changed-track filter suspends manual solos."""
    allowed = changed if changed is not None else solo or set(ROLES)
    return [m or role not in allowed for m, role in zip(mutes, ROLES)]


def playlist(ranges, head, repeat):
    """A loop switched halfway through plays its tail, then its head, exactly once."""
    for i, (a, b) in enumerate(ranges):
        if a <= head < b:
            parts = [(head, b), *ranges[i + 1 :]]
            if repeat:
                parts.extend(ranges[:i])
                if a < head:
                    parts.append((a, head))
            return tuple(parts)
    return ranges


def position_at(parts, elapsed, bpm, repeat):
    offset = max(0, elapsed) * bpm / 60
    if repeat:
        offset %= sum(b - a for a, b in parts)
    for a, b in parts:
        if offset < b - a:
            return a + offset
        offset -= b - a
    return parts[0][0] if repeat else None


class PreviewEngine:
    """Desk mixin. Uses the existing player, render executor, canvas and score."""

    def init_preview(self):
        self.cache = RenderCache(self.render_pool, self.tmp.name, background=True)
        self.clip_pool = ThreadPoolExecutor(1)
        self.serial = 0
        self.output_slot = 0
        self.hold_original = False
        self.release_timer = None
        self.show_marks = True
        self.reset_monitor()
        self.root.bind("<KeyPress-r>", self.hold_a)
        self.root.bind("<KeyRelease-r>", self.release_a)
        self.root.bind("<FocusOut>", self.lost_focus, add="+")
        for key, action in [
            ("a", lambda: self.compare(True)),
            ("b", lambda: self.compare(False)),
            ("bracketleft", lambda: self.jump(-1)),
            ("bracketright", lambda: self.jump(1)),
        ]:
            self.root.bind(
                "<KeyPress-" + key + ">",
                lambda e, f=action: f() if self.preview else None,
            )

    def reset_monitor(self):
        self.clear_hold()
        self.solo = set()
        self.padding = 0
        self.only_changes = False
        self.range_mode = self.context_range = None
        self.diff = None
        self.descriptions = []
        self.cache.clear()

    def remember_monitor(self):
        # Only the comparison session owns these changes. No project schema change.
        self.previous_view = {
            key: deepcopy(getattr(self, key))
            for key in ("role", "sel", "head", "roll", "span", "splitter",
                        "solo", "mute", "loop", "padding", "show_marks")
        }

    def end_preview(self, restore):
        self.stop()
        self.clear_hold()
        self.only_changes = self.before = False
        self.range_mode = self.context_range = self.diff = None
        self.descriptions = []
        for key, value in self.previous_view.items():
            if restore or key in ("solo", "mute", "loop", "span", "padding"):
                setattr(self, key, value)
        # commit/sync_length will apply the accepted score's own length.
        self.roll.length = self.doc["lengthQN"]
        self.roll.pan()
        self.previous_view = self.preview = self.proposal = None
        self.cache.clear()

    def refresh_changes(self):
        self.diff = ScoreDiff(self.doc, self.preview)
        self.descriptions = summaries(self.diff, self.doc, self.preview)
        if not self.diff.roles:
            self.only_changes = False
            if self.range_mode == "changes":
                self.range_mode = None

    def audition_mutes(self):
        roles = self.diff.roles if self.only_changes and self.diff else None
        return monitor_mutes(self.mute, self.solo, roles)

    def request_mix(self, original):
        score = self.doc if original else self.preview
        return self.cache.request(
            score, self.take_bpm(original), self.audition_mutes(), self.take_rack(original)
        )

    def navigate(self, target):
        if target is None:
            return
        was_playing = self.running
        self.stop()
        t, self.role, note = target
        self.head = t
        self.sel = None
        if self.range_mode == "selection" and not self.span[0] <= t < self.span[1]:
            self.range_mode = None
        self.roll.reveal(t, note)
        if was_playing:
            self.play()
        else:
            self.draw()

    def jump(self, step):
        if self.diff:
            self.navigate(self.diff.target(self.head, self.role, step))

    def locate_track(self, i):
        target = next((p for p in self.diff.targets if p[1] == i), None)
        if target is None:
            self.select_track(i)
            return
        self.navigate(target)

    def mark_mode(self):
        self.show_marks = not self.show_marks
        self.draw()

    def switch_monitor(self):
        if self.running:
            self.stop()
            self.play(resume=True)
        else:
            self.draw()

    def solo_track(self, i):
        self.only_changes = False
        self.solo.symmetric_difference_update({ROLES[i]})
        self.switch_monitor()

    def changed_tracks(self):
        if self.diff and self.diff.roles:
            self.only_changes = not self.only_changes
            self.switch_monitor()

    def muting(self, i):
        self.mute[i] = not self.mute[i]
        self.switch_monitor()

    def toggle_loop(self):
        self.context_range = None
        if self.range_mode:
            self.range_mode = None
            self.loop = True
        else:
            self.loop = not self.loop
        self.switch_monitor()

    def cycle_padding(self):
        self.padding = {0: 1, 1: 2, 2: 0}[self.padding]
        if self.range_mode:
            self.switch_monitor()
        else:
            self.draw()

    def play_ranges(self):
        length = self.roll.length
        if self.range_mode == "selection":
            return merge_ranges((self.span,), length, self.padding)
        if self.range_mode == "changes" and self.diff and self.diff.ranges:
            return merge_ranges(self.diff.ranges, length, self.padding)
        return ((0, length),)

    def loop_region(self, mode):
        if mode == "changes" and not (self.diff and self.diff.ranges):
            return
        turning_off = self.running and self.range_mode == mode
        self.stop()
        if turning_off:
            self.range_mode = None
            self.draw()
            return
        self.range_mode = mode
        self.head = self.play_ranges()[0][0]
        self.play()

    def compare(self, original):
        if not self.preview:
            return
        if self.running and self.before == original:
            return
        # Stop the previous output even if the new clip is still being cut.
        resume = self.running
        self.stop()
        self.before = original
        self.play(resume=resume)

    def clear_hold(self):
        if self.release_timer is not None:
            self.root.after_cancel(self.release_timer)
            self.release_timer = None
        self.hold_original = False

    def hold_a(self, event=None):
        if not self.preview:
            return
        self.clear_hold()
        self.hold_original = True
        self.compare(True)

    def release_a(self, event=None):
        if self.hold_original and self.release_timer is None:
            # Ignore auto-repeat release/press pairs in the same Tk event cycle.
            self.release_timer = self.root.after_idle(self.return_to_b)

    def lost_focus(self, event):
        if self.hold_original:
            self.release_a()

    def return_to_b(self):
        self.release_timer = None
        if self.hold_original:
            self.hold_original = False
            if self.running:
                self.compare(False)
            else:
                self.before = False
                self.draw()

    def rewind(self):
        self.stop()
        self.head = self.play_ranges()[0][0]
        self.draw()

    def stop(self):
        if self.stamp is not None:
            pos = self.current_position()
            if pos is not None:
                self.head = pos
        self.stamp = None
        self.serial += 1
        if self.render_job and self.render_job not in self.cache.jobs.values():
            self.render_job.cancel()
        self.render_job = None
        try:
            self.player.stop()
        except (OSError, RuntimeError, TimeoutError):
            pass
        self.running = False
        if self.status in ("播放中", "准备试听…"):
            self.status = "已暂停"
        if self.head >= self.roll.length:
            self.head = 0

    def current_position(self):
        return position_at(
            self.parts,
            time.monotonic() - self.stamp,
            self.transport_bpm,
            self.repeating,
        )

    def play(self, selection=False, *, resume=False):
        self.composer.listener.stop()
        if self.running:
            self.stop()
            self.draw()
            return
        if not self.preview and not any(self.doc[r] for r in ROLES):
            self.status = "空工程 · 在钢琴窗写音或输入音乐要求"
            self.draw()
            return
        if hasattr(self, "audition"):
            self.key_token = None
            if getattr(self, "key_job", None):
                self.key_job.cancel()
                self.key_job = None
            self.audition.stop()
        # A switch during “听选段” must keep its original end and bar context.
        if selection:
            self.range_mode = None
            self.context_range = audio.context_window(self.span, self.roll.length)
            self.head = self.context_range[0]
        elif not resume or self.range_mode:
            self.context_range = None
        ranges = (self.context_range,) if self.context_range else self.play_ranges()
        self.repeating = bool(self.range_mode or self.loop)
        self.parts = playlist(ranges, self.head, self.repeating)
        self.head = self.parts[0][0]
        self.end_head = ranges[0][0]
        self.transport_bpm = self.active_bpm()
        self.serial += 1
        token = self.serial
        self.running = True
        self.status = "准备试听…"
        path = None
        if self.preview or len(self.parts) > 1:
            self.render_job = self.request_mix(self.before or not self.preview)
            # Warm the other take only after an explicit play request.
            if self.preview:
                self.request_mix(not self.before)
        else:
            # Keep the host's fast windowed render for ordinary selection playback.
            path = Path(self.tmp.name) / "preview.wav"
            start, end = self.parts[0]
            self.render_job = self.render_pool.submit(
                plugin_host.render, path, self.doc, self.bpm, self.audition_mutes(),
                start, self.rack, end,
            )
        if not self.render_job.done():
            self.draw()
        self.await_audio(token, path)

    def await_audio(self, token, path=None):
        if token != self.serial or self.closed:
            return
        job = self.render_job
        if not job.done():
            self.root.after(6, self.await_audio, token, path)
            return
        try:
            result = job.result()
            if path is None:
                # Write the inactive slot only. A cancelled write cannot race
                # the next one because the clip executor has just one worker.
                path = Path(self.tmp.name) / f"audition-{1 - self.output_slot}.wav"
                self.render_job = self.clip_pool.submit(
                    result.write, path, self.transport_bpm, self.parts, self.roll.length
                )
                self.root.after(1, self.await_audio, token, path)
                return
            self.player.start(path, self.repeating)
            self.output_path = path
            self.output_slot = 1 - self.output_slot
        except Exception as exc:  # noqa: BLE001 - report worker failures on the Tk thread
            self.stop()
            self.status = (
                str(exc)[:68]
                if isinstance(exc, plugin_host.PluginError)
                else "无法播放，请检查音频设备。"
            )
            self.draw()
            return
        self.render_job = None
        self.status = "播放中"
        self.stamp = time.monotonic()
        self.draw()
        self.step(token)

    def step(self, token):
        if token != self.serial or self.closed:
            return
        pos = self.current_position()
        if pos is None:
            self.stop()
            self.head = self.end_head
            self.draw()
            return
        # afplay has no loop option. Restart the cached clip without rendering.
        if sys.platform == "darwin" and self.repeating:
            if self.player.player and self.player.player.poll() is not None:
                try:
                    self.player.start(self.output_path, False)
                except (OSError, RuntimeError):
                    self.stop()
                    self.status = "无法播放，请检查音频设备。"
                    self.draw()
                    return
                self.stamp = time.monotonic()
                pos = self.parts[0][0]
        self.head = pos
        if not self.roll.left <= pos < self.roll.right:
            self.roll.pan(dx=math.floor(pos) - self.roll.left)
            self.draw()
        self.update_head()
        self.root.after(25, self.step, token)
