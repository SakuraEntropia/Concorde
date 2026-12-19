# Concorde MIDI v3 · 7B

面向多轨配乐补写和局部编辑的 [Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) LoRA，20,185,088 个可训练参数，rank 8，alpha 16。模型使用每拍 480 格的时间轴。仓库包含[适配器](adapter_model.safetensors)、[参数](training.json)、[训练曲线](metrics.json)与[校验值](verified.json)。基座单独安装。

## 启动

在仓库根目录使用 Git LFS、带 Tk 的 Python 3.11 和 Node 24。首次安装会创建本地虚拟环境，下载并校验约 15.2 GB 的基座。Windows 与 Linux 默认使用 CUDA 12.4 版 PyTorch。无可用 CUDA 时可用 `--cpu` 安装 CPU 版，7B 纯 CPU 推理较慢。已在 Windows RTX A6000 上运行。

```sh
git lfs pull --include="ml/models/concorde-midi-v3/adapter_model.safetensors"
python ml/midi/setup_desktop.py --version v3
npm start
```

Windows 的 CPU 推理默认把已校验的 BF16 分片复制到系统临时目录，用文件映射逐层合并 LoRA。运行期间还需约 16 GB 临时磁盘空间，工作进程退出时自动释放。基座和适配器保持只读。内存和系统提交空间充足时，可在启动前将环境变量 `CONCORDE_MIDI_MAPPED` 设为 `0`，沿用常规内存加载。CUDA 和 v2 的加载方式不变。

- 新工程输入「写八小节配乐，速度 96，渐强，前两小节无鼓」。本地意图解析与编配器确定曲式、节奏骨架、和弦与音域，模型在可写位置选择音高与力度。每轨可写范围由工程确定。
- 选音符或 Shift 拖选时间后按 Ctrl+K 或 ⌘K。试试「柔和一点」「缩短 1 tick」或「只把最后一个音晚半拍」。Ctrl+J 或 ⌘J 可以直接圈选事件行。选区外、跨界和锁定音符保持原样。
- 「模型建议」按当前选区提供一个可以试听、放弃和采纳的改稿。自由改写可组合候选音高，模型按上下文对可行的力度、时值和音高方案评分。明确的移调或位移只有一个合法结果，程序检查范围，模型评分不改变指令。说明文字来自实际编辑动作。
- 文本解析、硬约束、音符检查、手动操作与音频渲染由宿主负责。模型独立进程首次调用时加载，可取消。模型失败会保留原稿。只安装了 v2 基座的机器可使用 v2，其推理输入按旧版 12 格投影。原始工程与 v3 均保留 480 PPQ。
- 工作台有六个角色。下方的原生多轨演示直接编辑 MIDI 文件，保留全部物理轨。桌面端一次处理六个角色与训练时 10–19 轨的条件有差异。

## 数据与结果

按每个原始 MIDI 文件中存在正力度起音的物理轨数筛选，仅接受 10–19 轨。43 部作品实际有 10–16 条发声轨。元数据轨不计入，未拆轨凑数。每个窗口覆盖 2、4 或 8 拍，保留物理轨索引和 GM 音色，遮挡一轨或两轨。输入上下文只抽取部分起音。源时间转换成 480 PPQ，不能整除的时刻取最近整数格。单个窗口不要求所有轨同时发声。

| 来源 | 训练作品 | 训练窗口 |
|---|---:|---:|
| [Freedoom 0.13.0](https://github.com/freedoom/freedoom/tree/v0.13.0/musics) | 30 | 40,747 |
| [Music by Tanner Helland](https://github.com/tannerhelland/free-music) | 4 | 3,849 |
| [BabySlakh](../../../datasets/symbolic-music-dataset-v1/README.md) | 2 | 4,564 |

共 36 部训练作品、49,160 个候选窗口，另有 7 部留出作品、8,484 个验证窗口。20,498 个训练窗口含旧版每拍 12 格不能准确表示的目标起点或时值。相邻窗口有重叠，不等同于独立作品。7B 从原始基座开始训练，未加载小模型的适配器。320 步共抽取 1,280 个不同窗口，覆盖全部训练作品。固定 48 个验证窗口、6,906 个监督 token 上的平均负对数似然从 0.678189 降至 0.304575。未做听感盲测，不可用不同语料上的损失横向比较 v2 和 v3。

## 复现

在上文安装的环境内运行。数据使用仓库 V1 的 01-core.zip 和仓库旁 extra 下的两套已校验配乐。请为每次运行使用新目录。

```sh
python ml/midi/fetch.py --only game
python ml/midi/fetch.py --only tanner
python ml/midi/orchestral.py
python -u ml/midi/train.py --large --data .concorde-local/score-orchestra --run ml/runs/orchestra-v3 --steps 320 --batch 4 --lr 0.00016 --seed 93 --every 80
python ml/midi/package_adapter.py ml/runs/orchestra-v3/step-00320 --out ml/runs/my-v3
python ml/midi/orchestra_demo.py --out ../dm22-v3
```

最后一条命令读取已发布的权重，改写 Kevin “Velvetic” Martins 与 Simone Alauk 的《Red Foot》原曲第 25–28 小节，核验全部 15,306 条消息。固定所有起点和时值，仅放开指定吉他经过音及部分吉他、开镲力度。两个经过音必须改变。本次实测原曲十条发声轨完整保留，[9 个吉他音高发生变化](demo-check.json)。

## 署名和许可

- Freedoom © 2001–2024 Contributors to the Freedoom project，见[BSD 许可](notices/Freedoom-BSD.txt)和[曲目署名](notices/Freedoom-credits.txt)。
- Music by Tanner Helland，Ethan Manilow 等的 BabySlakh，见 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。训练前做了切窗、时间换算、声部遮挡与筛选。
- [Qwen 原许可](notices/Qwen-Apache-2.0.txt)单独保留。v2 的训练集和非商业许可见其[独立说明](../concorde-midi-v2)。本目录不分发基座和原始曲库。
