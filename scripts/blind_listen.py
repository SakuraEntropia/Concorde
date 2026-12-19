"""Make a private, standalone, level-matched A/B listening page from two local WAVs.

The page includes both recordings. No filenames, WAV metadata or votes are saved.
The random assignment blinds the listener, not someone inspecting the source.
"""

import argparse
import base64
import math
import os
from array import array
from dataclasses import dataclass
from pathlib import Path
import struct
import sys

RATE = 44100
PEAK_LIMIT = 32768 * 10 ** (-1 / 20)  # -1 dBFS sample peak, before device resampling
FORMAT_ERROR = "需要 44.1 kHz、16 位、双声道的未压缩 PCM WAV。"


@dataclass
class Clip:
    pcm: bytes
    rms: float
    peak: int
    envelope: list[int]


def read_clip(path):
    """Validate the PCM format and strip all non-audio chunks, including tags."""
    if not path.is_file():
        raise ValueError("请输入本机的 WAV 文件。")
    with path.open("rb") as src:
        header = src.read(12)
        if header[:4] != b"RIFF" or header[8:] != b"WAVE":
            raise ValueError(FORMAT_ERROR)
        end = 8 + struct.unpack_from("<I", header, 4)[0]
        if end > os.fstat(src.fileno()).st_size:
            raise ValueError("WAV 文件不完整。")
        fmt = pcm = None
        while src.tell() < end:
            chunk = src.read(8)
            if len(chunk) != 8:
                raise ValueError("WAV 区块不完整。")
            kind, size = struct.unpack("<4sI", chunk)
            next_pos = src.tell() + size + size % 2
            if next_pos > end:
                raise ValueError("WAV 区块长度无效。")
            if kind == b"fmt ":
                if fmt is not None or size < 16:
                    raise ValueError(FORMAT_ERROR)
                fmt = src.read(min(size, 40))
                code, *layout = struct.unpack_from("<HHIIHH", fmt)
                if code == 0xFFFE:  # WAVE_FORMAT_EXTENSIBLE, PCM subtype
                    if (len(fmt) != 40 or fmt[18:20] != b"\x10\x00" or
                            fmt[24:] != bytes.fromhex("0100000000001000800000aa00389b71")):
                        raise ValueError(FORMAT_ERROR)
                elif code != 1:
                    raise ValueError(FORMAT_ERROR)
                if layout != [2, RATE, RATE * 4, 4, 16]:
                    raise ValueError(FORMAT_ERROR)
            elif kind == b"data":
                if fmt is None or pcm is not None or size % 4 or not size:
                    raise ValueError("需要一段非空、完整的立体声录音。")
                pcm = src.read(size)
                if len(pcm) != size:
                    raise ValueError("WAV 录音不完整。")
            src.seek(next_pos)
    if not pcm:
        raise ValueError("找不到 WAV 录音。")
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    if not rms:
        raise ValueError("录音全静音，无法匹配电平。")
    step = 2 * math.ceil(len(samples) / (2 * 192))
    envelope = [max(map(abs, samples[i:i + step])) for i in range(0, len(samples), step)]
    return Clip(pcm, rms, max(envelope), envelope)


def match(clips):
    # Only turn down. The browser applies these gains to floats before playback.
    target = min(c.rms * min(1, PEAK_LIMIT / c.peak) for c in clips)
    return [target / c.rms for c in clips]


def waveform(clips, gains):
    # Both choices share a single overview so changes in shape cannot identify them.
    levels = [max(a * gains[0], b * gains[1])
              for a, b in zip(clips[0].envelope, clips[1].envelope)]
    peak = max(levels)
    lines = []
    for i, level in enumerate(levels):
        h = max(1, round(46 * math.sqrt(level / peak)))
        lines.append(f"M{(i + .5) * 768 / len(levels):.1f} {50-h}v{2*h}")
    return "".join(lines)


def build(reference, candidate, out):
    if any(str(path).startswith(("\\\\", "//")) for path in (reference, candidate, out)):
        raise ValueError("请使用本机文件路径。")
    if out.suffix.lower() != ".html":
        raise ValueError("输出文件名须以 .html 结尾。")
    if out.exists():
        raise ValueError("输出文件已存在，请指定新文件名。")
    clips = [read_clip(reference), read_clip(candidate)]
    if len(clips[0].pcm) != len(clips[1].pcm):
        raise ValueError("两版录音必须等长，请先对齐起点和结尾。")
    gains = match(clips)
    frames = len(clips[0].pcm) // 4
    with out.open("x", encoding="utf8", newline="\n") as page:
        page.write(PAGE.replace("{{frames}}", str(frames))
                   .replace("{{wave}}", waveform(clips, gains)))
        for clip, gain in zip(clips, gains):
            page.write(f'<script type="application/octet-stream" data-gain="{gain}">')
            # A multiple of three avoids padding inside the base64 stream.
            for i in range(0, len(clip.pcm), 3 * 65536):
                page.write(base64.b64encode(clip.pcm[i:i + 3 * 65536]).decode("ascii"))
            page.write("</script>\n")
        page.write(PLAYER)


