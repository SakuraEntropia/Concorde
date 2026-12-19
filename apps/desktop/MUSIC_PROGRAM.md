# Music Program · 12 项操作与执行记录

在 Composer 中分析「8小节，速度96，钢琴开头，全程无鼓」，核对已采纳项，点「音乐程序 → 按确认意图编译」。程序在本地生成候选并检查。可先试听、导出或关闭。只有「采纳整曲」会提交一笔可撤销的编辑。原有直接生成和「按确认意图生成」入口保持独立。

## 复现与边界

- [compile_program](music_program.py) 调用 `semantic_intent.Document.compile()`，只使用生效的结构化要求及其来源。明确指定 4–64 的偶数小节，按两小节一组生成主旋律。支持速度、主轨必须出现或第 1 小节进入、禁用其他轨道、单声部、写满末小节及下表中的动机和力度关键词。其他已采纳项（含仅供参考的描述）会提示修改或改用原入口。待选和拒绝项不参与。
- 导出为 UTF-8 JSON，顶层 `schema = concorde.program/1`，`runtime = concorde.program-runtime/1`。执行器只接受这组版本和 `ticksPerQN = 12`。执行语义有不兼容变化时须升执行环境版本。使用现有 `concorde.intent/1`、`concorde.project/1` 和 Node 编译器 `concorde.lmt/1`。程序文件独立于工程和生成记录。
- `input` 冻结意图、来源、实际 BPM、现代风格检查开关，以及 `fixed` 中的六轨锁定音、锁记录和已有 shape / automation 曲线。未锁音、旧和声与段落会被整曲替换。导出不含用户原话、凭据、插件或路径。加载以文件内的意图为准，遇到锁定草稿须符合其确认参数。当前工程的锁定音和曲线必须与快照一致。
- `seed` 为 0 至 2³²−1。未选择动机变化时，编译按余数 0–3 选取 +5、−5、+7、−7 半音，桌面默认 0。该移调量写入操作。只有 seeded 节奏变奏在执行时使用种子，按种子、步骤 ID 和音对索引计算 BLAKE2b，独立于 Python 哈希顺序。
- `operations` 按数组顺序执行，最多 128 步。每步的 `id` 在动机和片段间全局唯一，以英文字母开头，后接英文字母、数字、下划线或连字符，共 1–32 字符。只能向前引用已定义结果。仅接受下表中的操作和精确字段，不解释脚本。文件上限 1,000,000 字节。

## 音符与操作

时间从 0 开始，均为整数格，四分音符 12 格，每小节 48 格。起点包含，终点不包含。各步都含 `op` 和 `id`。

## 12 项能力表

仓库未指定其余八项。选择倒影、逆行、时值扩张、时值缩减、模仿、动机截取、力度曲线和节奏变奏，因为它们有对应词库概念，结果能逐音核对，适合当前整数格和单声部片段。独立试听示例仍只用于听辨。

统一入口为 `Machine.apply(step)`。实现见 [music_operators.py](music_operators.py)。M 为未放置动机，F 为已放置片段。除创建外，输入引用字段分别为 `motif` 和 `fragment`。每次都生成新结果，源和无关事件不变。除模仿外，F → F 都写原轨。用 `at` 指定绝对起点，重复和模仿自算起点。时间、音高、力度、次数及索引均为整数，布尔值无效。时间须在曲内，时值至少一格。字段不符、引用不存在或种类不符、重复 ID、音域、重叠、锁冲突及超限会拒绝整步。

示例 A、B、C 是 [test_music_operators.py](test_music_operators.py) 中 `examples()` 按顺序返回的三个完整程序。每个程序都从同一小节的四音动机开始。表中写出该步的输入和参数。基础测试见 [test_music_program.py](test_music_program.py) 的 `Operations`，其余各行均由 `test_matrix` 逐算子核对全部音符、边界、错误、源保护及后续重复，`test_lock_at_destination` 检查每个落谱入口。

