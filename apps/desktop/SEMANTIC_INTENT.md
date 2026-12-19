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
| ai | pending | 由 `suggestions` 或 `add(text, source="ai")` 输入的模拟建议 |
| unresolved | pending | 未识别的短句。完整原文保存在 `raw` |
| manual | accepted | 用户手动添加 |
| legacy | accepted | 由旧文件导入，原文依据为空 |

每次操作返回新文档。以 `ref` 定位原始项，`original` 和 `evidence` 保留来源内容，`decision` 记录采纳状态、锁定和替换值，`value` 返回当前内容。`reject` 将状态改为 `rejected`，`accept` 采纳当前内容，`restore` 清除修改并恢复初始状态。锁定后先用 `unlock` 解锁。重复分析依据原始项的来源、概念、范围和内容匹配决定，手动项保留。原文变化后，仍适用的 AI 建议需再次传入。新分析中已消失的要求不会参与生成。

## 执行与保存

- `doc.compile()` 只处理已采纳项。手动值优先于推断，互相抵触的明确要求会引发 `RequestIssue`，需修改或拒绝其中一项。段落表包含总长，修改时应一起调整。
- 返回值的 `intent` 是原有执行对象，`intent.contract()` 提供约束。`request` 只拼接当前采纳的创作参考。钢琴开头要求主轨在第一小节起音，其他轨道仍可演奏。弦乐渐入仅能约束和声轨至少起音一次，具体时间和渐入方式留作参考。分解和弦、小调目前也只供创作参考。标记“暂未支持”的内容保存在文档中。
- 调用 `harness_replay.record(..., intent=doc)` 时直接传文档。录制层将原文保留在本地 `input.prompt`，按投影填写 `input.request` 和 `input.intent`。回放直接使用冻结的执行参数。不要把文档原文另行拼回生成请求。
- `doc.packet()` 生成可另存的 JSON 数据。`sem.Document.from_packet(packet)` 同时读取两个版本，读取时不会改写文件。生成记录用于复现乐谱，需要继续编辑来源和决定时请另存语义文档。
