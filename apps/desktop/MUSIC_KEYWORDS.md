# 音乐关键词库与支持清单

在仓库根目录运行 `python apps/desktop/music_keywords.py` 查看各类和支持等级的数量。按概念 ID 计数，别名不增加数量。校验失败会列出问题并以非零状态退出。

## 支持清单

共 93 个概念，按词库中文主名列出。64 个可在相应语法和上下文中执行，26 个只供创作参考，3 个暂未支持。可执行表示能影响编配或生成参数。只有能从工程和音符中核对的要求才有严格的成谱结论。

| 类别 | 可直接执行 | 供创作参考 | 暂未支持 |
| --- | --- | --- | --- |
| 情绪 | 紧张 | 孤独、震撼、悲伤、喜悦、不安、希望、怀旧、神秘、平静 | — |
| 场景 | 追逐、飞行 | 雨夜、水中倒影、黎明、海浪、森林、都市 | — |
| 风格 | 古典、现代、配乐、摇滚、流行、电子、抒情、极简 | — | — |
| 曲式 | 小节、赋格、回到、主歌、副歌、展开 | — | — |
| 旋律 | 主旋律、连奏、装饰音 | 级进、跳进、上行、下行 | — |
| 和声 | 持续低音、转调、借用、副属、和弦 | 终止式、大调、小调 | — |
| 节奏 | 速度、律动偏移、切分、弱起、三连音、休止 | 附点节奏 | — |
| 动机 | 变奏、重复、扩展、缩减、分裂、逆行、倒影 | 移调 | — |
| 配器 | 钢琴、弦乐、副旋律、贝斯、吉他、鼓组、键盘、延音踏板 | — | — |
| 力度 | 渐强、渐弱、先扬后抑、两次起伏、起伏、爆发、明暗 | — | 渐入 |
| 织体 | 密度、模仿、独奏 | 琶音、齐奏 | — |
| 空间 | 留白、呼吸 | — | 混响、声像 |
| 限制 | 保留主旋律、禁鼓、保留开头、全曲单声部、写满、只要鼓 | — | — |

例如「钢琴开头」检查主轨在第 1 小节首次起音。「后面慢慢加入弦乐」只要求和声轨出现，补充「第 5 小节进入弦乐」后会核对首次起音的小节。渐入的听感仍需自己判断。「全程无鼓」检查鼓组轨没有音符，手动静音无法代替这个要求。

