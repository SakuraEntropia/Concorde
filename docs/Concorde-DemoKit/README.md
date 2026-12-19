# Concorde · 《潮线》配乐演示

[观看 73 秒有声合集](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/Concorde-DemoKit/Concorde-Tide-Line.mp4) · [下载完整演示包](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/Concorde-DemoKit/Downloads/Concorde-DemoKit.zip) · [下载图标包](https://raw.githubusercontent.com/SakuraEntropia/Concorde/main/docs/Concorde-DemoKit/Downloads/Concorde-Icons.zip)

同一段七音主题，怎样跟上漫剧里的觉醒和游戏预告片里的两次转场？可以先听第 2、3 段，再看第 5 段如何保留旋律、只改鼓点。

动图无声。点击下方的 MP4 链接可听工程原声。下载完整演示包后，解压并打开 `index.html` 即可离线观看。

| 合集位置 | 演示内容 | 视频 | 动图 |
| --- | --- | --- | --- |
| 00:00 | 选择漫剧剧情，确认第 8 秒的重音，用本机 7B 模型改写卡点旋律 | [16 秒](MP4/01-Local-7B.mp4) | [GIF](GIF/01-Local-7B.gif) |
| 00:16 | 对听规则版与 7B 变奏版，核对发生变化的 5 个音符 | [12 秒](MP4/02-Comic-AB.mp4) | [GIF](GIF/02-Comic-AB.gif) |
| 00:28 | 第 10 秒开战，第 20 秒首领登场 | [14 秒](MP4/03-Game-Cues.mp4) | [GIF](GIF/03-Game-Cues.gif) |
| 00:42 | 连画张力曲线，试听力度变化 | [12 秒](MP4/04-Tension.mp4) | [GIF](GIF/04-Tension.gif) |
| 00:54 | 只改鼓轨第 17–24 拍，试听后采纳 | [19 秒](MP4/05-Drum-Edit.mp4) | [GIF](GIF/05-Drum-Edit.gif) |

## 从剧情到六轨配乐

![在本机选择漫剧示例，确认重音并生成六轨配乐](GIF/01-Local-7B.gif)

## 保留主旋律，只改八拍鼓

![选择鼓组、框选八拍、对比两版并采纳](GIF/05-Drum-Edit.gif)

## 工程与素材

- 《潮线》漫剧版，120 BPM，32 秒。[Concorde 工程](Session/Tide-Line-7B.concorde) · [多轨 MIDI](Session/Tide-Line-7B.mid) · [立体声 WAV](Session/Tide-Line-7B.wav)
- [应用图标](Icons/) · [控件截图](Icons/UI/) · [工作站原图](Screens/) · [视频封面](Posters/)

录制使用 [8a58118](https://github.com/SakuraEntropia/Concorde/tree/8a581182db5b4dd3b5b978a74a721043e4dd98e5) 的桌面工作站。第 1 段本机推理耗时 72.3 秒，视频中加快了等待过程。第 2、3 段使用[仓库对照工程](../../scene-examples/P1-7B/)，第 5 段用离线规则改鼓。镜头时间点由文字给出。详见[制作说明](README.txt)。
