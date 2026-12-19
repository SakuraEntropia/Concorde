# Concorde 本地 MIDI 配乐 LoRA

桌面版的 480 PPQ 模型见 [v3 安装、训练与十轨实例](../models/concorde-midi-v3/README.md)。以下是旧版 v2 的独立实验。

这个实验接在 [Intent → Program → 检查 → 试听](../../docs/architecture.md) 这段链路。模型接收结构化条件，返回 JSON 音符操作。受信代码决定可写轨、时间和音域，候选通过检查后才会导出为新文件。命令行实验独立导出文件。

## 在本机试听

以下命令在仓库根目录运行。请使用 Python 3.11、Node 24 和支持 BF16 的 NVIDIA 显卡。在独立环境先安装适配显卡的 PyTorch 2.5.1，再安装依赖并获取固定版本的基座。适配器随 Git 仓库一起提供。推理不需要下载语料，不会请求远程模型。为每次试听使用新目录。

```powershell
python -m pip install -r ml/midi/requirements.txt
python ml/midi/fetch.py --only model
python ml/midi/listen.py --demo --out ../my-cue
python ml/midi/listen.py --prompt ml/midi/request.json --out ../my-draft
python ml/midi/listen.py --prompt ml/midi/waltz.json --json-only --out ../my-waltz
```

`--demo` 按指定和弦、声部、音区和节奏范围，为两个四小节段落分别采样长笛、钢琴和大提琴。规则限制每一步的可选值，模型选择音符起点、音高、时值和力度。三轨共用和弦，各自生成。拼接后重检可写范围，调用仓库编译器检查配器，回读 MIDI，保存可编辑工程。WAV 使用仓库的 [TimGM6mb](../../plugins/Orchestra/README.md) 和短混响，工程播放音色取决于宿主。3/4 或 6/8 请求使用 `--json-only` 获取音符操作。

第二条生成命令可以换成自己的 JSON 文件。它采样四份未经修订的候选，保存原文和诊断，选择第一份通过检查的候选。若全部失败就保留报告，不生成 MIDI。默认加载[随仓库发布的 v2 权重](../models/concorde-midi-v2)。可以用 `--checkpoint ml/runs/cinematic/step-01000` 指定某一步，或用 `--run ml/runs/cinematic` 从该目录选择固定验证样本上 85% ComMU 与 15% Tanner 加权损失最低的检查点。

### 怎样填写请求

- `request.json` 给出一个续写例子。每拍 12 格，4/4 每小节 48 格。时间区间左闭右开，`ticks` 是片段总长度，`from` 是允许开始新增音符的时刻。
- 每个音符依次写角色、起点、MIDI 音高、时值、力度。按起点、角色、音高排序。角色采用 V1 语义，0 键盘，1 贝斯，2 鼓，3 主旋律，4 副声部或铺底，5 拨弦。界面轨道顺序不同。
- `score` 只允许一条目标轨。续写时先给该轨前缀。补轨时给其余轨并把起点设为 0。生成全新声部时可以给空数组。音域 36–84，速度 50–190。超过桌面复音上限的通用 MIDI 可能无法被桌面端无损读回，检查报告的 desktop 字段。
- `style` 用竖线分隔风格、功能、乐器、调性和带起点的和弦。弦乐主旋律示例为 `cinematic|main_melody|string_ensemble|aminor|0:Am,48:F,96:G,144:Am`。ComMU 的调性以 C 大调和 A 小调为主。暂未训练直接理解自然语言和视频画面。

## 重训和核验

两轮使用 Python 3.11、Node 24、CUDA 12.4 版 PyTorch 2.5.1 和一张 RTX A6000。先按上文安装依赖。以下命令适用于全新克隆，请保留仓库内 V1 四个压缩包。基座放在 `.concorde-local`，外部配乐放在仓库旁的 `extra`。前两步都支持 `--verify` 只校验文件。重跑请改用新的训练目录名，并相应修改后续的路径。

```powershell
python ml/midi/fetch.py
python ml/midi/performance_data/build.py
python ml/midi/prepare.py
python ml/midi/expand.py
python -B -m unittest discover -s ml/midi -v
node --test compiler/compiler.test.mjs
python -u ml/midi/train.py --steps 1000 --batch 6 --every 100 --run ml/runs/cinematic
python -u ml/midi/train.py --data .concorde-local/score-data-v2 --parent ml/runs/cinematic/step-01000 --run ml/runs/score-v2 --steps 1200 --batch 6 --lr 0.00006 --seed 77 --every 200
python ml/midi/package_adapter.py ml/runs/score-v2/step-02200 --out ml/runs/my-export
python ml/midi/compare.py --checkpoint ml/runs/my-export --out ../comparison
python ml/midi/listen.py --checkpoint ml/runs/my-export --demo --out ../my-export-demo
```

训练意外中断时，在相同命令后追加 `--resume ml/runs/score-v2/step-01600`，将路径改为最后一个完整检查点。第二轮仍要保留 `--parent`。配置和文件哈希必须匹配。每步抽样 ID、适配器、优化器状态和验证记录都在本地训练目录。仅从可信的本机训练目录恢复。评测与试听均不需要加载优化器。不同设备与库版本可能产生数值差异。`compare.py` 核对本次训练的亲代哈希，复训时请配对使用本次导出的权重和对应的第一轮检查点。

