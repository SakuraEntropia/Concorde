# Concorde 影视卡点配乐 · 本地验收手册

双击仓库根目录的 [Start-Scene.cmd](../Start-Scene.cmd)。也可在具备 Python 3.10+、Tk 和 Node.js 24 的环境运行 `npm start -- --scene`。Windows 启动脚本优先沿用本机已有运行时，路径失效时回退到 PATH。卡点面板默认走离线规则，支持选择[本地 7B LoRA](local-midi-integration.md)，保留工作台原有的引擎设置。默认使用固定速度、4/4 拍、480 PPQ。未指定长度时采用 16 小节，未指定速度时沿用工程 BPM，空工程为 108。

## 先听短剧

1. 选择短剧。确认原文包含前 10 秒对白、第 14 秒切到戒指、16 小节和 108 BPM。默认勾选六项，底栏应显示密度 30、留白 75 和五个时间事件。
2. 点击「专业模式」。打开第二张卡片，调整音符密度后锁定。在原文末尾添加一句，确认数值、锁定状态和勾选状态保留。解除锁定后点「恢复」。切回简洁模式，滚动时生成按钮固定不动。
3. 在「让人心里一凉」的卡片点「换种方式」，比较小二度、半音下行、短句与三全音。切换会按新手法建立默认值。已锁定的卡片须解锁后才能切换。结尾改选延迟解决时，底栏会标明不执行。选回半终止。
4. 点击时间轴上的 14 s。第 7 小节起点为 13.333 s，早 0.667 s。规则重音使用独立的 12096 tick。试听卡点会生成整曲并从映射小节前两小节开始。空格暂停或继续，F8 再进面板查看实测。时间与检查可列出每项作用范围和谱面测量。
5. 在工作台按 Ctrl+Z 撤销，或把结果保存为新工程。Ctrl+O 重开，按 F8 查看原文和卡片。打开钢琴窗，编辑音符，再用文件菜单导出多轨 MIDI 和混音 WAV。MIDI 只带演奏数据，工程另存了卡片、选择、锁和原文。
6. 切到漫剧、广告、游戏 PV，分别试听第 8 秒、第 6 秒、第 10 秒和第 20 秒。下一卡点用于切换当前目标。顶部「更多示例」保留旧四条提示和专业术语示例。建议先打开 A 工程，再用专业输入验证主旋律逐音不变。
7. 输入「全曲禁鼓，第8秒进鼓」「第6秒进鼓，第8秒进鼓」「第7秒全体休止，第7秒强制重音」「全曲渐强，第8秒渐弱」「锁定主旋律并改写主旋律」或「4小节，第50秒产品出现」。确认生成被禁用。解除一项冲突再试。把 MIDI 音高改为 99 应标红，恢复后才能生成。原谱锁与最终音符冲突时，生成阶段会保留原稿。
8. Esc 回到工作台。可用文件菜单导出上次采纳记录并离线回放。生成前可单独导出 IR 保存当前草案，已生成工程中的 IR 是当次生成快照。后续手工编辑乐谱不会反向重写当次提示。

## 四层数据流

- 原文保存在 `MusicIR.raw_text`。解析使用局部规范化副本。原有 `scene_suggestions.analyze/apply`、`concorde.intent/1` 和旧工程继续可用。
- `music_translator.translate` 先沿用 Analysis 的时间标记和 Intent 解析，按子句抽取对白、镜头、情绪和限制。规则组合来自词典，候选并非情绪的唯一写法。专业术语直接对应注册 ID。明确手法由卡片管理，取消后避免从旧解析器重复写入。
- `scene_studio` 和 `scene_controls` 共享一份 Music IR，切换视图不改变选择。按卡片 ID 合并仍适用的修改，已删除但锁定的卡片保留并提示。数值锁、手动值、确认、原文、推断依次优先。同级参数分歧和硬冲突要求显式解决。
- `music_ir_compiler` 校验选项，拆出全曲 Intent、时间事件、条件、参考和冲突。通过 `GenerationRequest` 进入 `RuleEngine` 或 `ConcordeMidiEngine`，调用原编配、保护合同及 Node 校验。模型路径先写入卡点，再由 7B 选择可写音符的音高与力度。两种路径都在混音前完成音符处理。生成和回放使用同一条路径。工程校验通过后才由工作台采纳，沿用原生导出、撤销和回放。

## 示例与边界

[示例目录](../scene-examples/) 的 A 至 D 独立从空谱生成。E 从 A 的乐谱生成，保留 A 主旋律。每组均附 `.wav`、`.mid`、`.concorde`、`.music-ir.json`、`.compiled.json` 和 `.concorde-run`。运行 `python apps/desktop/scene_examples.py` 会重新生成同名演示文件并验证读回，请先另存手工修改的示例。

