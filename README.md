# Concorde · 电影配乐工作台

从两小节动机出发，写一段能和画面一起呼吸的配乐。Concorde 在本机打开六轨乐谱，按段落显示入点、出点和时长。你可以框住一个转场，听几个不同的改法，再决定留下哪几轨。

**[听《潮线》 · 48 秒](docs/examples/Tide-Line.mp3)**　[下载同步导听页](docs/examples/Tide-Line.html)　[打开工程](apps/desktop/assets/Tide-Line.concorde)　[六轨 MIDI](docs/examples/Tide-Line.mid)　[开头动机](docs/examples/Tide-Line-Motif.mid)　[配乐时间表](docs/examples/Tide-Line.csv)

[![《潮线》六轨配乐图，口述段主旋律退出，破浪段全体进入](docs/examples/Tide-Line.svg)](docs/documentary.md)

## 先听一场戏

[下载《潮线》离线试听包（约 20 MB）](docs/examples/Tide-Line-Film-Score.zip)　解压后用浏览器打开 `Tide-Line-Documentary.html`，点击「听原稿」和「听 Concorde MIDI v3」比较同一段。包内另有两版无损 WAV、可编辑工程和 MIDI。

《潮线》是一段为海岸纪录片设想的原创配乐。开头的钢琴从 A 跳到 D，再走到 E、F。**00:12** 让出前景，留给口述者。**00:24** 海浪越过堤岸，主题和打击一起回来。**00:36** 鼓声停下，旋律收在低一个八度的 D。试着只听后两段，比较相同的主题如何换了语气。

这份乐谱由人工编写，预览用可复现的合成音色渲染，供生成和改稿时对照。桌面内置音色、MIDI 播放器和外部乐器的声音可能不同。[纪录片分镜、试听和复现方法](docs/documentary.md)

**[听 v3 变奏](docs/examples/Tide-Line-v3.mp3)**　[改稿工程](docs/examples/Tide-Line-v3.concorde)　[改稿 MIDI](docs/examples/Tide-Line-v3.mid)　[逐音记录](docs/examples/Tide-Line-v3.json)

从 00:27 开始听两版。Concorde MIDI v3 在第 10–11 小节的七个位置选择音高，实际改变了第 11 小节的四个音。原句在 00:30 再次冲向高音 A，变奏从 D 出发，经过 G 和 E，落回 D。其余五轨、节奏与力度相同。

## 在桌面打开

需要 Node.js 24 和带 Tk 的 Python 3.10 或更高版本。Windows 上双击 `Concorde.bat`，macOS 上运行 `./Concorde.command`。已有源码也可以在仓库根目录运行以下命令。

~~~sh
npm start
~~~

点「纪录片 / 潮线」，或选「文件 → 打开纪录片配乐 · 潮线」。按空格播放。点击轨道左上方的「时间表」，双击「破浪」，标尺会选中第 9–12 小节。时间从本工程的零点算起，按固定速度换算，支持导出 CSV。

按 **F8** 打开「卡点配乐」，选「纪录片」，试听 24 秒处的鼓组入点。卡点面板默认用离线规则，也能单独选择[本地 7B 或已注册的 LoRA](docs/local-midi-integration.md)。在工作台输入框点「拆解建议」则沿用工作台的引擎。核对画面时间、段落与乐器进出，再确认生成。乐器进出对齐到最近的小节，独立重音和休止支持 480 PPQ。

![Concorde 桌面工作台打开潮线，显示六轨、选区配乐面板和时间标尺](docs/examples/Tide-Line-Desktop.png)

第一次试改可以直接运行以下离线示例。它们使用同一份乐谱，不访问模型服务，保存时会请你选择新文件。

| 命令 | 打开后可以做什么 |
| --- | --- |
| `npm run demo` | 在破浪段比较 A/B，按住 R 暂听原版，松开回到改稿 |
| `npm start -- --multi-demo` | 在同一拍位比较三种配器，逐轨组合后检查冲突 |
| `npm start -- --history-demo` | 查看六个历史节点，回到分支起点或试听组合版本 |

## 用自己的动机写新段落

