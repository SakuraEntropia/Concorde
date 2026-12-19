"""Build a single offline listening page from docs/examples/Tide-Line.html.

Run from the repository root. Optional --v3 takes docs/examples/Tide-Line-v3.mp3
and reads its sibling .concorde project and .json verification record.
"""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path


def uri(path, mime):
    return "data:" + mime + ";base64," + b64encode(path.read_bytes()).decode("ascii")


def replace(page, old, new):
    if page.count(old) != 1:
        raise ValueError(f"Expected one instance of {old[:80]!r} in source page")
    return page.replace(old, new)


def with_variant(page, root, audio):
    evidence = json.loads(audio.with_suffix(".json").read_bytes())
    source = root / "apps/desktop/assets/Tide-Line.concorde"
    variant = audio.with_suffix(".concorde")
    if not (audio.suffix.lower() == ".mp3"
            and evidence["model"] == "Concorde MIDI v3 · 7B"
            and evidence["scope"] == "upper, bars 10-11, pitch only"
            and evidence["changes"] and evidence["verdict"] in ("pass", "advisory")
            and evidence["source"] == sha256(source.read_bytes()).hexdigest()
            and evidence["variant"] == sha256(variant.read_bytes()).hexdigest()):
        raise ValueError("Expected verified v3 cue, changed pitches and matching source project")
    return add_controls(page, audio)


def add_controls(page, audio):
    page = replace(page, "document.querySelectorAll('button')", "document.querySelectorAll('nav button')")
    page = replace(page, "<audio controls", f'<audio data-v3="{uri(audio, "audio/mpeg")}" controls')
    page = replace(page, "</audio>", """</audio>
<p style="margin-top:14px">第 10–11 小节 · 00:27–00:33　仅主旋律音高不同，图示为原稿。</p>
<div role="group" aria-label="试听第十至十一小节">
  <button id="ref">听原稿</button>
  <button id="variant">听 Concorde MIDI v3</button>
  <button id="full">返回原稿全曲</button>
  <span id="take" role="status">原稿全曲</span>
</div>""")
    return replace(page, "</script>", """
const ref = player.src, take = document.getElementById('take');
let segment = false, clipFrame;
function choose(src, label, excerpt) {
  player.pause();
  segment = excerpt;
  if (player.src !== src) player.src = src;
  player.currentTime = excerpt ? 27 : 0;
  take.textContent = label;
  player.play().catch(err => {
    if (err.name !== 'AbortError') take.textContent = '请使用播放器的播放键。';
  });
}
document.getElementById('ref').onclick = () => choose(ref, '原稿片段', true);
document.getElementById('variant').onclick = () => choose(player.dataset.v3, 'v3 片段', true);
document.getElementById('full').onclick = () => choose(ref, '原稿全曲', false);
for (const b of buttons) b.addEventListener('click', () => {
  segment = false;
  take.textContent = player.src === ref ? '原稿全曲' : 'v3 全曲';
});
function clipEnd() {
  cancelAnimationFrame(clipFrame);
  if (!segment || player.paused) return;
  if (player.currentTime >= 33) {
    player.pause();
    segment = false;
    take.textContent = player.src === ref ? '原稿片段已结束' : 'v3 片段已结束';
  } else {
    clipFrame = requestAnimationFrame(clipEnd);
  }
}
for (const event of ['play','timeupdate','seeked']) player.addEventListener(event, clipEnd);
</script>""")


def build(root, output, v3=None):
    examples = root / "docs/examples"
    page = (examples / "Tide-Line.html").read_text(encoding="utf-8")
    page = replace(page, "media-src 'self' data: file:; img-src 'self' data: file:",
                   "media-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'")
    for filename, mimetype in [("Tide-Line.svg", "image/svg+xml"), ("Tide-Line.mp3", "audio/mpeg")]:
        page = replace(page, f'src="{filename}"', f'src="{uri(examples / filename, mimetype)}"')
    page = replace(page, "请用音频播放器打开同目录下的 Tide-Line.mp3。", "请用支持 MP3 的浏览器打开此文件。")
    page = replace(page, "请确认同目录里有 Tide-Line.mp3，或使用播放器的播放键。",
                   "请使用播放器的播放键，或换用支持 MP3 的浏览器。")
    if v3 is not None:
        page = with_variant(page, root, v3)
    if output.suffix.lower() != ".html" or output.resolve() == (examples / "Tide-Line.html").resolve():
        raise ValueError("Choose a different .html output file")
    output.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("Tide-Line-Documentary.html"))
    parser.add_argument("--v3", type=Path)
    args = parser.parse_args()
    build(args.root, args.output, args.v3)
    print(args.output, args.output.stat().st_size, "bytes")
