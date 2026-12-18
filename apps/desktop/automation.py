"""Sparse, song-relative automation. The note grid stays editable and dry."""

from bisect import bisect_right
from copy import deepcopy

LANES = {"tension": "张力", "motif": "动机"}
COLORS = {"tension": "#7de3c2", "motif": "#c7afff"}
NEUTRAL = [[0, 50], [1, 50]]


def validate(auto):
    if not isinstance(auto, dict) or not set(auto) <= set(LANES):
        raise ValueError("Invalid automation")
    for lane in auto.values():
        if (
            not isinstance(lane, dict)
            or set(lane) != {"enabled", "points"}
            or type(lane["enabled"]) is not bool
        ):
            raise ValueError("Invalid lane")
        pts = lane["points"]
        if not isinstance(pts, list) or not 2 <= len(pts) <= 1025:
            raise ValueError("Invalid nodes")
        last = -1
        for point in pts:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("Invalid node")
            x, y = point
            if not (
                type(x) in (int, float)
                and 0 <= x <= 1
                and x > last
                and type(y) is int
                and 0 <= y <= 100
            ):
                raise ValueError("Invalid automation coordinate")
            last = x
        if pts[0][0] != 0 or pts[-1][0] != 1:
            raise ValueError("Missing endpoints")


def lane(doc, key):
    data = doc.get("automation", {}).get(key)
    if data:
        return data
    old = doc.get("shape", {}).get("curve") if key == "tension" else None
    return {
        "enabled": True,
        "points": [[i / 64, y] for i, y in enumerate(old)] if old else [],
    }


def save_lane(doc, key, value):
    d = deepcopy(doc)
    if key == "tension" and d.get("shape"):
        d["shape"]["curve"] = []
    lanes = d.setdefault("automation", {})
    if value["points"]:
        lanes[key] = deepcopy(value)
    else:
        lanes.pop(key, None)
    if not lanes:
        d.pop("automation")
    return d


def read(points, x):
    if not points:
        return 50
    i = bisect_right(points, x, key=lambda p: p[0])
    if i == 0:
        return points[0][1]
    if i == len(points):
        return points[-1][1]
    a, u = points[i - 1]
    b, v = points[i]
    return round(u + (v - u) * (x - a) / (b - a))


def enabled(doc, key):
    data = doc.get("automation", {}).get(key, {})
    return data["points"] if data.get("enabled") else []


def note_transform(doc, role):
    """Sample at the attack, before humanization. Pitch and velocity locks are independent."""
    tension = enabled(doc, "tension")
    motif = enabled(doc, "motif") if role == "upper" else []
    locks = {(x["id"], x["field"]) for x in doc.get("locks", [])}

    def render(n):
        out = n.copy()
        if not tension and not motif:
            return out
        x = n[1] / doc["lengthQN"]
        if tension and (n[0], "velocity") not in locks:
            out[4] = min(127, max(1, n[4] + round((read(tension, x) - 50) * 0.55)))
        if motif and (n[0], "pitch") not in locks:
            steps = round((read(motif, x) - 50) * 7 / 50)
            if steps:
                key = (
                    7
                    if any(a <= n[1] < b for a, b, _ in doc.get("keyAreas", []))
                    else 0
                )
                scale = (0, 2, 4, 5, 7, 9, 11)
                # Preserve chromatic inflection relative to the preceding scale degree.
                octave, pc = divmod(n[3] - key, 12)
                degree = bisect_right(scale, pc) - 1
                shift, dst = divmod(degree + steps, 7)
                pitch = key + 12 * (octave + shift) + scale[dst] + pc - scale[degree]
                out[3] = min(84, max(36, pitch))
        return out

    return render


def pencil(points, start, end):
    (a, u), (b, v) = sorted((start, end))
    if a == b:
        u = v = end[1]
    # Keep the outside of a stroke and both boundaries. Drop obsolete nodes inside.
    return (
        [p for p in points if p[0] < a]
        + [[a, u]]
        + ([[b, v]] if a != b else [])
        + [p for p in points if p[0] > b]
    )


