# Music Program · 四操作版本

在 Composer 中分析「8小节，速度96，钢琴开头，全程无鼓」，核对已采纳项，点「音乐程序 → 按确认意图编译」。程序在本地生成候选并检查。可先试听、导出或关闭。只有「采纳整曲」会提交一笔可撤销的编辑。原有直接生成和「按确认意图生成」入口保持独立。

## 复现与边界

- [compile_program](music_program.py) 调用 `semantic_intent.Document.compile()`，只使用生效的结构化要求及其来源。明确指定 4–64 的偶数小节，按两小节一组生成主旋律。支持速度、主轨必须出现或第 1 小节进入、禁用其他轨道、单声部和写满末小节。其他已采纳项（含仅供参考的描述）会提示修改或改用原入口。待选和拒绝项不参与。
- 导出为 UTF-8 JSON，顶层 `schema = concorde.program/1`，`runtime = concorde.program-runtime/1`。执行器只接受这组版本和 `ticksPerQN = 12`。执行语义有不兼容变化时须升执行环境版本。使用现有 `concorde.intent/1`、`concorde.project/1` 和 Node 编译器 `concorde.lmt/1`。程序文件独立于工程和生成记录。
- `input` 冻结意图、来源、实际 BPM、现代风格检查开关，以及 `fixed` 中的六轨锁定音、锁记录和已有 shape / automation 曲线。未锁音、旧和声与段落会被整曲替换。导出不含用户原话、凭据、插件或路径。加载以文件内的意图为准，遇到锁定草稿须符合其确认参数。当前工程的锁定音和曲线必须与快照一致。
- `seed` 为 0 至 2³²−1。编译时按余数 0–3 选取 +5、−5、+7、−7 半音，桌面默认 0。决定写入操作，执行时不再抽取随机数。修改导出文件中的移调量会改变结果，单独修改种子不会重编译。
- `operations` 按数组顺序执行，最多 128 步。每步的 `id` 在动机和片段间全局唯一，以英文字母开头，后接英文字母、数字、下划线或连字符，共 1–32 字符。只能向前引用已定义结果。仅接受下表中的操作和精确字段，不解释脚本。文件上限 1,000,000 字节。

## 音符与操作

时间从 0 开始，均为整数格，四分音符 12 格，每小节 48 格。起点包含，终点不包含。各步都含 `op` 和 `id`。

| op | 其他字段 | 结果 |
| --- | --- | --- |
| create_motif | length、notes | 1–128 个单声部音符，每音为 [相对起点, 时值, MIDI 音高, 力度]。时值为正，按时间排列，不重叠。length 包含尾部休止。定义本身不发声 |
| place | motif、track、at | 将动机放到轨道的绝对起点，得到可引用的片段 |
| repeat | fragment、count | 从源片段终点起，连续新增 1–32 份。结果片段只含新增部分，跨度为源长度乘 count |
| transpose | fragment、at、semitones | 在原轨的指定绝对起点生成副本，全部音高加 −48 至 48 的整数半音，源片段不变。鼓轨禁止移调 |

轨道使用 `upper / lower / keys / bass / pluck / drums`。MIDI 音高 36–84，主轨 48–84，副轨 36–76，力度 1–127。单轨最多 1024 音，含原锁定音。和声、鼓组最多同时 8 音，禁止同音重叠，其他轨道单声部。稳定事件标识为 `mp:操作ID:序号`，序号从 1 开始。输出沿用桌面六列事件，起点与时值除以 12 转回四分音符，连音位为 0。锁定音保留完整原事件。

八小节示例中，`theme` 长 96 格。第 2 步 `a` 从 0 放置，第 3 步 `a_echo` 从 96 重复，第 4 步 `b` 从 192 将 `a` 上移 5 半音，第 5 步 `b_echo` 从 288 重复。起点换算为第 0、8、16、24 个四分音符位置。把导出副本第 5 步的 count 改为 0 再加载，可以看到出错步号、操作名和 ID。未生成有效候选时不能采纳。

## 本地调用

在 `apps/desktop` 中，用临时目录和空白乐谱执行。

~~~python
from pathlib import Path
from tempfile import TemporaryDirectory
from arrangement import project
import music_program as mp
import semantic_intent as sem

doc = project()
draft = sem.analyze("8小节，速度96，钢琴开头，全程无鼓。")
packet = mp.compile_program(draft, doc, seed=0)
first = mp.execute(packet, doc)
with TemporaryDirectory() as folder:
    path = Path(folder) / "theme.program.json"
    mp.save(path, packet)
    assert mp.execute(mp.read(path), doc) == first
~~~

`read` 只解析受限大小的 JSON，`execute` 才校验版本、快照、操作、工程结构、约束和 Node 审谱结果。传入当前乐谱会额外核对工程保护内容。离线复现可只传入程序。返回的 `Result(score, bpm, checks)` 与源工程分离。单步调试可用 `Machine(source).apply(step)`，其中 source 是只含保留事件、长度已确定的有效目标乐谱。提交前仍需执行完整校验。
