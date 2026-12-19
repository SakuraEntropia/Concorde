# MAESTRO 钢琴续写语料复现

在 Concorde 仓库根目录运行。重建需要 Python 3.11 或更高版本及 mido 1.3.3，校验只需标准库。脚本默认使用仓库同级的 `../extra`，只补齐缺失文件。已有文件与固定摘要不符时停止，保留原件。原始压缩包、演奏元数据和训练片段均不需要提交到 GitHub。

```sh
python -B ml/midi/performance_data/build.py --workers 6
python -B ml/midi/performance_data/build.py --verify
```

- 首条命令会在缺少原包时从发布方下载 MIDI 和四声部 CSV，不下载音频。网络配置沿用 Python 的 HTTPS 代理设置。
- `--verify` 只在本地校验两个压缩包、MAESTRO 许可、`manifest.json` 和 `pieces.jsonl`，不写入文件。
- 已经有 `maestro.zip` 与 `jsb_chorales.tgz` 时可以加 `--offline`，只用现有压缩包重建。使用 `--output` 可选择独立目录，续写脚本默认仍读取 `../extra`。
- 预留约 1 GB 磁盘空间供归档、临时索引和最终结果使用。读取过程不调用显卡。生成文件包括作品标题和演出文件名，请保留在本地。

## 数据与使用范围

[MAESTRO v3.0.0 MIDI](https://magenta.tensorflow.org/datasets/maestro) 由 Google LLC 发布，采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)。本地转换沿用该许可。参考 Curtis Hawthorne 等，*Enabling Factorized Piano Music Modeling and Generation with the MAESTRO Dataset*，ICLR 2019。变更包括音符配对、时钟换算、相似家族隔离和片段采样。踏板及连续控制器仅在原包中保留。

为了复现原始联合索引及文件哈希，脚本也处理 [Aurélien Géron 整理的 JSB Chorales](https://github.com/ageron/handson-ml2/tree/7b7e23e7267356f8355580877eff98c43cda1bd0/datasets/jsb_chorales)。该仓库包含 [Apache 2.0 许可](https://github.com/ageron/handson-ml2/blob/7b7e23e7267356f8355580877eff98c43cda1bd0/LICENSE)，CSV 上游为 [JSB Chorales Dataset](https://github.com/czhuang/JSB-Chorales-dataset)。CSV 只有音高，力度 80 用作占位。**这批 JSB 行没有用于这轮训练。**

## 从 MIDI 到训练窗口

1. 逐轨、逐通道、逐键配对攻击和释放，保留速度与力度，检查未闭合事件及同键重叠。将原始 tick 除以 PPQ。MAESTRO 的 120 BPM 是演奏时钟，每单位为 0.5 秒，没有据此推断小节线。
2. 沿用发布方分区。根据文件与音符哈希、作品标题与目录号、可移调的连续音程片段将关联作品并为家族。跨分区家族整体排除，再滤除重复和歧义事件。该筛查可能隔离相似但无关的曲目，也不能排除所有改编关系。
3. 1,276 条 MAESTRO 记录经筛选后保留 849 条训练、114 条验证、127 条测试。174 条 JSB 仅用于保持联合文件一致。核对整个 `pieces.jsonl` 的 SHA-256 及清单的规范化 JSON 摘要，确保每个保留记录的顺序、家族、分区、来源和音符与训练时一致。
4. [piano.py](../piano.py) 只读取 MAESTRO 的训练和验证分区，生成原力度的键盘续写短窗。每格为 1/24 秒，起音与释放单独量化。不把跨左边界的延音视作新起音，右端裁切，续写起点无跨界长音。每条演出最多 8 个互不重叠的窗口。进一步去重前有 6,560 个训练窗，869 个验证窗。

预期 `pieces.jsonl` SHA-256 为 `41a3f03b55449826295937c5c676590d5459cfefe0526adf4bc753579c0c784b`。
