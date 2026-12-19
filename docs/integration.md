# 电影配乐工作台 · 主干功能对照

本次整合保留 `fc8754d` 的 480 PPQ、MIDI 导入、v2/v3 进程和编译器，接入 `52d6d76` 的卡点与意图审核和 `ba2f575` 的 Music IR、本地 7B 卡点引擎及 LoRA 注册。桌面入口沿用 `refactor/score-agent` 的选区交互。下表记录实际调用位置，便于后续核查。公开仓库的 17 个分支包含主干，另有本地开发工作树。未取得的 0.9 私有实现不在此范围。

| 功能来源 | 用户入口和工作方式 | 可复用的实现 |
| --- | --- | --- |
| `fix/01-intent-track-validation`、`feat/02-music-keywords` | 识别乐器与时间约束，验证首次进入、保留主旋律 | `music_keywords.py`、`intent.py`、`edit_contract.py` |
| `feat/03-semantic-intent`、`feat/04-composer-keywords` | 分开原文、推断和用户决定，审核关键词、锁定和拒绝 | `semantic_intent.Document.compile()`、`composer.py` |
| `feat/05-semantic-suggestions`、`feat/06-keyword-audition` | 本地建议、主动云端分析和 12 个可对照试听的术语 | `suggestions.py`、`keyword_audition.py`、`keyword_examples.py` |
| `feat/07-p4-score-constraints`、`test/08-p1-p4-verified` | 写作前、返回后及自由组合采纳前检查硬约束。追加指令保留已确认决定 | `score_checks.py`、`test_acceptance.py` |
| `feat/09-music-program`、`feat/10-music-operators` | 查看与回放音乐程序，定位操作并修复片段 | `music_program.py`、`music_operators.py`、`program_repair.py` |
| `feat/12-synced-ab`、`feature/ab-preview` | 在同一位置切换 A/B，保留试听范围、临时静音和循环。曲长不同只允许整曲采纳 | `preview_engine.py`、`score_diff.py`、`audio_cache.py` |
| `feat/13-multi-candidate`、`feature/multi-candidate` | 比较最多三个本地候选，逐轨组合和冲突检查 | `candidate_manager.CandidateManager`、`compatibility_checker.py` |
| `feat/14-music-history`、`feature/music-history` | 保存快照、收藏、回到分支、区域组合、临时恢复和三个启动示例 | `version_manager.VersionGraph`、`snapshot_store.py`、`region_merge.py`、`cue_examples.py` |
| 本地 `refactor/score-agent` | Shift 拖选后右键，先看建议再确认改动。自选 API、独立评论、明确授权的关键词偏好 | `score_agent.select()`、`score_agent.brief()`、`agent_session.py`、`preferences.rank()` |
| `main` 的本地 MIDI | 默认 v3，可选 v2。整曲依赖本地编配骨架，选区只在可写事件中选择 | `local_midi.Client`、`midi_composer.generate()`、`midi_selection.py` |
| 配乐时间表 | 根据已保存的段落和工程速度定位，导出与剪辑沟通的 CSV | `cue_sheet.sections()`、`cue_sheet.timestamp()`、`cue_sheet.export()` |
| `main` 的卡点配乐和拆解建议 | F8 面板单独选择离线规则或本地 7B，工程与历史版本保存确认的卡点方案。主工作台的拆解建议用当前引擎 | `scene_suggestions.analyze()`、`scene_studio.SceneWindow`、`GenerationRequest.from_ir()`、[卡点引擎和 LoRA 注册](local-midi-integration.md) |
| 配乐试听与对照 | 以同一套合成音色渲染不同工程，离线随机切换两个等长版本 | `documentary_audio.export_wav()`、`scripts/score_documentary.py`、`scripts/blind_listen.py` |

早期预览分支与后续候选、历史分支有重叠，统一使用同一套编辑器、播放缓存和工程格式。旧启动参数通过 [start.mjs](../apps/desktop/start.mjs) 传给 [cue_examples.py](../apps/desktop/cue_examples.py)。历史研究的原始音频链接固定到实验时的提交，避免覆盖旧实验依据。

## 一个局部改稿的边界

1. `score_agent.select` 取当前轨、半开拍段和可选的事件 ID。整轨保护、锁定、跨界和连音不会被改写。被保护的选区不能当成空白区。
2. `selection_panel` 展示范围与局部建议。只有用户连接云端并点击请求才发出文字建议。云端写谱可能读取整谱，局部写入范围仍由工作台控制。纯规则多候选不访问 API。
3. `harness_replay.record` 根据已选引擎执行。v3 接收宿主构造的音符选项，云端计划可收到配乐先验和独立评论。用户要求和写权限优先于建议。切换本地与远程时清除上个引擎的对话历史。
4. `AgentSession.accept` 校验候选后写入。放弃时恢复试听前状态。生成记录可以通过 `harness_replay.replay` 离线复核。历史存档和明文生成记录需由用户自行管理。
5. `preferences.Store` 单独保存最近 200 个明确反馈，仅写关键词 ID、接受、拒绝或成对选择。关闭、重置、删除分别控制是否记录、清空历史和移除文件。至少三票且净差至少两票才重排。合成留出例从分解和弦优先变为休止优先，相反票使其恢复，继续反投会反转顺序。此测试只能说明排序方向符合预期。

## 回归入口

在仓库根目录运行。GUI 测试需要 Tk，真实设备测试将静音 PCM 送给系统设备。模型单元测试用固定响应验证受限选择，不会自动下载权重。

~~~sh
python -m unittest discover -s apps/desktop
node --test compiler/compiler.test.mjs compiler/test/theory.test.mjs
python -m unittest discover -s ml/midi
python -m unittest discover -s scripts/terms
python apps/desktop/gui_documentary.py
python apps/desktop/gui_documentary_audio.py
python apps/desktop/gui_scene_intent.py
python apps/desktop/gui_cue_examples.py
python apps/desktop/gui_preferences.py
python apps/desktop/gui_score_agent.py
python apps/desktop/gui_midi.py
python apps/desktop/gui_preview_smoke.py --silent-device
~~~

MIDI 训练工具的测试使用独立的模型依赖环境。单独验证真实权重时请按 [v3 安装说明](../ml/models/concorde-midi-v3/README.md) 准备文件。真实 API、盲听者评价和后训练分别需要可用的服务、听审记录和获准使用的语料。自动回归不会使用这些资源。

Windows 的 v3 CPU 路径用 `desktop_worker.mapped_base` 将验证过的基座映射到独立临时副本。`merge_adapter` 每次只合并一个投影，再把结果写回临时副本。小型 Qwen2 回归逐项比较普通装载与文件映射的张量、合并后的输出和原文件内容。
