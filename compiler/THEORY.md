# 音乐规则编译器 · 0.2

保留原有 pair、generate、review、features 和 scan 接口。新增 analyze 命令和可选 theory 字段。原始数据集报告与示例对应 0.1，尚未对 0.2 重跑全库。

~~~sh
node compiler/cli.mjs analyze compiler/examples/modern.json
node compiler/cli.mjs pair compiler/examples/peak.json
npm test
~~~

[参考谱例](examples/modern.json) 可直接编辑。时间为从零开始的四分音符，区间左闭右开。各声部事件依次为 ID、起点、时长、MIDI 音高、力度、连音标志。和弦和段落标注依次为起点、终点、名称。支持单文件或用短横线读取标准输入。

## 五个独立模块

| 目录 | 特征 | 限制 |
|---|---|---|
| [和声](src/core/harmony.mjs) | Kernel 表示音相对调中心的距离与调式音级，Shell 描述相对当前和弦根音的位置及成员身份。延音遇和弦变化会重新切片 | 支持 maj、min、dorian、mixolydian。只对连续单声部大调 4→3 与 7→1 提出半音解决建议。未知和弦返回 null |
| [复调](src/core/counterpoint.mjs) | 统计相邻同时发声区间、平行五八度、交叉及运动方向 | 需要两条单声部。休止打断进行，声部重叠不假定隐含分声 |
| [曲式](src/core/form.mjs) | 对同名段落比较相对首音的音程序列与起音位置，区分再现和变形 | 需显式段落边界，至少三个起音，不自动识别曲式 |
| [配器](src/core/orchestration.mjs) | 给定乐器实音域与最大发声数，检查重叠与越界 | 不推断未知乐器或自动补写移调记谱。打击乐键号不计为音域 |
| [现代音乐](src/modern/index.mjs) | 弱位重音、跨拍延音、严格平行和弦块和扩展和弦符号 | 固定速度网格的近似特征。切分只列候选，平行织体可以有意保留 |

理论依据见 SoundQuest 的[自由派音乐理论综述](https://soundquest.jp/about-limuth/)、[Kernel](https://soundquest.net/melody/m-1/kernel/)、[Shell](https://soundquest.jp/quest/melody/melody-mv2/tonal-gravitation-shell/)、[倾向与解决](https://soundquest.net/melody/m-1/tone-tendency-1/)和[切分](https://soundquest.jp/quest/rhythm/rhythm-mv1/syncopation/)。模块划分、阈值、规则 ID 与反馈结构是 Concorde 的工程选择。每项都只覆盖可计算的子集。

## 如何控制判定

[编译入口](src/compiler.mjs) 将 theory.enabled、policy、intentional、key、chords、sections、instruments 与 beatQN 转为检查计划。默认仅观察。可用的规则为 harmony.outside、harmony.tendency、counterpoint.parallel、counterpoint.crossing、form.return、orchestration.range、orchestration.capacity 和 modern.offbeat。

将指定规则设为 soft 产生 warning，hard 产生 error。硬约束缺少上下文时返回 unknown。intentional 必须同时匹配规则、事件、拍位和用户理由，不能覆盖硬锁。无匹配的例外出现在 unmatchedIntent。pair 在硬失败时不返回可采纳的音符。移调、倒影、锚点与锁仍由原有求解步骤处理。

模型收到的 llm.fix 给出事实、原因、位置和建议，llm.keep 保留创作指定的偏离。生成请求只对可见输入提特征。review 报告给出允许修改和必须保留的声部。收到修改后重新检查。规则解释不代表已调用语言模型，观察项也不代表乐理错误。
