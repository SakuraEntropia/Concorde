# Loopin Dataset V1.0

这套符号音乐数据用于研究旋律、伴奏与节奏的关系。Concorde 可用它测试 MIDI 事件读取、动机截取和声部补全。曲库没有标注模仿、倒影或声部锁定关系，不能直接作为这些约束的评测答案。数据集独立于 DAW 设计和运行环境。

## 使用方法

将下列四个 ZIP 下载到同一目录，分别解压到同一个目标目录。四包共 289 个文件，路径互不重复，共用根目录 `Loopin-Dataset-V1.0/`。无需按字节拼接。

| 文件 | 内容 |
| --- | --- |
| [01-core.zip](01-core.zip) | 数据说明、统计、脚本、验证集和测试集、Groove MIDI、BabySlakh 分轨和 POP909 结构标注 |
| [02-train.zip](02-train.zip) | 训练集，含 4 小节、16 小节及变长鼓花 |
| [03-songs.zip](03-songs.zip) | 完整的标准化事件表 `data/songs.jsonl` |
| [04-pop909.zip](04-pop909.zip) | 原始 `raw/POP909.zip`，保留内部压缩包供脚本读取 |

在解压目录用 Node.js 24 检查数据并读取一条示例。

```sh
cd Loopin-Dataset-V1.0
node scripts/check.cjs
node scripts/load.cjs train clips4 melody_to_keys
```

完整说明和分区规则见解压后的 README。2,079 条来源记录生成 19,004 条片段，其中训练集 15,367 条、验证集 1,866 条、测试集 1,771 条。同一作品的不同窗口可能重叠。能量曲线由音符统计得到，评估时应使用独立绘制的曲线。此版本仅含符号数据及其标注，无音频或模型权重。

## 来源和署名

- Music X Lab 的 [POP909](https://github.com/music-x-lab/POP909-Dataset) 和 Shuqi Dai 等人的 [结构分析标注](https://github.com/Dsqvival/hierarchical-structure-analysis) 提供旋律、钢琴和段落信息，项目随附 MIT 许可。
- Ethan Manilow、Gordon Wichern、Prem Seetharaman、Jonathan Le Roux 的 [BabySlakh](https://zenodo.org/records/4603844) 提供多乐器 MIDI 及元数据。
- Google Magenta 的 [Groove MIDI Dataset](https://magenta.tensorflow.org/datasets/groove) 提供鼓手演奏和风格标记。

后两项按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 发布。本版进行了格式转换、声部归类、时间对齐、切片、去重和能量估算。原始许可及记录见包内 `raw/`，使用者请核对所涉作品的权利范围。

## SHA-256

```text
a1a131a969c517c5b2783a4dfd38f94ec08b41cd98aaa89c74f81dba36a9323c  01-core.zip
bd4422d24c069fd2dc5bb8e37aa831f87488a4cb0b917fe6169e98fa2d078c3d  02-train.zip
5fa221a822ed2b00e556d477d3484ccebc0c3bdd7dd53cc7f0a04f152fe3fa63  03-songs.zip
916891e12bae663887773e707514eabdf27d2c005aceaa89198cc777086e6b08  04-pop909.zip
```
