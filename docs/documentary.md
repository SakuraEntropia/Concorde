# 《潮线》纪录片配乐手记

[同步导听](examples/Tide-Line.html) · [混音 MP3](examples/Tide-Line.mp3) · [六轨工程](../apps/desktop/assets/Tide-Line.concorde) · [整曲 MIDI](examples/Tide-Line.mid) · [两小节动机](examples/Tide-Line-Motif.mid) · [时间表](examples/Tide-Line.csv)

这是一场假想的海岸访谈。画面从退潮的石阶开始，中间有一句口述，切向越过堤岸的海浪，最后回到同一道潮痕。原声中没有实拍画面、人声和海浪采样。导听页用实际乐谱和同步文字呈现场景，下载后将 HTML、SVG 与 MP3 放在同一目录即可离线打开。

![潮线 16 小节六轨总览](examples/Tide-Line.svg)

## 先试着把旁白读进去

在 12 秒处开口，轻声读一遍「小时候我们每天从这里下海。现在，只有退潮的时候才能看见这条路。」如果读得慢，在第二句前稍停一下。留意最后一个字和打击进入之间还有多少空间。

| 工程时间 | 小节 | 剪辑设想 | 试听关注点 |
| --- | --- | --- | --- |
| 00:00–00:12 | 1–4 | 石阶近景 | 钢琴第一个跳进是 A4 到 D5。E5 和 F5 让它继续上行，回应句提前回落。 |
| 00:12–00:24 | 5–8 | 口述者的手 | 整段撤去主旋律，保留低层长音。比较有无旁白时的听觉重心。 |
| 00:24–00:36 | 9–12 | 浪头越堤 | 第 9 小节打击进入，开头的四音接到 A5。试试把鼓静音，辨认高潮是否仍然成立。 |
| 00:36–00:48 | 13–16 | 回到潮痕 | 主旋律回到起句，结尾落到 D4。最后一拍多的空间留给残响。 |

## 在编辑器里比较三种改法

1. 从「文件」打开《潮线》。选主旋律，在「时间表」双击「破浪」，按 Ctrl / ⌘ + K。已配置本地 v3 时输入「柔和一点」。在 A/B 面板比较前景和背景的距离。放弃后确认原稿没有变化。
2. 在钢琴窗 Shift 拖选第 10–11 小节，右键「下一步建议」。本地 v3 可试「发展动机，保留节奏和力度。」或「渐强，保留音高和节奏。」前者保留前两次起音，后者按起拍逐渐提高力度。云端文字建议需另行连接自己的 API。生成前检查选中的轨道、时间与音数，查看后可以不生成。
3. 想只比较配器时运行 `npm start -- --multi-demo`。切到另一候选再切回，比较同一时刻。选好各轨后，检查保护与禁令，再采纳。用「文件 → 创作历史」从较早的节点继续写。

时间表以工程相对时间显示，四分音符拍数乘 60 再除以 BPM。改慢速度后重新导出 CSV。未读取拍摄时间码、视频、对白或帧率。导出 MIDI 时会应用工程的演奏偏移，动机 MIDI 则保留原始起拍。图中每条横线来自工程中的一枚音符，各轨使用独立的纵向音域。

## 复现与来源

乐谱是本次创作的固定对照样本。合成预览使用程序生成的琴弦、琴槌、分层弓弦和空间响应。无需插件、外部采样或模型。工程在桌面打开后沿用用户的音源设置，不保证与这里的混音逐样本相同。

~~~sh
python scripts/documentary_assets.py
python scripts/render_documentary.py --output Tide-Line.wav --mp3
python -m unittest discover -s apps/desktop -p test_documentary.py
~~~

第一条命令读取应用内置的工程，经过现有编译器后重建图、时间表和 MIDI。第二条另需 NumPy，输出 MP3 时还需 lameenc。测试过 NumPy 2.3.5 和 lameenc 1.9.0。输出文件位于执行命令的目录。

要评估模型，请先固定乐谱、选区、速度和音色，另存真实模型改稿，再将两份音频随机排序。分别打分主题辨识度、对旁白的干扰、转场位置和重听意愿。当前对照曲未经过真人盲听，不用于推断模型质量或偏好满意度。

## 《潮线》的模型改稿

[离线试听包](examples/Tide-Line-Film-Score.zip) 中的 `Tide-Line-Documentary.html` 已嵌入图和两版录音。要从仓库重新生成这一页，在根目录运行 `python scripts/package_documentary.py --v3 docs/examples/Tide-Line-v3.mp3`。

[听 7B 变奏](examples/Tide-Line-v3.mp3) · [工程](examples/Tide-Line-v3.concorde) · [MIDI](examples/Tide-Line-v3.mid) · [可选音高、生成结果与校验值](examples/Tide-Line-v3.json)

在 00:27–00:33 框住主旋律的 8 个起音。第一音固定，另 7 音交给主干的 Concorde MIDI v3 选择。第 10 小节保持原样，第 11 小节从 F5、A5、G5、F5 变为 D5、G5、E5、D5。整份工程只有这四处不同，编译通过。想重新推理，可从记录中仅读取可选音高，实时计算新的旋律。不同设备的浮点运算可能影响选音。

~~~sh
python scripts/score_documentary.py --out ../tide-comparison --tide
python scripts/render_documentary.py ../tide-comparison/Tide-Line-v3.concorde --output ../tide-comparison/variation.wav
~~~

## 《门前》的两种续写

为一场门口重逢的戏保留开头两小节的七个音，第三、四小节让出主旋律，第五小节加入低音，最后让第一句回归。按 80 BPM 共 24 秒。下面的命令会创建新目录，先用同一份动机与意图生成规则稿，再用本地 v3 选择音符。只想检查规则稿时，将第一条命令的 `--terms` 换成 `--rules-only`，再执行第二条。

~~~sh
python scripts/score_documentary.py --out ../doorway --terms
python scripts/render_documentary.py ../doorway/Doorway-rules.concorde --output ../doorway/rules.wav
python scripts/render_documentary.py ../doorway/Doorway-v3.concorde --output ../doorway/v3.wav
python scripts/blind_listen.py --reference ../doorway/rules.wav --candidate ../doorway/v3.wav --out ../doorway/listen.html
~~~

生成记录含这次原创练习的完整乐谱和指令。用「文件 → 离线回放生成记录」打开 `.concorde-run` 可独立复核。`report.json` 中的差异以规则稿为基准。另有四条局部改稿使用《潮线》第 10–11 小节，分别验证渐强、渐弱、断奏和动机发展。桌面程序负责理解术语并限制候选，v3 通过 MIDI 上下文评价或选择音符。这个测试反映两者配合的执行结果。

生成的盲听页包含两份完整音频，在本地随机分配 A 与 B，按整曲均方根匹配电平。切换时比较同一拍位。听完再揭晓，页面不保存选择。电平相同仍可能有主观响度差异，单次试听不能证明满意度提升。
