<p align="center"><img src="apps/desktop/assets/concorde.svg" width="86" alt="Concorde"></p>

<h1 align="center">Concorde</h1>

<p align="center"><strong>用一句话写出六轨编曲，再把修改范围缩到一个音。</strong><br>
Music as Code · A desktop DAW for developing musical ideas</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="apps/desktop/README.md">操作手册</a> ·
  <a href="#乐谱怎样被改写">生成与编译</a> ·
  <a href="#研究与复现">研究与复现</a>
</p>

Concorde 是一款在本机运行的轻量 DAW。你可以输入段落和乐器进出的要求，生成一份可编辑的多轨乐谱。想保留旋律、只改某几小节的鼓，就选中那一段，试听两个版本，再决定用哪一个。

**0.8.2 桌面原型** · macOS / Windows 源码启动 · 默认云端作曲 · 可手动离线 · 支持 MIDI 和 WAV 导出

[![24 小节摇滚工程的六轨音符图。浅绿标出了两次副歌，和声轨只在这两段进入。](docs/examples/rock.svg)](docs/examples/Concorde-Rock.concorde)

**[听整曲 · 46 秒](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/examples/Concorde-Rock.mp3)**　[下载可编辑工程](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/examples/Concorde-Rock.concorde)　[下载六轨 MIDI](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/examples/Concorde-Rock.mid)

图中每条短线都是这份工程里的音符。听 **00:11.6** 和 **00:34.8** 两处，独奏过后，第一遍副歌的四小节旋律完整回来。两次的音高、相对起音和时值都相同。和声轨只在副歌进入。示例使用内置合成音色，打开工程即可换成本机乐器。

## 从空白开始

直接在右侧写「你想要什么样的音乐？」的答案。普通模式下拖动标尺只框出试听范围。Shift 拖选钢琴窗或按 ⌘K / Ctrl+K 才指定局部改写。框到空白可以添加音符，框到已有乐句则只改选中的音。输入框上方的对话可滚动复制，Shift + 回车换行。

整曲生成会设置自动混音。安装宿主后可用内置管弦 VST3、分轨电平补偿和空间效果。在 Mac 安装应用前先运行 `npm run plugins`。从「文件」可关闭自动混音或给旧工程应用默认值。[如何选择动机、声部与空间](research/04-phrasing.md)

## 局部改稿

「文件 → 新建空白工程 → 试写动机」会放入两小节。连接模型后可要求「保留前两小节每个音，写满八小节」。按 Shift 在钢琴窗拖选第六小节，输入「只把最后一个音晚半拍」。原时值需要在选区里有足够空间。选中区域后点「听选段」，可听到前后各一小节。采纳后可撤销。

「文件 → 导入 MIDI 音符」支持有限的 MIDI 0/1，固定 4/4、50–190 BPM，最多 64 小节，音高 36–84，音符在 1/12 拍网格上。不导入音色、控制器、弯音、文本标记或插件。超出表示能力的音符会导致取消导入。保留原始 MIDI 以便继续制作。

## 快速开始

安装 **Node.js 24** 和 **带 Tk 的 Python 3.10 或更高版本**。手工编辑无需 API 密钥、模型权重、训练集或 npm 依赖。仓库另含较大的研究数据文件，下面的克隆方式按需下载工作台所需内容。

~~~sh
git clone --filter=blob:none --sparse https://github.com/SakuraEntropia/Concorde.git
cd Concorde
git sparse-checkout set apps compiler docs ml research scripts plugins
npm start
~~~

已有源码时，直接在项目根目录运行 `npm start`。也可以在 Windows 双击 `Concorde.bat`，或在 macOS 运行 `./Concorde.command`。如果启动器提示缺少 Tk，在 macOS 运行 `python3 -m tkinter`，Windows 运行 `py -3 -m tkinter`，看能否打开测试窗口。

