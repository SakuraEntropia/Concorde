<img src="apps/desktop/assets/concorde.svg" alt="Concorde" width="100">

# Concorde

[中文研究与原型说明](#中文研究与原型说明) · [架构设计](docs/architecture.md) · [试听](research/Concorde-Motif-Study.wav)

Concorde explores how a musical idea can survive a change to the score. A composer can ask for a second voice to imitate a motif, keep a particular note fixed, or move a deliberate clash when the melody reaches a new high point.

The [Windows and macOS desktop prototype](apps/desktop/README.md) arranges a motif across six editable tracks and checks the result with the [offline rule compiler](compiler/THEORY.md). Quick edits run locally. An optional local Ollama adapter can propose bounded pitch edits. Model training is a separate research track.

## 打开工作台

需要 Node.js 24 和带 Tk 的 Python 3.10+。在仓库根目录运行 **npm start**，也可使用 Windows 的 Concorde.bat 或 macOS 的 Concorde.command。无需下载训练集。

把滑块拉到普通端，在右侧输入「写一首电影配乐，像在云海上飞行」，一次生成主旋律、对位、和声、贝斯、拨弦和鼓组。向右每格减少一条允许改写的轨道，最右只改当前轨道的选区。预览中可以逐轨选择 A 原版或 B 改稿。顶栏「文件」可以保存和重开 .concorde 工程，另可导出多轨 MIDI 和混音 WAV。详见[桌面操作说明](apps/desktop/README.md)。

在类型菜单中选「自动识别」或「不限定类型」，也可以直接选古典、现代、配乐、摇滚等类型。输入「雾港3小节 → 追逐5小节 → 黎明2小节」可以指定段落。点「看结构」试听每一句的来处、收尾和乐器进出。详见[曲式与配器](apps/desktop/README.md#曲式和段落)。

要接入本机乐器或效果器，先运行 **npm run plugins**，再运行 **npm start**。点轨道旁的「+」选择 VST3 或 macOS Audio Unit。插件编辑器关闭后会应用音色，可试听和导出立体声 WAV。详见[插件安装与操作](apps/desktop/README.md#加载本机乐器与效果器)。

## 项目结构

| 目录 | 负责内容 |
|---|---|
| [apps/desktop](apps/desktop) | 跨平台桌面编辑、试听、快捷键、MIDI 与音频导出 |
| [compiler](compiler) | Node.js 乐谱内核、四大件、现代音乐层、模型反馈与回归测试 |
| [datasets](datasets) | 团队数据集版本、来源清单与先验快照 |
| [pipelines/data](pipelines/data) | 语料读取、统计与规则数据构建 |
| [ml](ml) | 评测配置、动机关系诊断和 LoRA 实验方案 |
| [research](research) | 研究报告、配乐案例、原创音频、可复现实验 |
| [docs](docs) | 模块边界、接口草案、输入与评测设计 |
| [experiments](experiments) | 尚未并入主线的独立实验 |

~~~sh
npm test
npm run demo
npm run eval
python3 -m unittest discover -s apps/desktop
~~~

Windows 可将最后一行的 python3 换成 py -3。

[Compiler guide](compiler/README.md) · [Test results](compiler/RESULTS.md) · [LLM packet examples](compiler/examples/README.md) · [Dataset](datasets/symbolic-music-dataset-v1/README.md)

## Try the two-voice example

Run these commands from the repository root with Node.js 24. No package installation, dataset extraction or API key is required.

```sh
node --test compiler/compiler.test.mjs
node compiler/cli.mjs pair compiler/examples/peak.json
```

The [input score](compiler/examples/peak.json) asks for a one-semitone gap at the first highest note. One beat later the lower line must descend by two semitones while the upper pitch holds. The compiler returns a proposed patch and the evidence for each rule.

Change the last two upper pitches from 71 and 69 to 74 and 74 in a copy of the input. The clash moves from beat 5 to beat 7. The [recorded results](compiler/examples/run/peak-results.json) show both versions, including the preserved velocity of 47 on beat 3.

## Inspect the model interface

In [a real validation clip](compiler/examples/run/piano.features.json), the melody drops below a sustained keyboard note. This makes a useful test for a compiler that checks held notes as well as attacks.

1. Inspect the [generation request](compiler/examples/run/piano.generate.json). The reference keyboard part is hidden.
2. Read the [repair request](compiler/examples/run/piano.review.json). The compiler identifies the note, its worst overlap and the allowed pitch range.
3. Compare the [one-note patch](compiler/examples/run/piano.patch.json) with the [recheck](compiler/examples/run/piano.after.json).

The packets are actual compiler output. The review uses the recorded keyboard part as a candidate, and a deterministic rule supplies the example patch. No language model was called or trained.

## Reproduce the corpus run

The [compiler guide](compiler/README.md) covers data setup and CLI options. The [test report](compiler/RESULTS.md) separates observations across 19,004 clips from exercises constructed on real melodic material. The checked-in JSON files let you inspect the results without extracting the archives.

## Design documents

- [Music Rule Compiler and controllable generation](music-rule-compiler.md) describes the proposed architecture and future training pipeline.
- [Mission](mission.md), [product specification](spec.md), [technical design](tech-stack.md) and [roadmap](roadmap.md) describe the wider Concorde project in Chinese.

## 中文研究与原型说明

一款以动机演化为核心的原生轻量 DAW。选中乐句，用一句话说明哪些关系要保留、哪些地方可以偏离，在钢琴卷帘上试听改动，最后自己决定是否采纳。

**当前是研究与原型阶段。** 可运行的[离线规则编译器](compiler/README.md)和[测试报告](compiler/RESULTS.md)由 imwwhywhy 提交。下方 Swift 组件是另一路桌面原型，尚未接入该编译器，缺少应用入口和完整工作台。LoRA 与端到端模型效果尚未验证。

## 先听一个动机

[30 秒原创对照 · WAV](research/Concorde-Motif-Study.wav)　同一个 D–F–E，换和声后该怎么写？

| 开始 | 听什么 |
|---|---|
| 00:00 | 原动机，G7 → C |
| 00:06 | 保留音程，机械移调到 B–D–C♯ |
| 00:12 | 保留调内位置，仍弹 D–F–E |
| 00:18 | 保留和弦角色，改成 B–D–C |
| 00:24 | 把两个解释分给不同声部 |

三种策略在原和声里给出同样的音，换到 E7 → Am 才能听出区别。研究问题是如何让模型根据创作意图选择保留的关系。音频是手工编写的合成示范，未使用原声采样。

## 研究与证据

- [研究 01 · LLM 的音乐推理、非扩散生成、先验和可区分的训练语境](research/01-motif.md)
- [研究 02 · Kevin Penkin 配乐对照与 Williams、McCreary、Shore 谱例](research/priors/README.md)
- [15 条比对](research/priors/evidence.json) · [9 条条件先验](research/priors/priors.json) · [时间图](research/priors/timing.png)
- [团队数据集 V1 · POP909、Groove MIDI、BabySlakh](https://github.com/SakuraEntropia/Concorde/tree/874993e547e5b206c9b91ec629eab305547d0998/datasets/symbolic-music-dataset-v1) · [研究来源清单](datasets/catalog.json) · [规则统计说明](datasets/README.md)

![配乐中相同音型的局部时值与跨曲复现](research/priors/timing.png)

## 设计与开发

[总体架构与接口](docs/architecture.md) · [音乐规则编译器专项设计](music-rule-compiler.md) · [产品目标](mission.md) · [工作台与技术候选](tech-stack.md) · [功能与验收](spec.md) · [六阶段路线图](roadmap.md)

| 文件 | 已有内容 | 仍缺什么 |
|---|---|---|
| [Score.swift](experiments/macos-swift/Sources/Score.swift) | 四小节、三条单声部轨、八分网格、局部变换和有限对位搜索 | 有理拍位、持续引用关系、可替换的和声与调式语境 |
| [Harness.swift](experiments/macos-swift/Sources/Harness.swift) | 作用域与锁检查、音程提醒、时值提示、最多三轮模型反馈草稿 | 风格规则编译、意图例外、完整特征报告和集成验证 |
| [Render.swift](experiments/macos-swift/Sources/Render.swift) | 合成预听、分轨 MIDI 与立体声 WAV 编码 | 实时音频图和宿主回读 |
| [Studio.swift](experiments/macos-swift/Sources/Studio.swift) | 编辑状态、预览、撤销、模型请求与文件读写草稿 | 端到端测试、工程迁移和模型验证 |
| [Workbench.swift](experiments/macos-swift/Sources/Workbench.swift) | 原生走带、轨道、标尺与卷帘视图片段 | 应用入口、编辑器装配、指令栏和快捷键接线 |

技术文档中的 C++ / JUCE 是早期方案，现在的跨平台桌面原型使用 Tk 与 Node.js，Swift 草稿作为实验存档。LoRA 尚未训练。真实录音输入、曲线融合、自由指令和 DAW 实时连接仍是设计目标。

## 复核研究

从仓库根目录运行。枚举脚本只需 Python 3，应依次得到 1、2、2、3 种可区分答案，每组覆盖 12 个主音。合成脚本需要 NumPy，会重写仓库里的示范 WAV。

~~~sh
python3 research/experiments/collision.py
python3 research/experiments/listen.py
~~~

参赛时间和素材要求仍需核对。仓库里的设计、研究和代码应按真实提交时间披露。公开仓库中的艺术作品分析不等于可训练授权。