「分解和弦」是「琶音」的别名，支持[独立试听](#关键词独立试听p32)。采纳后会进入模型参考文字，离线编配不会照搬示例。拒绝「小调」会移除这项推断，也不会自动指定大调。

## 查询示例

进入 `apps/desktop` 后启动 Python，执行以下示例。只使用本地模块，无需打开桌面窗口、加载工程或配置模型。

```python
import music_keywords as kw
import intent

piano, = kw.lookup("instrument.piano")
assert kw.lookup("ＰＩＡＮＯ") == kw.lookup("钢琴") == (piano,)
assert piano.mapping == ("cues", "upper")
assert kw.lookup("抒情")[0].mapping == ("genre", "抒情")
assert kw.lookup("三连拍") == kw.lookup("Triplet")
print([k.zh for k in kw.lookup(category="节奏")])
print(kw.lookup("倒影", category="motif")[0].explanation)

result = intent.analyze("八小节配乐，孤独的雨夜。第5小节加入弦乐，不要三连音")
for hit in result.hits:
    item = kw.BY_ID[hit.id]
    print(hit.text, hit.negated, item.zh, item.support, item.explanation)
assert result.actions == (intent.TrackAction("instrument.strings", "keys", "enter", 5),)
assert result.intent.cues == (("keys", "enter", 5),)
assert not result.intent.techniques
assert result.intent.packet()["schema"] == "concorde.intent/1"
assert not kw.validate()
```

- `lookup(query, category=...)` 返回元组，可按 ID、中英文名、别名精确查询。类别可用中文名或英文键。未命中返回空元组。仅提供类别时列出该类所有概念。
- `scan(text)` 按起始位置和最长词识别，位置为去除首尾空白并做 NFKC、casefold 后的左闭右开下标。它保留否定标志。固定短语“禁鼓”是正向命中的限制。“倒影”单查会返回两个义项，句中默认指音程倒影，“水面上的倒影”指场景。
- `intent.analyze` 复用 `intent.parse` 的解析过程。`hits` 用于解释原词，`actions` 记录明确的轨道指令，按解析规则收集。范围随动作解释，`enter/exit/muteBar` 取从 1 开始的小节号，`muteFirst/onlyFirst` 取开头小节数，`onlyIn/enterIn` 取段名，`onlyLast` 指末小节，`required/forbid` 作用于全曲。后几种无数值范围时用空串。执行用 `intent`，其中可能已合并冗余窗口。解释数据不写入意图包或回放。
- “鼓组，从第3小节进入”允许逗号连接独立主语。句号、分号、换行会切断绑定。前两小节无鼓与第三小节进鼓可以共存。全程禁鼓与第三小节进鼓会抛出 `RequestIssue`。

## 数据和执行边界

每条 `Keyword` 的 ID 前缀给出类别。参数元组列出可调字段和闭区间或可选值，空元组表示无独立旋钮。固定映射由 `mapping` 的意图字段和目标值表示。数值控制使用 `number`，轨道指令使用角色 ID，`forbidden` 的 `except_drums` 表示排除鼓以外的轨道。词条关联与互斥建议通过 ID 引用，空元组表示没有声明。进出冲突、范围和保护约束仍由意图与编辑契约校验。

| 来源与兼容接口 | 执行范围 |
| --- | --- |
| `TECHNIQUES`、`GENRES`、`STYLE_HINTS` | 技法进入乐谱写入器或曲式模板。追逐、飞行需配乐模板，极简需现代模板。段落名称需箭头段落表。 |
| `RANGES`、`PARAMETERS`、`TEMPOS`、`SWITCHES`、`TOGGLES`、`PRESETS` | 数值优先于形容词。曲线与演奏控制继续使用既有参数，手绘曲线优先。 |
| `ALIASES`、进出语法与 `edit_contract` | 乐器词指定六轨角色。钢琴映射主轨，弦乐映射和声轨。单独提到乐器不强制发声，也不加载音色。钢琴不会隐式选择抒情。历史 `concorde.run/1` 另保留原始文本规则。 |
| `support`、`audition` | “可直接执行”表示在相应语法和上下文下有现成执行路径。“供创作参考”和“暂未支持”无执行映射。孤独、雨夜和震撼仅供参考。渐入、混响、声像尚无对应意图控制。 |

`audition` 描述工程能力。`score` 表示能随离线生成的工程试听，`none` 表示没有标注工程试听能力。规则只解释已登记的表达和有限上下文，不承担自由文本的完整语义推断。

## 关键词独立试听（P3.2）

在「分析意图」中选中关键词或待选建议，点「试听示例」。也可以在「＋ 添加关键词」中搜索并选中词条。按「原版」「效果」比较同一段四拍乐句，按「停止」或关闭窗口结束。切换示例会停止上一段。工程播放中请先暂停。教学示例只演示关键词含义，最终作品的听感可能不同。

支持上行旋律、下行旋律、重复、模仿、倒影、逆行、移调、三连音、切分、分解和弦（琶音）、渐强、持续低音。按概念 ID 查 `keyword_examples.EXAMPLES.get(word.id)`，没有示例时界面禁用试听。示例提供 `hint`、`original` 和 `effect`。`keyword_examples.score(clip)` 返回一份新的六轨音符事件，可直接交给 `audio.render`。示例清单独立于生成算子和执行等级，例如移调仍是参考词。

示例使用工程当前 BPM 和内置音色，临时缓存按声部、音符事件、速度和采样率区分，至多保留 32 段。试听不读取工程音符、不加载插件、不请求模型，也不会采纳建议。可运行 `python apps/desktop/gui_keyword_audition.py` 用临时工程和模拟设备检查交互。

新增概念时在 [music_keywords.py](music_keywords.py) 的 `KEYWORDS` 使用已有构造函数，避免复用旧 ID。确有多义的词应同步声明 `SENSES`、补充分义规则和测试。运行统计校验与 `python -m unittest discover -s apps/desktop -p test_music_keywords.py`。
