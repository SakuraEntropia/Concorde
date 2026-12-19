# Concorde MIDI v2

**符号配乐研究模型 · 2,200 步 · 18,464,768 个可训练参数 · CC BY-NC-SA 4.0**

给定调性、和弦、速度和乐器，模型可以写短乐句。给定只读音符与可写声部，也可以续写或补轨。输出是 JSON 音符操作。检查器核对授权、音高、时值和同音重叠后再导出 MIDI。模型不会修改已打开的工程。

[试听八小节](After-Rain.mp3) · [多轨 MIDI](After-Rain.mid) · [可编辑工程](After-Rain.concorde) · [LoRA 权重](adapter_model.safetensors) · [验证指标](metrics.json)

## 运行

在仓库根目录使用 Python 3.11、Node 24 和支持 BF16 的 NVIDIA 显卡。先安装对应 CUDA 的 PyTorch 2.5.1，再执行下列命令。首次下载约 3.1 GB 的基座，之后可以离线运行。试听不需要原始训练数据。

```sh
python -m pip install -r ml/midi/requirements.txt
python ml/midi/fetch.py --only model
python ml/midi/listen.py --demo --seed 190 --out ../score-preview
```

试听的两段和弦、速度、音域与乐器由脚本指定，模型在这些约束中选择音符、节奏和力度。WAV 由仓库自带 TimGM6mb 渲染。若要修改条件或使用自己的片段，见[命令行、JSON 格式和复现步骤](../../midi/README.md)。

## 文件与训练

本目录提供 PEFT LoRA，需与 [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) 配合使用。保留原词表，适配注意力和前馈投影，rank 16，alpha 32。适配器为 FP32，基座为 BF16。[verified.json](verified.json) 记录权重 SHA-256 和训练期间的抽样验证结果。[training.json](training.json) 记录第二轮超参数、基座、词表和亲代哈希。此目录不包含原始数据、优化器或第三方基座。

第一轮用 6,000 次抽样训练 1,000 步。第二轮从该权重开始，重启 AdamW，再训练 1,200 步，新增 7,200 次抽样。第二轮包含 6,841 个不同任务，其中 5,101 个第一轮未抽取。80% 的抽样来自专业配乐片段和影视或游戏配乐，另含钢琴续写、动机变换、鼓型及伴奏。一个窗口可对应多个目标声部，窗口数不能换算为歌曲数。

## 续训前后对比

用相同的 482 个留出窗口计算答案的逐 token 负对数似然，数值越低，模型对参考音符序列的预测越准。按目标 token 数加权后，整体从 0.3911 降至 0.3570，下降 8.7%。这项指标不能衡量听感。

| 验证来源 | 窗口 | 1,000 步 | 2,200 步 |
|---|---:|---:|---:|
| ComMU · 4/4 | 45 | 0.4088 | 0.3948 |
| ComMU · 3/4 和 6/8 | 70 | 0.4705 | 0.4036 |
| Freedoom 补轨 | 188 | 0.2984 | 0.2672 |
| Tanner Helland 补轨 | 108 | 0.2140 | 0.2029 |
| MAESTRO 钢琴续写 | 71 | 0.7510 | 0.6978 |

另从留出集抽取相同的 32 个配乐请求，每个请求只做一次贪心解码，最多生成 384 个 token，不修复首稿。两版各有 29 份通过格式和音符检查。桌面端能直接读回的首稿由 24 份降至 23 份。新版有 3 份 JSON 解析失败，另有 6 份超出桌面端复音或事件数限制。上方试听采用约束采样，未计入这项测试。

## 使用边界

- 适用于短片段实验。模型未学习视频与镜头对齐，没有长篇配乐的盲听结论。JSON 通过检查只说明结构与权限合规。
- 4/4 支持导出。3/4 与 6/8 只提供模型音符操作。多轨同时复音可能超出桌面导入限制。
- 训练与验证按来源文件和关联组隔离。相同的和弦顺序可能以其他节拍出现，按作品抽样也会重复使用短曲。验证覆盖有限，3/4 和 6/8 尤其集中于少数声部。
- 这版适配器按 [CC BY-NC-SA 4.0](LICENSE-CC-BY-NC-SA-4.0.txt) 提供，仅供非商业使用。请保留署名，并以相同许可分享改编版本。基座、语料与代码各自的原许可保留。

## 数据来源与署名

| 来源 | 用途和变更 | 声明 |
|---|---|---|
| [POZAlabs ComMU](https://github.com/POZAlabs/ComMU-code#license) | cinematic 单声部、乐器与和弦条件，时间量化、切窗、隔离重复 | CC BY-NC-SA 4.0 |
| [Tanner Helland](https://github.com/tannerhelland/free-music) | Music by Tanner Helland，分配声部、遮挡目标轨 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Freedoom 0.13.0](https://github.com/freedoom/freedoom/tree/v0.13.0/musics) | 关卡原作，按文件筛选、分轨、量化和补轨 | © 2001–2024 Contributors to the Freedoom project，[许可](notices/Freedoom-BSD.txt)和[作曲署名](notices/Freedoom-credits.txt) |
| [Google LLC, MAESTRO v3.0.0](https://magenta.tensorflow.org/datasets/maestro) | 按演奏时钟量化钢琴音符并截取前后片段 | CC BY-NC-SA 4.0，Hawthorne 等，ICLR 2019 |
| [Concorde V1](../../../datasets/symbolic-music-dataset-v1/README.md) | POP909、Groove、BabySlakh，短窗筛选及角色补全 | [Music X Lab](notices/POP909-LICENSE.txt)、[Shuqi Dai](notices/structure-LICENSE.txt)，Google Magenta、Ethan Manilow 等的 CC BY 4.0 数据 |

Qwen 基座的[原始许可](notices/Qwen-Apache-2.0.txt)随附。未把原始曲库、用户工程或录音加入模型目录。