class AutomationLane:
    auto_key = "tension"
    auto_open = True
    pencil_mode = False
    pending_lane = None

    def current_lane(self):
        return self.pending_lane or lane(self.doc, self.auto_key)

    def choose_lane(self, key):
        self.auto_key = key
        self.auto_open = True
        self.draw()

    def set_lane(self, value):
        if self.preview or self.busy:
            return
        d = save_lane(self.doc, self.auto_key, value)
        if d != self.doc:
            validate(d.get("automation", {}))
            self.commit(d, LANES[self.auto_key] + "自动化已更新 · 空格试听")
        else:
            self.draw()

    def bypass_lane(self):
        item = self.current_lane()
        if item["points"]:
            self.set_lane(dict(item, enabled=not item["enabled"]))

    def toggle_lane(self):
        self.auto_open = not self.auto_open
        self.draw()

    def toggle_tool(self):
        self.pencil_mode = not self.pencil_mode
        self.draw()

    def draw_automation(self):
        y = self.track_end
        L, S = self.left, self.split
        c = self.c
        key = self.auto_key
        item = self.current_lane()
        enabled_now = item["enabled"]
        color = COLORS[key] if enabled_now else "#8b92a0"
        self.rect(0, y, S, self.divider - y, "#1a1e26")
        self.button(
            7,
            y + 4,
            25,
            21,
            "−" if self.auto_open else "+",
            self.toggle_lane,
            "#303643",
            color,
        )
        for j, k in enumerate(LANES):
            self.button(
                36 + 51 * j,
                y + 4,
                47,
                21,
                LANES[k],
                lambda k=k: self.choose_lane(k),
                "#373e50" if k == key else "#242934",
                COLORS[k] if k == key else "#9ba2af",
                11,
            )
        if not self.auto_open:
            self.txt(L + 5, y + 14, "自动化已折叠 · 点左侧 + 展开", "#9ba2af", 11)
            return
        self.button(
            7,
            y + 31,
            61,
            21,
            "连画" if self.pencil_mode else "节点",
            self.toggle_tool,
            "#303643",
            color,
            11,
        )
        self.button(
            74,
            y + 31,
            60,
            21,
            "旁通" if enabled_now else "启用",
            self.bypass_lane,
            "#303643",
            color,
            11,
        )
        self.button(
            7,
            y + 58,
            61,
            20,
            "清空",
            lambda: self.set_lane({"points": [], "enabled": True}),
            "#292f39",
            "#b1bdcc",
            11,
        )
        a, b = L + 1, S - 2
        top, bot = y + 19, self.divider - 9
        self.auto_box = (a, top, b, bot)
        self.rect(L, y + 1, S - L, self.divider - y - 2, "#11151c")
        span = b - a
        bars = self.doc["lengthQN"] // 4
        pts = item["points"]

        def coords(p):
            return (a + span * p[0], bot - (bot - top) * p[1] / 100)

        path = [coords(p) for p in pts or NEUTRAL]
        if pts and enabled_now:
            c.create_polygon(
                [(a, bot), *path, (b, bot)],
                fill="#16312f" if key == "tension" else "#29243e",
            )
        stride = 1 if span / bars >= 28 else 2 if span / bars >= 14 else 4
        for i in range(bars):
            x = L + (S - L) * i / bars
            self.rect(
                x,
                y + 1,
                1,
                self.divider - y - 2,
                "#374451" if i % 4 == 0 else "#252f38",
            )
            if not i % stride:
                self.txt(x + 3, y + 9, str(i + 1), "#9ca9b9", 10, mono=True)
        c.create_line(
            a, (top + bot) / 2, b, (top + bot) / 2, fill="#52606c", dash=(3, 5)
        )
        c.create_line(*path, width=2, fill=color if pts else "#697787")
        if pts:
            for x, z in path:
                c.create_oval(
                    x - 3.4, z - 3.4, x + 3.4, z + 3.4, fill=color, outline="#10151d"
                )
        else:
            hint = (
                "按住拖画 · 松手完成"
                if self.pencil_mode
                else "点按加节点 · 拖动调整 · 右键删除"
            )
            self.txt((a + b) / 2, top + 10, hint, "#b0bfd1", 11, anchor="center")
        pos = (
            self.drag[1]
            if self.drag and self.drag[0] == "automation"
            else self.head / self.doc["lengthQN"]
        )
        value = read(pts, pos)
        label = (
            str(value) if key == "tension" else f"{round((value - 50) * 7 / 50):+d} 级"
        )
        self.txt(104, y + 68, label if pts else "自动", color, 11, True, "center")

    def inside_lane(self, e):
        return (
            self.auto_open
            and not (self.busy or self.preview or self.inline)
            and self.left <= e.x <= self.split
            and self.track_end + 1 < e.y < self.divider - 3
        )

    def near_point(self, e):
        a, t, b, z = self.auto_box
        pts = self.current_lane()["points"]
        return min(
            (
                i
                for i, (x, v) in enumerate(pts)
                if abs(e.x - a - x * (b - a)) <= 6
                and abs(e.y - z + v * (z - t) / 100) <= 7
            ),
            default=None,
            key=lambda i: abs(e.x - a - pts[i][0] * (b - a)),
        )

    def delete_point(self, e):
        if not self.inside_lane(e):
            return
        i = self.near_point(e)
        if i is None:
            return
        item = deepcopy(self.current_lane())
        pts = item["points"]
        if i in (0, len(pts) - 1):
            pts[i][1] = 50
        else:
            pts.pop(i)
        self.set_lane(item)
        return "break"

    def automation_pos(self, e):
        a, t, b, z = self.auto_box
        length = self.doc["lengthQN"]
        pos = min(1, max(0, (e.x - a) / (b - a)))
        # A quarter beat at high resolution, one beat on longer songs.
        divisions = length * (4 if length <= 64 else 1)
        return round(pos * divisions) / divisions, min(
            100, max(0, round((z - e.y) * 100 / (z - t)))
        )

    def edit_automation(self, e, begin=False):
        x, v = self.automation_pos(e)
        if begin:
            hit = self.near_point(e)
            self.pending_lane = deepcopy(self.current_lane())
            self.pending_lane["enabled"] = True
            pts = self.pending_lane["points"]
            if not pts:
                pts.extend(deepcopy(NEUTRAL))
            if self.pencil_mode:
                self.drag = ("automation", x, v, None)
            else:
                if hit is None:
                    hit = bisect_right(pts, x, key=lambda p: p[0])
                    if hit and pts[hit - 1][0] == x:
                        hit -= 1
                    else:
                        pts.insert(hit, [x, v])
                else:
                    x, v = pts[hit]
                self.drag = ("automation", x, v, hit)
        _, px, pv, index = self.drag
        pts = self.pending_lane["points"]
        if index is None:
            self.pending_lane["points"] = pencil(pts, (px, pv), (x, v))
        else:
            if (
                index in (0, len(pts) - 1)
                or not pts[index - 1][0] < x < pts[index + 1][0]
            ):
                x = pts[index][0]
            pts[index] = [x, v]
        self.drag = ("automation", x, v, index)
        self.draw()

    def finish_automation(self):
        item = self.pending_lane
        self.pending_lane = self.drag = None
        self.set_lane(item)
