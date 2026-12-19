# concorde.music-ir/1

[完整短剧 JSON](../scene-examples/A-drama.music-ir.json) · [编译结果与实测](../scene-examples/A-drama.compiled.json) · [可重开工程](../scene-examples/A-drama.concorde)

## 从场景到乐谱

“前10秒有对白”产生显式对白范围 [0, 10)，以及两张可取消的规则卡片。Dialogue Underscoring 把该区间内起音的力度上限设为 48。Sparse Texture 设置全曲密度 30、留白 75。后者作为编配倾向，无法保证固定音符数量。

“第14秒镜头切到戒指”保留原始秒数，规则建议从 11856 到 12096 tick 全体休止，在 12096 tick 放入音高 67、力度 108、时值 180 tick 的 Hit Point。“心里一凉”在同一位置加入音高 59 和 60、力度 86、时值 360 tick 的小二度。两张卡可以分别取消。末小节用 G 大三和弦和低音 G 近似半终止。

| 字段 | 读写约定 |
| --- | --- |
| schema / meter / ppq | 版本固定，当前支持 4/4、每四分音符 480 tick |
| raw_text / scene / narrative_events | 完整原文、场景摘要、子句和显式时间范围。保留人物、事件、动作、镜头、情绪、目的、结尾和限制 |
| bpm / bars / global_settings | 50–190 BPM、4–64 小节和曲风 |
| time_markers | 原始秒数、目标 tick、小节号、小节起点和带符号偏差 |
| music_concepts / execution_capabilities | 按卡片顺序列出当前概念及本地支持等级。多处重音会有相同概念和不同事件 ID |
| timeline_events | 包含未选卡片和替代方案。每项含 id、concept_id、origin、source、confirmed、locked、start、end、track、parameters、defaults、modified、alternatives、label、reason、execution_level |
| accepted_suggestions / rejected_suggestions | 当前采用和未采用的事件 ID。是否经用户操作确认另看 confirmed |
| locked_parameters | 事件 ID 到锁定字段和值的映射。值不一致时拒绝载入 |
| track_constraints | cues、forbidden、protected_bars、locked_notes、inferred_entries。后者关联可拒绝的自动进鼓卡片 |
| hard_constraints / soft_preferences / warnings | 原文无法同时满足的硬要求、情绪偏好和推断提示。可执行的保护范围与禁用轨道在 track_constraints 和 Intent 中 |
| base_intent / intent | 基础意图与编译后的快照。发生冲突时后者为空。读回时重新编译核对，不信任过期快照 |

**来源**使用 explicit、rule、llm、manual 和 confirmed。origin 记录初始出处，source 与 confirmed 记录编辑和确认。程序只对已选项产生条件，参考与不支持项不写入执行参数。参数区间和枚举来自词典。版本、字段、概念、类型、范围、轨道或选择状态不符会抛出校验错误。升级协议应显式迁移旧包，保留原文件。

## 时间语义

事件窗口为左闭右开，单位秒。目标 tick 为 round(seconds × BPM × 480 / 60)。小节号从 1 开始，按最近小节、半值取偶并限制在乐曲内。超出总时长仍报错。14 秒在 108 BPM 为 12096 tick，第 7 小节起点 11520 tick，即 13.333 秒，偏差 −0.667 秒。

- 乐器进出沿用小节规则，可能晚于小节起点发音。查看实际首音以工程为准。
- 精确音符事件使用 alignment_mode 为 tick，tolerance_ticks 为 1。这个数值是对齐目标。演奏律动可能影响实际输出，请核对 actual_tick。原始标记的 actual_tick 始终为空，编译结果 applied.events 中按生成后的演奏谱测得首音。休止和力度上限没有单一入音，保持为空。
- MIDI 标准允许更宽音域。Concorde 工程限制为 36–84，力度为 1–127。键盘与鼓组最多同时八音，其余单声部。保护区、音符锁和主旋律保护优先，冲突会停止采纳。

## 离线重用

在 apps/desktop 下用项目 Python 执行以下代码。更换输入工程也会更换动机和锁定音符。复现原作请用 .concorde-run，文件中包含当时的原谱与参数。

```python
from pathlib import Path
from file_menu import blank_score
from music_ir import MusicIR
from generation_engine import GenerationRequest, RuleEngine

ir = MusicIR.from_json(Path("../../scene-examples/A-drama.music-ir.json").read_text(encoding="utf-8"))
ir.change("sparse", "density", 38)
ir.lock("sparse", "density", True)
plan = ir.compile()
print(plan.checked().packet(), plan.conditions)
result = RuleEngine().generate(GenerationRequest.from_ir(blank_score(), ir))
print(result.applied_constraints["events"])
```

工程仍为 concorde.project/1，附加字段 music_ir 位于工程顶层，不进入 score。旧工程可直接打开。旧版软件另存时可能移除这项扩展，请同时保留独立 IR。
