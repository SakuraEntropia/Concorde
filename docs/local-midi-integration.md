# 卡点配乐接入本地 Concorde MIDI 7B LoRA

## 在桌面使用

在本台 Windows 电脑上双击 [Start-Scene-7B.cmd](../Start-Scene-7B.cmd) 打开《潮线》改编副本，预选漫剧、「7B · 卡点主旋律」和 CPU INT8 模式。可直接切换游戏 PV。每次从启动器打开时，工程节拍为 108 BPM，漫剧原文指定 120 BPM。已生成漫剧后再切到游戏 PV，可在原文末尾写「108 BPM」保持对照速度。点击生成才启动推理。两个启动器均只设置自身进程的环境变量。

双击 [Start-Scene.cmd](../Start-Scene.cmd)，或在工作台按 F8。卡点面板默认使用「离线规则」。左上角可选「本地 v3 · 7B」或已注册的权重名。选择引擎、输入文字、卡点分析和调整卡片均无需加载模型。卡点引擎和工作台的模型设置相互独立。

1. 选择场景，核对 BPM、小节、时间点、禁用乐器和保护项。锁住需要保留的参数。
2. 点击「生成到工作台」「试听卡点」或「生成并试听全曲」。三者都生成完整乐谱，后两者分别从卡点附近和开头播放。首次生成在后台校验并加载模型。CPU 模式可能需要较长时间，窗口显示进度和累计时间。
3. 点击「取消生成」或按 Esc 终止。取消、缺少文件、校验或推理失败都会保留原稿。修复问题后可以再次点击，也可以自行选择「离线规则」。没有自动替代结果。
4. 生成成功后按 F8 查看实测。保持原文和保护条件不变，未编辑的上一版可切换引擎重新生成对照。手工改谱后使用当前工程。工作台支持撤销、保存工程以及导出 WAV、MIDI 和生成记录。

「7B · 卡点主旋律」从同一份规则编配中取出每个已确认重音前两拍到后六拍的主旋律，交给本地 v3 选择音高与力度。跨越边界的音符保持原状，重叠区间只写一次。没有重音或没有可写旋律时会提示调整卡片。其他声部和窗口外的旋律由规则编配器生成。此模式用于整曲生成中的局部模型解码。如需完整保护已有工程的其他声部，请使用工作台的选区改写。「本地 v3 · 7B」会处理整曲全部可写声部。

## 文件与自训练模型

从源码根目录运行。桌面需要带 Tk 的 Python 和 Node.js 24。模型使用独立的 `.concorde-local/midi-env`，可通过 `CONCORDE_MIDI_PYTHON` 指定已有解释器。参考 [v3 说明](../ml/models/concorde-midi-v3/README.md)。基座需位于 `.concorde-local/Qwen2.5-7B-Instruct`，包含四个完整分片、索引、Tokenizer 和配置。正在下载的 `.part` 无法参与推理。已有完整目录可以复用，生成时不会下载。官方 v3 的 LoRA 在 `ml/models/concorde-midi-v3`，须为 Git LFS 实体文件。

本机推理默认使用可用的 BF16 CUDA 设备，v3 自动选择时要求至少 17 GiB 空闲显存。CPU 路径使用 BF16 基座。可显式设置 `CONCORDE_MIDI_DEVICE=cpu`。同一面板会复用已加载的进程，切换适配器或取消正在运行的推理会释放对应进程。

低内存 Windows x86 设备可在启动前设置 `CONCORDE_MIDI_DEVICE=cpu` 和 `CONCORDE_MIDI_CPU_INT8=1`。此时在内存逐层合并 LoRA 并对注意力与前馈网络的线性层做动态 INT8 量化，保留 BF16 词嵌入和输出头。无需转换或写回磁盘权重。量化可能改变音高或力度选择，实际推理模式保存在 `input.generation.runtime`。关闭此选项后重启可用原有 BF16 路径。

自训练模型使用本仓库 `ml/midi/package_adapter.py` 的输出格式。准备 `adapter_model.safetensors`、`adapter_config.json`、`training.json` 和 `verified.json`。从可信训练记录取得权重 SHA-256 后运行下列命令。将路径和摘要替换为实际值。

