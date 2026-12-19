# 整曲语义意图（P2.0）

[semantic_intent.py](semantic_intent.py) 提供本地分析、编辑和整曲生成入口。右侧 [Composer](composer.py) 使用语义草稿，直接生成和不带 `--semantic` 的解析命令仍使用 `concorde.intent/1`。桌面端的 `composer.analyze` 会额外保留从原文消失的锁定项。锁定已采纳的推断后，冲突要求须由用户处理。以下命令只生成本地文件，不需要配置模型。请在仓库根目录运行，输出文件名需尚未使用。

~~~sh
python apps/desktop/harness_replay.py intent "我想写一段有点孤独的雨夜音乐，钢琴开头，后面慢慢加入弦乐，最后变得震撼。" --semantic --suggest "分解和弦" -o rain.intent.json
python apps/desktop/harness_replay.py record --intent-file rain.intent.json --set density=35 -o rain.concorde-run
python apps/desktop/harness_replay.py replay rain.concorde-run
~~~

## 查看和修改

进入 `apps/desktop` 后在 Python 中执行以下示例。

~~~python
import json
import semantic_intent as sem

raw = "我想写一段有点孤独的雨夜音乐，钢琴开头，后面慢慢加入弦乐，最后变得震撼。"
doc = sem.analyze(raw, suggestions=["分解和弦"])
for i in doc.items:
    print(i.ref, i.source, i.evidence, i.value.text, i.value.scope,
          i.value.parameters, i.value.support, i.decision.status, i.decision.locked)

minor = next(i.ref for i in doc.items if i.value.concept == "harmony.minor")
piano = next(i.ref for i in doc.items if i.value.concept == "instrument.piano")
arp = next(i.ref for i in doc.items if i.source == "ai")
doc = doc.decide(minor, "reject").decide(piano, "lock")
doc = doc.add("密度35").with_values({"density": "40"})
doc = sem.analyze(raw, previous=doc)
assert "分解和弦" not in doc.compile().request
doc = doc.decide(arp, "accept")
assert "分解和弦" in doc.compile().request
assert sem.Document.from_packet(json.loads(json.dumps(doc.packet()))) == doc

changed = doc.decide(piano, "unlock").decide(piano, "edit", "第2小节加入钢琴")
restored = changed.decide(piano, "restore").decide(minor, "restore")
print(restored.compile().intent.packet(), restored.compile().request)
~~~

| 来源 | 初始状态 | 含义 |
| --- | --- | --- |
| explicit | accepted | 原文明示要求 |
| inferred | pending | 本地推断，例如由孤独联想到抒情、小调或慢板 |
| local | pending | 本地词条关联与创作规则给出的建议 |
| ai | pending | 云端返回并通过本地校验的候选，也可用 `add(text, source="ai")` 模拟 |
| unresolved | pending | 未识别的短句。完整原文保存在 `raw` |
| manual | accepted | 用户手动添加 |
| legacy | accepted | 由旧文件导入，原文依据为空 |

每次操作返回新文档。以 `ref` 定位原始项，`original` 和 `evidence` 保留来源内容，`decision` 记录采纳状态、锁定和替换值，`value` 返回当前内容。`reject` 将状态改为 `rejected`，`accept` 采纳当前内容，`restore` 清除修改并恢复初始状态。锁定后先用 `unlock` 解锁。重复分析依据原始项的来源、概念、范围和内容匹配决定，手动项保留。原文变化后，仍适用的 AI 建议需再次传入。新分析中已消失的要求不会参与生成。

## Composer 创作建议

「分析意图」和「重新分析 · 本地」不联网。选择或悬停建议可查看来源、执行能力、关联原文与理由。可以逐项采纳、拒绝或换组。换组仅替换待选建议，拒绝记录在当前草稿内跨来源生效。「批量预览」会再次核对现有要求、禁用轨道和冲突，点击「确认批量采用」后才修改草稿。点击「按确认意图生成」才会提交生成。

连接模型后，只有点击「云端分析」或「云端换一组」才会请求云端建议，每次一次，可能计费。发送原文、已采纳和拒绝的决定、锁定状态、换组时需避开的词条和工程摘要。摘要仅含速度、总小节数、当前段序号和小节范围、段数、活跃轨道及锁音数量。分析不发送音符、历史对话、工程路径或插件信息。30 秒未返回、取消或上下文变化时丢弃结果，无法撤回已发送的请求。失败后可主动选「重新分析 · 本地」。整曲生成仍遵循 [原有云端约定](CLOUD.md)。

[`suggestions.py`](suggestions.py) 的 `summary` 提取摘要，`local` 与 `payload` / `decode` 分别生成本地候选和处理云端请求，`preview` 返回拟采用的文档与变更列表。模型只提供候选 ID、参数、范围、引文和理由。只接受整曲或轨道首次进入小节（`enter:3` 等）。未知 ID、越界值、未支持能力会被过滤，未匹配原文的引文会清空。可选字段 `reason` 仅用于展示，不进入生成指令。

## 执行与保存

- `doc.compile()` 只处理已采纳项。手动值优先于推断，互相抵触的明确要求会引发 `RequestIssue`，需修改或拒绝其中一项。段落表包含总长，修改时应一起调整。
- 返回值的 `intent` 是原有执行对象，`intent.contract()` 提供约束。`request` 只拼接当前采纳的创作参考。钢琴开头要求主轨在第一小节起音，其他轨道仍可演奏。弦乐渐入仅能约束和声轨至少起音一次，具体时间和渐入方式留作参考。分解和弦、小调目前也只供创作参考。标记“暂未支持”的内容保存在文档中。
- 调用 `harness_replay.record(..., intent=doc)` 时直接传文档。录制层将原文保留在本地 `input.prompt`，按投影填写 `input.request` 和 `input.intent`。回放直接使用冻结的执行参数。不要把文档原文另行拼回生成请求。
- `doc.packet()` 生成可另存的 JSON 数据。`sem.Document.from_packet(packet)` 同时读取两个版本，读取时不会改写文件。生成记录用于复现乐谱，需要继续编辑来源和决定时请另存语义文档。
