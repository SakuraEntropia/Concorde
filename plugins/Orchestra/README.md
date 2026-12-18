# Concorde Orchestra

Concorde 0.8.2 内置的采样乐器。一个立体声 VST3 实例负责一轨，通过 Instrument 参数选择音色。菜单见 [orchestra.py](../../apps/desktop/orchestra.py)。插件支持 GM 编号 0–127，编号 128 选择 bank 128 的管弦打击组 48。工作台提供 61 个常用选项。音源适合听配器草稿，奏法、力度层次和真实乐器音域仍需人工检查。

点轨道旁的「+」或「♫」→「管弦乐」→ 分组 → 音色。可在钢琴窗试听，旁通后回到原声源。保存工程时记录可移植的音色编号。WAV 包含插件声音，MIDI 用程序号标记音色，其他音源回放可能不同。工程仍为六轨，播放采用预渲染。

## 本地复现

在仓库根目录运行。需要 C++20 工具链、CMake、Ninja 和 [JUCE 源码](https://github.com/juce-framework/JUCE)。本机构建使用 JUCE 9.0.4，提交 3fb5cbc0340758596dac39f7c8de47d562b4896e。

```sh
cmake -S plugins/Orchestra -B build/orchestra -G Ninja -DCMAKE_BUILD_TYPE=Release -DJUCE_PATH=/absolute/path/to/JUCE
cmake --build build/orchestra --target Orchestra_VST3 -j 6
```

将 build/orchestra/Orchestra_artefacts/Release/VST3 下完整的 Concorde Orchestra.vst3 包复制到 plugins/Orchestra/bin/darwin/ 或 plugins/Orchestra/bin/win32/。保留 Contents/Resources 中的 SF2 与声明。macOS arm64 已测试并本地签名，未经公证。Windows 需在 MSVC 开发者环境构建，尚未实机验证。无需写入系统插件目录。

```sh
npm run plugins
python3 -B plugins/Orchestra/verify.py build/bank-check
```

测试逐项载入菜单全部音色，核对参数编号和样本有效性，输出 orchestra.json 与前五组的 orchestra-check.wav。每项 0.75 秒，试听片段单独做了音量调整与尾端淡出。通过不代表每个音域和演奏法都经过验证。

## 文件来源

- [Orchestra.cpp](Orchestra.cpp) 使用 [AGPL-3.0-only](LICENSE-AGPL.md)。框架许可见 [JUCE](https://github.com/juce-framework/JUCE/blob/master/LICENSE.md)。
- [TinySoundFont](https://github.com/schellingb/TinySoundFont) v0.9 的 MIT 声明保留在 tsf.h。
- [TimGM6mb](https://packages.debian.org/sid/timgm6mb-soundfont) 来自 Debian 1.3-5，作为外部数据文件原样加载。见 [作者和来源](TimGM6mb.NOTICE) 及 [GPL-2.0](GPL-2.0.txt)。
