"""Read note events without quantizing, executing sysex, or loading instruments."""

from io import BytesIO
from struct import unpack
from pathlib import Path
from collections import defaultdict
import projects
from performance import PPQ
from session import ROLES
from song_form import legacy


def require(ok, message="文件截断或事件格式错误。"):
    if not ok:
        raise ValueError(message)


def take(f, size):
    data = f.read(size)
    require(len(data) == size)
    return data


def vlq(f):
    n = 0
    for _ in range(4):
        v = take(f, 1)[0]
        n = n * 128 + (v & 127)
        if v < 128:
            return n
    raise ValueError("MIDI 时间字段损坏。")


def read(path):
    path = Path(path)
    require(path.stat().st_size <= 8_000_000, "文件超过 8 MB。")
    f = BytesIO(path.read_bytes())

    def chunk(tag):
        require(take(f, 4) == tag)
        return take(f, int.from_bytes(take(f, 4), "big"))

    header = chunk(b"MThd")
    require(len(header) >= 6)
    fmt, count, ppq = unpack(">HHH", header[:6])
    require(
        fmt in (0, 1) and 1 <= count <= 128 and 0 < ppq < 32768,
        "仅支持标准 MIDI 0/1 和 PPQ 时基。",
    )
    groups = defaultdict(list)
    names = {}
    tempos = set()
    end = 0
    notes = 0
    for tr in range(count):
        stream = BytesIO(chunk(b"MTrk"))
        running = None
        held = {}
        t = 0
        while True:
            t += vlq(stream)
            require(t <= 256 * ppq, "工程超过 64 小节。")
            status = take(stream, 1)[0]
            if status == 255:
                running = None
                kind = take(stream, 1)[0]
                data = take(stream, vlq(stream))
                if kind == 47:
                    break
                if kind == 3:
                    names[tr] = data.decode("utf8", "replace")
                if kind == 88:
                    require(data[:2] == bytes((4, 2)), "只支持 4/4 拍。")
                if kind == 81:
                    require(len(data) == 3)
                    tempo = int.from_bytes(data, "big")
                    require(tempo > 0)
                    require(
                        t == 0 or tempo in tempos or (not tempos and tempo == 500000),
                        "暂不支持中途变速。",
                    )
                    tempos.add(tempo)
                continue
            if status in (240, 247):
                running = None
                take(stream, vlq(stream))
                continue
            if status < 128:
                require(running is not None)
                stream.seek(-1, 1)
                status = running
            require(128 <= status < 240)
            running = status
            kind = status >> 4
            ch = status & 15
            data = take(stream, 1 if kind in (12, 13) else 2)
            require(max(data) < 128)
            if kind not in (8, 9):
                continue
            p, v = data
            key = (ch, p)
            if kind == 9 and v:
                require(key not in held, "同一通道有重叠的同音。")
                held[key] = (t, v)
            else:
                require(key in held, "缺少对应的起音。")
                at, velocity = held.pop(key)
                require(t > at, "音符长度必须大于零。")
                start, remainder = divmod(at * PPQ, ppq)
                end_tick, tail = divmod(t * PPQ, ppq)
                require(
                    not (remainder or tail),
                    f"有音符不在 1/{PPQ} 拍网格上，已取消以免改变节奏。",
                )
                require(36 <= p <= 84, "存在 MIDI 36–84 之外的音高。")
                notes += 1
                require(notes <= 6144, "超过工程可容纳的音符数。")
                groups[tr, ch].append(
                    [f"m{notes}", start / PPQ, (end_tick - start) / PPQ, p, velocity, 0]
                )
        require(not held, "有音符未结束。")
        end = max(t, end)
    require(notes > 0, "没有可导入的音符。")
    require(len(tempos) <= 1, "暂不支持多速度工程。")
    bpm = round(60000000 / next(iter(tempos), 500000))
    require(50 <= bpm <= 190, "速度超出 50–190 BPM。")
    length = max(16, 4 * ((end + 4 * ppq - 1) // (4 * ppq)))
    doc = dict(legacy(length), lengthQN=length, locks=[], harmony=["N"] * (length // 4))
    doc.update({r: [] for r in ROLES})
    deferred = []
    for (tr, ch), rows in groups.items():
        rows.sort(key=lambda n: (n[1], n[3]))
        r = "drums" if ch == 9 else names.get(tr)
        if r not in ROLES:
            deferred.append(rows)
            continue
        require(not doc[r], "多个轨道指向同一声部，无法无损合并。")
        doc[r] = rows
    for rows in deferred:
        poly = any(
            round((a[1] + a[2]) * PPQ) > round(b[1] * PPQ)
            for a, b in zip(rows, rows[1:])
        )
        options = ("keys",) if poly else ("upper", "lower", "bass", "pluck", "keys")
        r = next((r for r in options if not doc[r]), None)
        require(r, "轨道数或多声部数量超出工程容量。")
        doc[r] = rows
    data = dict(
        schema=projects.SCHEMA,
        score=doc,
        bpm=bpm,
        modern=True,
        loop=False,
        control=0,
        mute=[False] * 6,
    )
    try:
        return projects.validate(data)
    except ValueError:
        raise ValueError("有轨道超出复音或事件数量上限。") from None