```text
python apps/desktop/midi_adapters.py studio-7b path/to/packaged-adapter --sha256 <64位SHA256>
```

注册器检查 Qwen2.5-7B-Instruct、Tokenizer、480 PPQ、rank、alpha、投影层形状和权重摘要。它在 `.concorde-local/midi-adapters` 单独保存通过校验的适配器和配置摘要，不复制基座，不覆盖同名版本。重启桌面后选择注册名。内置 v2、v3 保留原有的固定权重标识。启动模型进程时重新校验所选适配器与基座。文件摘要用于检查一致性，请只注册自己信任的训练结果。

## 生成边界与离线回放

[生成接口](../apps/desktop/generation_engine.py) 的 `GenerationRequest.from_ir` 固化工程、已确认 Intent、Music IR、BPM、时间标记、轨道限制与保护范围。两个引擎共享 `generate(request, previous=None, *, cancel=None, progress=None)`。返回的 `GenerationResult` 带有谱面、引擎、模型、执行项、未执行项、校验结果、耗时、工作台改稿和回放记录。保留的 seed 字段只用于记录，当前解码按最高分选择。

- `RuleEngine` 使用已有规则六轨编配器和确定性时间窗口。
- `ConcordeMidiEngine` 经 `harness_replay`、`midi_composer`、`local_midi` 调用独立的 `desktop_worker.py`。编配器确定乐器、曲式、节奏与可写范围。先写入卡点、休止和对白窗口。模型按 480 PPQ 的 MIDI 上下文，在允许的音高和力度中逐音选择。锁定音、受保护主旋律和明确卡点不会交给模型改写。对白力度受限，音符起点与时值固定。模型进程只接收音乐数据，原文解析仍在桌面本地完成。
- 宿主核验响应、乐谱合同、工程格式和编译器审查。文件菜单导出的 `.concorde-run` 包含 `input.generation` 中的引擎、模型标识、LoRA SHA-256、UTC 时间、耗时和推理任务数，以及原文、工程、请求、响应和结果摘要。记录为明文，请妥善保管。离线回放不需要安装适配器或连接网络。工程 `.concorde` 单独保存乐谱和 Music IR。

## 验收

```text
python -m unittest discover -s apps/desktop -p test_scene*.py
python apps/desktop/scene_examples.py --compare path/to/new-directory
python apps/desktop/scene_examples.py --compare path/to/another-directory --adapter studio-7b
```

第一条在模型边界使用模拟响应覆盖四类场景。后两条分别使用官方和已注册的真实权重，选择要检验的一条执行即可。默认从[原创工程《潮线》](../apps/desktop/assets/Tide-Line.concorde)读取前两小节主题，锁定主旋律七个音，按漫剧 120 BPM 和游戏 PV 108 BPM 改编。原工程为 80 BPM。模型只参与第 8 秒、10 秒和 20 秒的三段卡点乐句。附加 `--all-scenes` 可从空谱检验短剧、漫剧、广告和游戏 PV 四类场景的整曲解码。

请使用新目录。程序先生成规则版，若在模型加载时中断，可在原目录校验并复用完整的规则版。已有模型产物的目录不会被覆盖。两个引擎使用相同的已确认请求和内置渲染音色。每版导出 WAV、MIDI、工程、IR、编译摘要和生成记录。检查项目读回、离线回放、卡点、音符位置、时值、音频时长和非空音频。`comparison.json` 包含分轨音高与力度变化、实际模型和推理用时。数值差异不能证明听感更优。

## 通用语义服务

music_translator.SemanticProvider 为可选注入接口。默认 provider=None，无网络配置或密钥要求。仅接受形如 `{"concepts":["pedal_point","ostinato"]}` 的数据，最多 12 个已注册概念，拒绝额外字段。结果作为未选中的 llm 建议，参数来自本地目录。服务不可用时保留原始输入并返回离线分析。未实现任何外部请求客户端。