## 第二轮扩容

第二轮读入第一轮的精确 FP32 适配器，重启 AdamW 并将峰值学习率降到 0.00006。共 1,200 步、7,200 次抽样。第一轮的所有候选和拆分均保留，以下新增项使训练候选从 24,145 增至 38,354。验证候选从 2,093 增至 3,260。所有数量均为窗口数。

| 新来源或任务 | 训练 | 验证 | 第二轮抽样 |
|---|---:|---:|---:|
| ComMU 未使用小节及新拍号 | 6,834 | 107 | 37% |
| [Freedoom 0.13.0](https://github.com/freedoom/freedoom/tree/v0.13.0/musics) 关卡配乐补轨 | 815 | 191 | 12% |
| [MAESTRO v3](performance_data/README.md) 钢琴续写 | 6,560 | 869 | 8% |

其余为原 ComMU 25%、Tanner 6%、原创动机 6%、POP909 3%、Groove 2%、BabySlakh 1%。配乐占总抽样 80%。Freedoom 使用 40 部训练曲和 7 部验证曲，每窗可为不同目标声部构造两项任务。按曲轮换会重复抽中短曲。MAESTRO 的 120 BPM 是演奏时钟，无法据此确定实际节拍。

ComMU 新增 4/4 拍 4,140 窗、3/4 拍 2,044 窗、6/8 拍 650 窗。保持原始拍号和每拍 12 格的时间轴。后两种可在模型中用 `meter=3/4` 或 `meter=6/8` 作为乐器、调性之后和和弦之前的字段；当前桌面导出会拒绝非 4/4 片段。完整和声时间序列分组后，跨拍号仍可能共享同一和弦顺序。

第二轮 `compare.py` 用两个检查点在同一批留出窗上计算逐 token 负对数似然。筛除重复提示、相同时间的 ComMU 和声序列及连续 10 音重合，钢琴每家族只取一个窗口。另抽取 16 个 ComMU、8 个 Tanner、8 个 Freedoom 请求，以相同的 BF16 合并方式各写一次，逐级检查 JSON 协议和桌面回读。验证窗口存在同源作品，不能视作独立影片数量。

## 第一轮数据与实验边界

| 来源 | 用途 | 训练候选 | 验证候选 | 抽样占比 |
|---|---|---:|---:|---:|
| [POZAlabs ComMU](https://pozalabs.github.io/ComMU/) | cinematic 声部生成和续写 | 6,936 | 119 | 68% |
| [Tanner Helland](https://github.com/tannerhelland/free-music) | 影视和游戏配乐多轨补全 | 652 | 115 | 12% |
| 原创动机 | 模仿、倒影、延迟、单音补丁、冲突和保持 | 2,268 | 252 | 10% |
| POP909 | 旋律配键盘 | 10,334 | 1,189 | 5% |
| Groove | 鼓型及过门 | 3,840 | 418 | 4% |
| BabySlakh | 贝斯与鼓补轨 | 115 | 0 | 1% |

- [ComMU 许可](https://github.com/POZAlabs/ComMU-code#license)为 CC BY-NC-SA 4.0。本轮仅作本地非商业研究。Music by Tanner Helland，CC BY 4.0。Tanner 文件为创作者公开的项目样曲，未标注精确镜头或正式发行影片。改动包括网格量化、按乐器分组、切窗和掩码。V1 原始材料和署名见[团队数据说明](../../datasets/symbolic-music-dataset-v1/README.md)。未将研究区的自动转谱或个人音频用于训练。
- ComMU 沿用发布方 train / val，进一步按完整和弦进行隔离，只保留 4/4 的 cinematic 片段。没有完整影片或作品族 ID。Tanner 从 47 份 MIDI 中筛选 29 部，25 部训练，4 部验证。V1 使用原拆分，只读取短窗和过门。切窗忽略延音进入的攻击并截断尾音，同音重击前结束前音，窗内取起始速度。超音域或过密的片段会被过滤。较密的乐队写作代表性有限。
- 不把目标能量、力度上下限或未来音符放进模型输入。和弦是推理时也需提供的外部控制。剔除跨集合的相对音高、起音及时值完全相同的整段目标。共享短动机仍有可能。MAESTRO 只用于第二轮，JSB Chorales 只参与语料索引。
- 采用 [PEFT LoRA](https://huggingface.co/docs/peft/en/developer_guides/lora)，冻结 [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct)，只监督答案与结束标记。表示借鉴 [Pop Music Transformer](https://arxiv.org/abs/2002.00212) 的节拍建模，补轨参考 [Anticipatory Music Transformer](https://arxiv.org/abs/2306.08620) 的条件补全问题。这里以 JSON 表达事件，保留基座词表。
- 固定验证集只用于检查点选择。额外审核去除训练中出现过的相同输入、相同 ComMU 窗口和弦序列及连续 10 音以上的相对音高与节奏复用。对两种模型给出相同的 24 个请求，每条仅一次贪心首稿，最多 384 个新 token。通过只表示 JSON 和音符权限等基础条件合格。没有使用盲听偏好训练，没有完整电影对画测试，BabySlakh 不报告验证结果。
