# 数据来源与使用边界

[项目数据清单](catalog.json) 索引配乐对照、公开谱例、乐理概念、原创练习和 POP909。[团队提交的 V1](https://github.com/SakuraEntropia/Concorde/blob/874993e547e5b206c9b91ec629eab305547d0998/datasets/symbolic-music-dataset-v1/README.md) 提供四个原始归档、校验和及拆分说明。V1 中另有 Groove MIDI、BabySlakh 和曲式标注。以团队 README 为归档版本依据。

- [先验](../research/priors/priors.json) 中有 8 种生成操作和 1 项隔离策略。P13 至 P15 保留为待复核案例，不用于监督。
- [编译脚本](../pipelines/data/compile_priors.py) 将操作映射到证据编号，检查隔离项。可选读取独立解压目录中的 POP909 主旋律，统计相邻起音音程绝对值。同一时刻取最高音，不跨作品拼接。
- [规则快照](rules.json) 中的 pop909 为 null，表示尚未从全量 MIDI 构建统计。本轮独立取样只检验过 239 首，未固化为全库阈值。V1 已收录该原包，不要将它与独立副本重复计数。
- 全库统计仅适合语料描述。训练或留出测试时必须只在训练作品上拟合规则，另存拆分清单、哈希和版本。当前脚本不负责生成训练拆分。罕见音程只能提示风格差异。

## 复现

生成基础映射只需 Python 3。若要统计 POP909，请先核对 V1 的 SHA-256，按其说明解包到独立本地目录，再把内层 raw/POP909.zip 解压到另一个分析目录，保留原压缩包。第二条命令还需要 Python 包 mido。路径用实际分析目录替换。

~~~sh
python3 pipelines/data/compile_priors.py --out /tmp/concorde-base.json
python3 pipelines/data/compile_priors.py --pop909 /path/to/POP909 --out /tmp/concorde-pop909.json
~~~

统计输出中 complete 要求编号 001 至 909 全部唯一有效。研究数据的许可、参赛资格和部署范围需分别核实。个人音频、自动转写全文、第三方论文和个人凭据不属于本次研究交付。