在 Mac 上可运行 `npm run install:mac` 安装到「应用程序」。更新时先保存工程、退出 Concorde，再从新版源码运行同一命令。[安装要求和更新方式](apps/desktop/README.md#mac-安装与更新)

### 第一次编曲

首次启动会打开五步新手教程。可以边看边操作，按 Esc 跳过，之后点底栏「教程」重看。

1. 启动和新建默认六轨全空。想试听示例，选「文件 → 打开示例 · First Light」。
2. 把「人工掌控」滑到最左，选「不限定类型」。在右侧输入下面这行，按回车。

   > 雾港3小节 → 追逐5小节 → 黎明2小节

3. 点「看结构」，双击乐句定位。第 4 小节进入追逐，第 9 小节进入黎明。段名与边界会保存在工程里，导出 MIDI 后也能看到标记。
4. 选鼓组，把滑块拉到最右，在标尺上框选第 4 至 8 小节，输入「生成电子编配」。比较 A 原版与 B 改稿。按 Esc 放弃，按 Ctrl / ⌘ + Enter 采纳。
5. 用「文件」保存 `.concorde` 工程，或导出多轨 MIDI、混音 WAV。

| 人工掌控 | 允许变化的范围 | 如何写入 |
| --- | --- | --- |
| 普通 · 0% | 整曲六轨，忽略局部框选 | 一次生成，可整体撤销 |
| 20% 至 80% | 选区内最多 5、4、3、2 轨，包含当前轨 | 逐轨选原版或改稿 |
| 专业 · 100% | 仅当前轨的选区 | 试听确认后写入 |

### 在时间轴上画自动化

六条音轨下方有「张力」和「动机」两个标签。先在张力轨的第 9 小节加一个高点，再在第 13 小节拉回中线。按空格试听，听听乐器怎样从强变弱。切到动机轨，向上画出一段弧线，主旋律就会随之抬高。试试「旁通」，可以暂时关掉一条曲线，保留原来的节点。

点空白处加节点，拖动调整，右键删除。点「节点」切到「连画」就能直接画线。两条曲线随工程保存，支持整笔撤销。下次播放和导出会应用这些变化。想让张力参与配器和节奏设计，切到普通端点「生成整首」。[参数、例子与边界](apps/desktop/README.md#自动化轨与演奏)

### 换个写法

| 在普通端输入 | 可以在工程里核对的变化 |
| --- | --- |
| `古典奏鸣` | 找到副部的旋律，再去再现段听它怎样回到主调 |
| `摇滚独奏，鼓只在副歌出现` | 两次副歌之间有独奏，鼓组在副歌外留空 |
| `配乐，鼓第5小节进入，鼓第11小节退出` | 鼓的进出点可以落在段落中间 |
| `摇滚，吉他只出现一次` | 拨弦轨只保留一个短音 |

类型菜单支持自动识别、古典、现代、配乐、摇滚、流行、电子、抒情和不限定类型。当前整曲生成支持 **4/4 拍、4 至 64 小节、最多 12 段**。默认引擎识别有限的中文指令，类型对应若干写作策略。时间轴支持张力和动机自动化。哼唱和视频同步仍在规划中。

### 接入乐器与效果器

**内置 Concorde Orchestra VST3**。Mac 安装版点轨道旁「+」或「♫」→「管弦乐」选择音色。菜单有 9 类 61 项，其中 34 项覆盖弦乐、木管、铜管、管弦打击、竖琴和键盘。整曲规划可以为有音符的空乐器槽指定音色，保留手动加载的乐器。当前附带 Apple Silicon 版本。[插件源码、依赖、Windows 构建和音色遍历测试](plugins/Orchestra/README.md)

从源码启动时，先退出工作台，运行 `npm run plugins` 安装可选宿主依赖，再运行 `npm start`。点轨道旁的「+」，选择已安装的 **VST3** 或 macOS 上的 **Audio Unit**。每轨有一个乐器插槽和一个后置效果器插槽。

插件采用离线预渲染。WAV 包含可听轨的插件声音，MIDI 包含全部轨道的演奏数据。当前不支持 VST2 和实时键盘监听。插件运行在独立进程，具有本机用户权限。请只加载信任的插件，分享工程前检查其中的路径和预设状态。[详细安装与兼容性说明](apps/desktop/README.md#加载本机乐器与效果器)

## 乐谱怎样被改写

Concorde 把音乐存成带事件 ID 的音符、段落、和声与锁定关系。举个例子，要求「最高点只碰一次小二度」时，碰撞位置取决于旋律最高点。把最高点移到别处，规则应该跟着移动。[输入乐谱](compiler/examples/peak.json)与[前后结果](compiler/examples/run/peak-results.json)展示了这个双声部例子。

| 环节 | 负责什么 | 代码入口 |
| --- | --- | --- |
| 曲式与乐句 | 确定段落、动机来源、变化方式和收尾目标 | [曲式](apps/desktop/song_form.py) · [乐句](apps/desktop/phrase_plan.py) |
| 六轨编配 | 安排进出、节奏与声部连接，回读实际音符检查结果 | [编配](apps/desktop/arrangement.py) · [配器](apps/desktop/orchestration.py) · [声部](apps/desktop/part_writing.py) |
| 乐理编译器 | 分别分析和声、复调、曲式、配器与现代音乐特征，允许标注有意偏离 | [规则说明](compiler/THEORY.md) · [实现](compiler/src) |
| 模型与编辑 | 限定允许修改的音符，复核返回值，向工作台提供可试听的版本 | [助手](apps/desktop/assistant_engine.py) · [编辑会话](apps/desktop/session.py) |

**AI 作曲**　默认使用本地 MIDI 模型。选音符或 Shift 拖选拍段，按 ⌘K / Ctrl+K 局部改写，或点「模型建议」试听后采纳。⌘J / Ctrl+J 可按事件行改写。也可在模型设置中[显式连接云端](apps/desktop/CLOUD.md)。

**手工与离线编配**　无需密钥可自行写谱。选择「纯规则编配」启用原有编配器，相关曲式示例和效果数据只描述离线版本。

**本地配乐模型**　[Concorde MIDI v3 · 7B](ml/models/concorde-midi-v3) 在 10–16 条发声轨的作品上训练，支持每拍 480 格。先用 Python 3.11 运行 `python ml/midi/setup_desktop.py --version v3`，然后 `npm start`。仓库内附 LoRA，首次安装单独下载基座。也可选择较小的 [v2](ml/models/concorde-midi-v2)。

**音乐意图**　在普通模式输入要求，选「文件 → 解析音乐意图…」检查并单独调整速度、密度、留白等参数。仅纯规则模式下，同一个起点输入「写8小节配乐」或「请帮我创作一首八小节的电影配乐！」会得到同一份乐谱。[支持的表达、参数与 JSON 用法](apps/desktop/README.md#音乐意图)

**录制与离线回放**　采纳后选「文件 → 导出上次采纳的生成记录」，再用「文件 → 离线回放生成记录」在新工程中复现。回放无需 API Key，会重新执行本地检查并核对乐谱。记录含原谱和对话，请谨慎分享。[操作与命令行示例](apps/desktop/README.md#录制与离线回放)

要查看模型收到的内容，可以沿着一个真实片段读下去。[生成请求](compiler/examples/run/piano.generate.json) → [持续音冲突诊断](compiler/examples/run/piano.review.json) → [单音修改](compiler/examples/run/piano.patch.json) → [复检](compiler/examples/run/piano.after.json)。这组演示由确定性规则给出修改，未调用模型。

## 研究与复现

**副歌前的半拍，要不要多弹一个音？** [听 48 秒对照](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/examples/Concorde-One-Note.mp3)。前 24 秒每 8 秒换一次，依次为留空、提前半拍弹、落在副歌第一拍。后 24 秒单听拨弦轨。三个版本的 MIDI 见[研究 03](research/03-writing.md)。

| 研究 | 问题 |
| --- | --- |
| [01 · 动机与符号生成](research/01-motif.md) · [30 秒试听](research/Concorde-Motif-Study.wav) | 和声改变时，应该保留音程、调内位置，还是和弦里的角色？ |
| [02 · 配乐中的动机演化](research/priors/README.md) · [证据索引](research/priors/evidence.json) | 同一主题如何通过局部伸缩、分声部和片段回归改变叙事？ |
| [03 · 不同写法中的时间与声部](research/03-writing.md) · [统计复核](research/experiments/space) | 主旋律一停，副旋律就该进来吗？从 239 份 POP909 编配和八组原型输出检验这个直觉。 |

在仓库根目录运行以下命令。Windows 将 `python3` 换为 `py -3`。

~~~sh
npm test
python3 -m unittest discover -s apps/desktop
npm run demo
node compiler/cli.mjs pair compiler/examples/peak.json
npm run eval
~~~

[编译器使用指南](compiler/README.md)和[早期语料报告](compiler/RESULTS.md)记录了 imwwhywhy 贡献的编译器工作与实验范围。语料统计、规则单测和听众偏好是三类不同证据。需要原始语料时先读[数据来源与使用说明](datasets/README.md)。使用稀疏克隆的开发者可以用 `git sparse-checkout add datasets pipelines` 获取相关目录，下载量较大。

## 开发导航

当前桌面入口是 [Python / Tk 工作台](apps/desktop/main.py)，乐理编译器运行在 Node.js。早期 [Swift 原型](experiments/macos-swift) 留作实验记录。架构文档中的训练和多模态方案仍有待实现。

[产品目标](mission.md) · [规格与验收](spec.md) · [技术选型](tech-stack.md) · [路线图](roadmap.md) · [架构与接口](docs/architecture.md) · [模型与评测](ml)