| 场景 | 执行重点 | 限制 |
| --- | --- | --- |
| A 真相揭露 | 前 10 秒限制起音力度，13.722–14 秒休止，14 秒重音和相邻双音，末小节 G 大三和弦 | 半终止只重写和声与贝斯，不保证所有旋律声部形成严格终止 |
| B 漫剧觉醒 | 120 BPM，8 秒鼓击、重音和循环音型 | 冲击是鼓组 MIDI，力度对比可替换渐强，不能同时指定矛盾曲线 |
| C 品牌亮相 | 4 秒旁白，6 秒短句，末拍收尾 | 无精确 Logo 时间时用末拍 |
| D 游戏 PV | 持续低音、渐强、两处卡点、最后半拍休止 | 无黑屏秒数时按尾部处理 |
| E 专业原文 | 半音下行、重复短音、8 小节首拍小二度、属功能收尾、保护主旋律 | 震音为 MIDI 快速重复，无专用弦乐采样 |

规则面向常见中文句式、阿拉伯秒数、分秒时间码及中英文术语。复杂指代、跨句因果、省略的起止位置和否定请逐卡核对。单个画面包含多个动作时用逗号分隔并逐一标时间。固定节拍器不支持变速或视频帧锁定。内置合成器、外部乐器与插件尾音可能不同。休止以工程音符和内部演奏事件校验，不承诺第三方混响尾音完全静音。

## 回归命令

```text
python -m unittest discover -s apps/desktop
python -m unittest discover -s apps/desktop -p test_scene_suggestions.py
node --test compiler/compiler.test.mjs compiler/test/theory.test.mjs
```

Tk 测试需要图形会话，真实渲染预览文件，在操作系统音频输出边界使用替身。测试不向外部 API 发请求。更多细节见 [词典](music-theory-catalog.md)、[协议](music-ir.md) 和 [7B 接口](local-midi-integration.md)。

## 本地交付清单

| 改动 | 文件 |
| --- | --- |
| 新增词典和分析 | [music_theory_catalog.py](../apps/desktop/music_theory_catalog.py)、[music_translator.py](../apps/desktop/music_translator.py) |
| 新增协议和编译 | [music_ir.py](../apps/desktop/music_ir.py)、[music_ir_compiler.py](../apps/desktop/music_ir_compiler.py) |
| 新增生成与音符处理 | [generation_engine.py](../apps/desktop/generation_engine.py)、[music_render.py](../apps/desktop/music_render.py) |
| 本地模型与验证 | [midi_adapters.py](../apps/desktop/midi_adapters.py)、[local_midi.py](../apps/desktop/local_midi.py)、[midi_composer.py](../apps/desktop/midi_composer.py)、[desktop_worker.py](../ml/midi/desktop_worker.py)、[test_scene_engine.py](../apps/desktop/test_scene_engine.py) |
| 新增界面控件与示例 | [scene_controls.py](../apps/desktop/scene_controls.py)、[scene_examples.py](../apps/desktop/scene_examples.py) |
| 新增测试 | [test_music_semantics.py](../apps/desktop/test_music_semantics.py)、[test_scene_workflow.py](../apps/desktop/test_scene_workflow.py) |
| 修改启动、桌面与面板 | [Start-Scene.cmd](../Start-Scene.cmd)、[main.py](../apps/desktop/main.py)、[scene_studio.py](../apps/desktop/scene_studio.py)、[README.md](../apps/desktop/README.md) |
| 修改存储与回放 | [file_menu.py](../apps/desktop/file_menu.py)、[projects.py](../apps/desktop/projects.py)、[harness_replay.py](../apps/desktop/harness_replay.py) |
| 新增文档 | 本验收手册、music-theory-catalog.md、music-ir.md、local-midi-integration.md |
| 示例产物 | scene-examples 中有五组规则示例及[《潮线》漫剧与游戏 PV 对照](../scene-examples/P1-7B/)。下载整个对照目录后打开 index.html 可离线切换试听。仅随示例提供已核验的回放记录，普通工程的生成记录仍由 Git 忽略。 |

原规则示例验证通过桌面端 118 项、Node 编译器 26 项。原有 test_scene_suggestions.py 的 14 项包含在桌面端总数中。A 的 WAV 在 13.7222 秒至 14 秒之间的 6125 个立体声采样帧全部为零。实测 MIDI 重音分别位于 A 的 12096 tick、B 的 7680 tick、C 的 5184 tick 和 D 的 8640、17280 tick。E 的 52 个主旋律音符与 A 完全相同。真实 7B 验收单独运行 [四场景对照](local-midi-integration.md#验收)。