PAGE = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>配乐盲听 · Concorde</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0a141a;color:#f7efe0;font:16px/1.65 "Segoe UI","Microsoft YaHei",sans-serif}
main{max-width:860px;margin:clamp(10px,5vh,72px) auto;padding:clamp(16px,4vw,44px)}
header,.row,.clock{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header,.clock,small{font:13px/1.6 Consolas,monospace;letter-spacing:1px;color:#97b7b5}
header{padding-bottom:16px;border-bottom:1px solid #2d444b}
h1{font:400 clamp(30px,5vw,46px)/1.3 Georgia,serif;margin:32px 0 6px}
p{margin:0;color:#a8c1c1}
nav{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:26px 0}
button{background:#162931;color:#d5e3de;padding:10px 22px;font:inherit;cursor:pointer;border:1px solid #385058;border-radius:3px}
button:hover{background:#203943}
button:focus-visible,.track:focus-within{outline:2px solid #7de3c2;outline-offset:4px}
nav button{padding:12px;height:100px;display:flex;align-items:center;justify-content:center;gap:12px;border-width:2px 0 0}
strong{font:400 44px Georgia,serif}
nav button[aria-pressed=true]{border-color:#f6d798;background:#27373a;color:#f6d798}
nav button[aria-pressed=true]::before{content:"";width:7px;height:7px;background:currentColor;border-radius:50%}
.track{position:relative;margin:18px 0 6px;cursor:pointer}
svg{display:block;width:100%;height:100px;stroke:#609793;stroke-width:2}
#fill,#cursor,input[type=range]{position:absolute;inset:0}
#fill{background:#7de3c21c;width:0}
#cursor{background:#f6d798;width:2px;box-shadow:0 0 8px #f6d79880}
input[type=range]{width:100%;height:100%;margin:0;opacity:0;cursor:pointer}
.clock{font-variant-numeric:tabular-nums}
.row{margin:20px 0}
#play{background:#7de3c2;color:#0a2024;border-color:#7de3c2;font-weight:600;min-width:112px}
label{color:#c2d9d8;cursor:pointer}
input[type=checkbox]{accent-color:#7de3c2;width:17px;height:17px;vertical-align:-2px}
#reveal{background:none;border-color:#557075}
#result{color:#f6d798}
footer{font-size:14px;color:#90aaa9;border-top:1px solid #2d444b;padding-top:16px;margin-top:30px}
footer p{color:inherit;margin:6px 0}
@media(max-width:520px){button{padding:9px 15px}#reveal{width:100%}header,.clock{font-size:11px}nav button{height:84px}}
</style>
<main>
<header><span>CONCORDE　/　A + B</span><span>离线试听　·　44.1 kHz</span></header>
<h1>配乐盲听</h1>
<p>两版已随机分配。边听边切换，留意旋律怎样接住画面，哪里为对白留出空间。</p>
<nav aria-label="选择版本">
<button id="a" aria-pressed="true"><strong>A</strong></button>
<button id="b" aria-pressed="false"><strong>B</strong></button>
</nav>
<div class="track">
<svg viewBox="0 0 768 100" preserveAspectRatio="none" aria-hidden="true"><path d="{{wave}}"/></svg>
<div id="fill"></div><div id="cursor"></div>
<input id="seek" type="range" min="0" max="{{frames}}" step="1" value="0" aria-label="两版共用播放位置">
</div>
<div class="clock"><span id="now">00:00</span><span>共用波形</span><span id="end"></span></div>
<div class="row">
<button id="play">播放</button>
<label><input type="checkbox" id="loop"> 整曲循环</label>
<button id="reveal">揭晓版本</button>
</div>
<p id="result" role="status">听完再揭晓。按 A 或 B 可在同一位置切换，拖动波形可以定位。</p>
<p id="error" role="alert"></p>
<footer>
<small>本机播放　/　不联网，不保存选择</small>
<p>按整曲双声道均方根电平（RMS）匹配，仅衰减，采样峰值预留至少 1 dB。相同电平仍可能听起来不同，输入中已有的失真无法修复。</p>
<p>本页内含两份完整录音。刷新将重新随机分配，查看源码可以获知内容。请妥善保管文件。</p>
</footer>
<noscript>请在支持 JavaScript 和 Web Audio 的浏览器中开启脚本后再听。</noscript>
</main>
"""


PLAYER = """<script>
(() => {
  const byId = id => document.getElementById(id);
  const buttons = [byId('a'), byId('b')], play = byId('play'), loop = byId('loop');
  const seek = byId('seek'), duration = Number(seek.max) / 44100;
  const order = crypto.getRandomValues(new Uint8Array(1))[0] & 1;
  const labels = ['参考版', '候选版'];
  let ctx, buffers, channels = [], active = 0, startTime = 0, offset = 0, frame;
  const stamp = t => [Math.floor(t / 60), Math.floor(t % 60)]
    .map(n => String(n).padStart(2, '0')).join(':');
  byId('end').textContent = stamp(duration);

  function decode(node) {
    const raw = atob(node.textContent), scale = Number(node.dataset.gain) / 32768;
    const buffer = ctx.createBuffer(2, raw.length / 4, 44100);
    for (let c = 0; c < 2; c++) {
      const out = buffer.getChannelData(c);
      for (let i = 0, k = c * 2; i < out.length; i++, k += 4) {
        const n = raw.charCodeAt(k) | (raw.charCodeAt(k + 1) << 8);
        out[i] = (n >= 32768 ? n - 65536 : n) * scale;
      }
    }
    return buffer;
  }

  function position() {
    if (!channels.length) return offset;
    const t = offset + Math.max(0, ctx.currentTime - startTime);
    return loop.checked ? t % duration : Math.min(t, duration);
  }
  function draw() {
    const t = position(), pct = (100 * t / duration) + '%';
    seek.value = Math.round(t * 44100);
    seek.setAttribute('aria-valuetext', stamp(t));
    byId('now').textContent = stamp(t);
    byId('fill').style.width = byId('cursor').style.left = pct;
  }
  function tick() {
    draw();
    if (channels.length) frame = requestAnimationFrame(tick);
  }
  function stop(t) {
    cancelAnimationFrame(frame);
    for (const {source, gain} of channels) {
      source.onended = null;
      source.stop();
      source.disconnect();
      gain.disconnect();
    }
    channels = [];
    offset = t;
    play.textContent = '播放';
    draw();
  }
  function start(t) {
    // Both sources use one clock and the same sample offset, even while muted.
    offset = t >= duration ? 0 : t;
    channels = buttons.map((_, i) => {
      const source = ctx.createBufferSource(), gain = ctx.createGain();
      source.buffer = buffers[i ^ order];
      source.loop = loop.checked;
      gain.gain.value = Number(i === active);
      source.connect(gain).connect(ctx.destination);
      return {source, gain};
    });
    startTime = ctx.currentTime + .015;
    channels[0].source.onended = () => stop(duration);
    for (const {source} of channels) source.start(startTime, offset);
    play.textContent = '暂停';
    tick();
  }
  function select(i) {
    if (active === i) return;
    active = i;
    buttons.forEach((b, j) => b.setAttribute('aria-pressed', String(i === j)));
    if (!channels.length) return;
    const t = ctx.currentTime;
    channels.forEach(({gain}, j) => {
      const g = gain.gain, current = g.value;
      g.cancelScheduledValues(t);
      g.setValueAtTime(current, t);
      g.linearRampToValueAtTime(Number(i === j), t + .015);
    });
  }
  buttons.forEach((b, i) => b.onclick = () => select(i));
  document.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key.toLowerCase() === 'a') select(0);
    if (e.key.toLowerCase() === 'b') select(1);
  });
  play.onclick = async () => {
    if (channels.length) return stop(position());
    play.disabled = true;
    try {
      ctx ??= new AudioContext({sampleRate: 44100});
      await ctx.resume();
      buffers ??= Array.from(document.querySelectorAll('[data-gain]'), decode);
      byId('error').textContent = '';
      start(offset);
    } catch {
      stop(offset);
      byId('error').textContent = '播放失败，请使用支持 Web Audio 的浏览器，并检查音频输出。';
    } finally {
      play.disabled = false;
    }
  };
  seek.oninput = () => {
    const t = Number(seek.value) / 44100, playing = channels.length;
    stop(t);
    if (playing && t < duration) start(t);
  };
  loop.onchange = () => {
    if (!channels.length) return;
    const t = ctx.currentTime;
    offset = (offset + Math.max(0, t - startTime)) % duration;
    startTime = Math.max(t, startTime);
    for (const {source} of channels) source.loop = loop.checked;
  };
  byId('reveal').onclick = () => {
    byId('result').textContent = 'A · ' + labels[order] + '　　 B · ' + labels[1 ^ order];
    byId('reveal').hidden = true;
  };
  draw();
})();
</script>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成独立的本地配乐盲听页，内含两份完整录音。")
    parser.add_argument("--reference", type=Path, required=True, help="参考版 WAV")
    parser.add_argument("--candidate", type=Path, required=True, help="候选版 WAV")
    parser.add_argument("--out", type=Path, required=True, help="新建 .html 文件")
    args = parser.parse_args()
    try:
        build(args.reference, args.candidate, args.out)
    except (OSError, ValueError, struct.error) as exc:
        parser.error(str(exc))