| 入口与类型 | 参数域、作用与保持项 | 限制与失败条件 | 示例程序与测试关注点 |
| --- | --- | --- | --- |
| create_motif 音符数组 → M | length 1–3072，notes 1–128 行，每行 [相对起点, 时值, MIDI 音高, 力度]。保留尾休止 | 须按时间排序且不重叠，超出长度失败。无写轨，不碰锁 | A/B/C · m 长 48，四音 64、67、62、65。测试独立快照 |
| place M → F | track 为六轨之一，at 0–3071。保留相对时间、音高、力度 | 未知轨、非动机失败 | A/B/C · m → a，upper，at 0。测试时间换算 |
| repeat F → F | count 1–32。紧接源终点新增等长副本，保留休止、音高、力度 | 仅返回新增部分，检查展开预算 | B · d → e，count 2。测试重复跨度 |
| transpose F → F | at，semitones −48…48。只改音高，保留音程 | 鼓组和越界拒绝 | A · c → d，at 144，+3。测试音域端点 |
| invert F → F | at，axis 36–84。音高变为两倍轴音减原音高，节奏与力度不变 | 鼓组和翻转后越界拒绝 | A · a → b，at 48，axis 64。测试 67 → 61 |
| retrograde F → F | at。依编辑器约定只逆排音高，时间和力度留在原位 | 不额外接受方向参数 | A · b → c，at 96。测试逆序与力度 |
| augment F → F | at，factor 2–4。起点、时值和片段长度同比放大，音高力度不变 | 尾休止也须放得下 | B · a → b，at 48，×2。测试 ×4 与越界 |
| diminish F → F | at，factor 2–4。相对起止和长度分别整除，保留音高力度 | 任一音缩到零格失败 | B · b → c，at 144，÷2。测试零格拒绝 |
| imitate F → F | track、delay 1–3071、semitones −48…48。源起点加延迟，保留音程、节奏和力度 | 不得同轨，源和目标均不得为鼓组 | C · c → d，lower，delay 12，−7。测试一格延迟 |
| fragment F → F | at，offset 从 0 起，count 1 至剩余音数。保留选中音与内部间隔 | 去掉首尾休止，空或越界失败 | B · c → d，at 192，offset 1，count 2。测试末音 |
| velocity_curve F → F | at，points 为 2–65 个 1–127 的力度值。在首末起音间线性插值，保留音高节奏 | 单音取首点，非法控制点失败 | C · b → c，at 96，points [32,108]。测试两端和中间值 |
| rhythm_variation F → F | at，pattern 取 long_short、short_long 或 seeded。每两音按 3∶1 或 1∶3 分配发声格数，取最近整数且各至少一格。保留间隙、总长、音高力度 | 至少两音，奇数末音保留。极短音对可能无变化 | C · a → b，at 48，seeded。测试休止、奇数及跨进程 |

### 关键词与执行记录

在空工程编译「8小节，倒影，渐强，模仿」。窗口显示每步来源、结果、检查、轨道、起点和前五音的音高、时值、力度，下方可以查看每步参数和全部事件 ID。首句第二音 67 在倒影中变为 61，模仿在第二轨晚一拍低七个半音进入，渐强用现有预设从 15 增至 96。

- [program_keywords.py](program_keywords.py) 只读取已确认的技巧和全局张力。重复、倒影、逆行、扩展、缩减、模仿、分裂、变奏和四种张力预设均可编译。别名含时值扩张、时值缩减、动机截取和节奏变奏。创建、放置是结构步骤。移调在原词库仍属参考词，需要明确半音数时可用 `keyword_step("移调", "b", "a", at=96, semitones=3)` 生成一步，替换或插入程序后执行。
- 自动编译以两小节主题为源，按确认后的技巧顺序各写一个回答，曲线用于独立回答。扩张占两组，缩减和截取保留剩余空白，模仿与原句并行。剩余整组在回答之前重复主题。曲长不足、模仿与轨道限制冲突或尚未支持的要求会报错。要让变化层层作用在同一材料上，可像 A/B/C 一样显式引用上步。
- `Result.trace`、`Machine.trace` 按序记录步骤号、操作、输入输出 ID、参数、事件 ID、轨道和格数、各阶段检查、种子、程序和运行时版本。创建只定义动机，事件列表为空。失败时查 `RequestIssue.trace`，失败步的 output 是拟用 ID，不产生事件。全曲检查仍见 `checks`。记录可用 `json.dumps(result.trace, ensure_ascii=False)` 保存，重新执行程序会重建记录。
- 复验命令为 `python -m unittest discover -s apps/desktop -p test_music_operators.py`。每个示例在两个独立进程分别以 PYTHONHASHSEED 5 和 181 执行，与本进程比较完整乐谱和记录。修改 C 的力度首点只改变对应力度及其下游模仿，其他步骤参数与随机节奏不变。

## 成谱规则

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

`read` 只解析受限大小的 JSON，`execute` 才校验版本、快照、操作、工程结构、约束和 Node 审谱结果。传入当前乐谱会额外核对工程保护内容。离线复现可只传入程序。返回的 `Result(score, bpm, checks, trace)` 与源工程分离。单步调试可用 `Machine(source, seed=0).apply(step)`，其中 source 是只含保留事件、长度已确定的有效目标乐谱。提交前仍需执行完整校验。