1. 新建工程，点「试写动机」，或导入 [两小节 MIDI](docs/examples/Tide-Line-Motif.mid)。导入短片段会补足四小节，前两小节是原始素材。
2. 写下「人物在门口停下，认出旧友。写成 8 小节电影配乐，保留前两小节每个音，第 3 至 4 小节主旋律留白，第 5 小节低音进入，全程无鼓」。点「分析意图」，检查要保留的音符、乐器进出和禁令。自由描述的叙事效果需要试听判断。
3. 选择生成方式。整曲写作可以从动机发展到回归。想限制改动，按 Shift 拖选钢琴窗后右键，选「下一步建议」或「描述这段怎么改」。标尺框选只指定试听范围，按 Ctrl / ⌘ + K 才把它交给局部改写。
4. 试听候选，检查锁、边界和声部。采纳后可撤销，也能在「文件 → 创作历史」继续另一条分支。保存 `.concorde` 可保留编辑信息，交给剪辑或其他 DAW 时可导出 MIDI、WAV 和配乐时间表。

想用《潮线》的音色听自己的版本，选「文件 → 导出配乐试听 WAV…」。这项导出使用本机的 NumPy，保留当前试听版本、速度和静音状态，忽略外部插件。使用自己的插件链时选「导出混音 WAV…」。[复现《门前》的动机续写，比较规则版与 v3](docs/documentary.md#门前的两种续写)

## 选择创作引擎

| 入口 | 工作方式 | 需要准备 |
| --- | --- | --- |
| 本地 v3 · 默认 | 宿主安排曲式、节奏和可写位置，Concorde MIDI v3 在允许的音高、力度与改稿方案中选择，精度为 480 PPQ | [7B 基座、微调适配器与校验](ml/models/concorde-midi-v3/README.md) |
| 纯规则编配 | 本地关键词、编配器、音乐程序与多候选。适合没有安装权重时先做对照 | 无需密钥或训练集 |
| 云端配乐 | 用户明确连接 DeepSeek 后，模型根据动机、场景先验和限制制定计划并写谱。独立评论默认关闭，生成器可忽略评论 | [连接自己的 API Key，了解发出的内容和可能费用](apps/desktop/CLOUD.md) |

「文件 → 模型设置 · 本地 / API」可以切换引擎。缺少权重时会提示配置。模型失败时保留原稿，不自动转发给另一家服务。多候选、历史示例和本地关键词指导使用本地规则。当前桌面端支持 4/4、50–190 BPM、最多 64 小节和六个角色。画面与旁白由你描述，工作台未接入视频时间线。

**本地偏好默认关闭。** 在「分析意图 → 偏好」中可开启、暂停、查看、重置或删除。只有另行确认的关键词反馈和主动比较进入本机排序。试听、浏览、工程内容与密钥不进入偏好文件，偏好不会发送给模型。保存 F8 卡点工程时，场景原文和卡片会随工程及对应历史版本保存。显式导出的生成记录可能含乐谱和对话，分享前请先检查。

## 开发与验证

[桌面操作手册](apps/desktop/README.md) · [分支功能与主干接口](docs/integration.md) · [配乐 Agent 架构](apps/desktop/AGENT_ARCHITECTURE.md) · [关键词](apps/desktop/MUSIC_KEYWORDS.md) · [语义意图](apps/desktop/SEMANTIC_INTENT.md) · [音乐程序](apps/desktop/MUSIC_PROGRAM.md) · [编译器](compiler/README.md)

~~~sh
python -m unittest discover -s apps/desktop
node --test compiler/compiler.test.mjs compiler/test/theory.test.mjs
python apps/desktop/gui_documentary.py
python apps/desktop/gui_cue_examples.py
~~~

交互测试需要 Tk 桌面会话。自动检查能验证工程、选区、排序和重放，真实听感需要另行盲听。[渐强与渐弱的重排实验](scripts/terms/README.md)使用合成样例和模拟分数，独立于桌面偏好和模型权重。历史编译器演示保留为 `npm run demo:compiler`。研究资料见[乐句与声部交接](research/04-phrasing.md)和[主题回归](research/05-return.md)。
