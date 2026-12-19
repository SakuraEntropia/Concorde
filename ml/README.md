# 音乐模型实验

桌面端默认支持 [Concorde MIDI v3 · 7B](models/concorde-midi-v3/README.md)，输入为 480 PPQ 多轨音符。这里包含关系保持诊断和[本地 MIDI 配乐 LoRA 实验](midi/README.md)。[Concorde MIDI v2](models/concorde-midi-v2/README.md) 提供适配器、校验值与评测摘要。基座、训练窗口、完整日志和优化器状态保存在本地。设计依据见[总体架构第五节](../docs/architecture.md)。

从根目录运行 **npm run eval**。将 [context.json](configs/context.json) 中的候选换成模型返回的 MIDI 音高数组后，可用 node ml/evaluation/context.mjs 文件名 评测。每个候选分别比较调中心相对位置、原始有向音程和当前和弦中的功能。例子把大三度和小三度归为三音，和弦之外的音不推定功能。不可评价的维度返回 null。仅用于控制变量实验，不评价整曲质量。

训练前按作品和动机家族去重划分。实验记录至少包含基座版本、适配器版本、语料清单哈希、规则版本、随机种子、候选预算、首稿与反馈轮次。将未适配基座和 LoRA 的首稿分别评估，再加入相同的检查与修复预算。训练材料和输出默认保存在本地。
