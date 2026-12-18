"""Audition transport for the Tk desk. All UI state changes run on the Tk thread."""

import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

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
        self.cache = RenderCache(self.render_pool, self.tmp.name)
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
        self.solo = set()
        self.padding = 0
        self.only_changes = False
        self.range_mode = None
        self.diff = None
        self.descriptions = []
        self.cache.clear()

    def remember_monitor(self):
        # Snapshot transient controls too. No preview state enters a project file.
        self.previous_view = {
            key: deepcopy(getattr(self, key))
            for key in (
                "role",
                "sel",
                "head",
                "roll",
                "span",
                "solo",
                "range_mode",
                "loop",
                "bpm",
                "mute",
                "splitter",
                "padding",
                "show_marks",
            )
        }
        self.previous_view["rack"] = self.rack

    def end_preview(self, restore):
        self.stop()
        self.clear_hold()
        self.only_changes = self.before = False
        self.diff = None
        self.descriptions = []
        if self.previous_view:
            for key, value in self.previous_view.items():
                if restore or key in (
                    "solo",
                    "mute",
                    "loop",
                    "range_mode",
                    "span",
                    "padding",
                    "bpm",
                    "rack",
                ):
                    setattr(self, key, value)
        self.previous_view = self.preview = self.proposal = None

    def refresh_changes(self):
        self.diff = ScoreDiff(self.doc, self.preview)
        self.descriptions = summaries(self.diff, self.doc, self.preview)
        if not self.diff.roles:
            self.only_changes = False
            if self.range_mode == "changes":
                self.range_mode = None
        self.prewarm()

    def audition_mutes(self):
        roles = self.diff.roles if self.only_changes and self.diff else None
        return monitor_mutes(self.mute, self.solo, roles)

    def prewarm(self):
        if not self.preview:
            return
        flags = self.audition_mutes()
        for score in (self.active(), self.preview if self.before else self.doc):
            self.cache.request(score, self.bpm, flags, self.rack)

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

    def toggle_part(self, role):
        if not self.preview:
            return
        was_playing = self.running
        self.stop()
        source = self.proposal if self.preview[role] == self.doc[role] else self.doc
        # The previous mix may still be rendering in a worker.
        self.preview = {**self.preview, role: source[role]}
        if role == "keys":
            self.preview["harmony"] = source["harmony"]
        self.clear_hold()
        self.before = False
        self.refresh_changes()
        self.status = "已更新 B 版"
        self.select_track(ROLES.index(role))
        if was_playing:
            self.play()

    def switch_monitor(self):
        playing = self.running
        self.stop()
        if playing:
            self.play()
        else:
            self.draw()
        self.prewarm()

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
        length = self.doc["lengthQN"]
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
        replace = False
        if self.stamp is not None and sys.platform == "win32":
            score = self.doc if original else self.preview
            job = self.cache.request(score, self.bpm, self.audition_mutes(), self.rack)
            replace = job.done() and not job.cancelled() and not job.exception()
        self.stop(keep_output=replace)
        self.before = original
        self.play()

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

    def stop(self, keep_output=False):
        if self.stamp is not None:
            pos = self.current_position()
            if pos is not None:
                self.head = pos
        self.stamp = None
        self.serial += 1
        self.render_job = None
        if not keep_output:
            try:
                self.player.stop()
            except (OSError, RuntimeError, TimeoutError):
                pass
        self.running = False
        if self.status in ("播放中", "准备试听…"):
            self.status = "已暂停"
        if self.head >= self.doc["lengthQN"]:
            self.head = 0

    def current_position(self):
        return position_at(
            self.parts,
            time.monotonic() - self.stamp,
            self.transport_bpm,
            self.repeating,
        )

    def play(self):
        if self.running:
            self.stop()
            self.draw()
            return
        ranges = self.play_ranges()
        self.repeating = bool(self.range_mode or self.loop)
        self.parts = playlist(ranges, self.head, self.repeating)
        self.head = self.parts[0][0]
        self.transport_bpm = self.bpm
        self.serial += 1
        token = self.serial
        self.running = True
        self.status = "准备试听…"
        self.render_job = self.cache.request(
            self.active(), self.bpm, self.audition_mutes(), self.rack
        )
        # A full Tk canvas redraw can cost more than the actual sound switch.
        # On a cache hit defer painting until the PCM is handed to the player.
        if not self.render_job.done():
            self.draw()
        self.await_audio(token)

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
                    result.write, path, self.bpm, self.parts
                )
                self.root.after(1, self.await_audio, token, path)
                return
            self.player.start(path, self.repeating)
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
            self.rewind()
            return
        # afplay has no loop option. Restart the cached clip without rendering.
        if sys.platform == "darwin" and self.repeating:
            if self.player.player and self.player.player.poll() is not None:
                path = Path(self.tmp.name) / f"audition-{self.output_slot}.wav"
                self.player.start(path, False)
                self.stamp = time.monotonic()
                pos = self.parts[0][0]
        self.head = pos
        if not self.roll.left <= pos < self.roll.right:
            self.roll.pan(dx=math.floor(pos) - self.roll.left)
            self.draw()
        self.update_head()
        self.root.after(25, self.step, token)
