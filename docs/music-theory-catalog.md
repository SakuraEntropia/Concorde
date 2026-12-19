# 音乐语义词典与实际能力

共 85 个概念，10 个分类。运行时数据来自 [music_theory_catalog.py](../apps/desktop/music_theory_catalog.py)。新增条目默认只作参考，加入编译映射或音符生成器并通过测试后才能更改等级。所有强度和密度控制都受编配和工程保护约束。

## DIRECT · 直接执行（7）

按条件执行并检查范围、轨道或输出设置。

节奏抽空、连奏、对白衬乐、全体休止、突然截断、保留主旋律、人性化律动。

## CONSTRAINED · 音符约束（10）

通过音符写入与乐谱校验实现。

半音下行、固定音型、重音、小二度不协和、三全音、画面同步重音、短促强调乐句、持续音响、强调式收尾、戏剧性重音。

## APPROXIMATE · 近似表达（25）

只实现部分听感或编配倾向。

倒影、逆行、副属和弦、调式借用、持续音、半终止、切分、三连音、弱起、稀疏织体、密集织体、模仿、重复、变奏、渐强、渐弱、力度对比、力度起伏、震音、和声张力、上升蓄力、冲击音、画面衬乐、情绪累积、能量释放。

## REFERENCE · 仅供参考（42）

保留在 IR 和创作条件，不进入编配。

级进、跳进、模进、动机发展、倚音、大三和弦、小三和弦、属七和弦、挂留和弦、阻碍终止、正格终止、未解决属和弦、附点节奏、复节奏、节奏移位、单声织体、主调织体、复调织体、分解和弦、对位、乐句、展开、再现、过渡、尾声、音区分离、八度加倍、齐奏、声部叠加、配器对比、配器渐增、突强、突弱、断奏、拨弦、强调奏法、半音化、延迟解决、属功能延长、主导动机、动作同步配乐、假结束。

## UNSUPPORTED · 暂不支持（1）

当前缺少相应声源或执行能力。

低沉冲击音效。

Impact 采用低鼓模拟瞬态，Tremolo 采用重复短音，Riser 使用张力曲线，Half Cadence 只调整末小节和声与低音。Braam 没有专属采样或合成链。Dialogue Underscoring 只限制窗口内起音的乐谱力度，无法处理实际人声音频或频谱。

## 旋律 Melody（8）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| stepwise_motion | 级进 · Stepwise Motion | 相邻音级连续移动，旋律平顺易唱 | 仅供参考 | — |
| leap | 跳进 · Leap | 跨过相邻音级，线条突然打开 | 仅供参考 | — |
| chromatic_descent | 半音下行 · Chromatic Descent | 连续下行小二度，重心逐步下坠 | 音符约束 | pitch=48, velocity=78, duration=240 |
| sequence | 模进 · Sequence | 在不同音高重复乐思，熟悉的句子向前推移 | 仅供参考 | — |
| inversion | 倒影 · Inversion | 反向处理原动机音程，像原句的镜像 | 近似表达 | techniques=['倒影'] |
| retrograde | 逆行 · Retrograde | 倒序排列动机音高，熟悉又陌生 | 近似表达 | techniques=['逆行'] |
| motif_development | 动机发展 · Motif Development | 拆分重组核心材料，旧线索生出新意 | 仅供参考 | — |
| appoggiatura | 倚音 · Appoggiatura | 重拍非和弦音级进解决，短暂牵挂后松开 | 仅供参考 | — |

## 和声 Harmony（11）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| major_triad | 大三和弦 · Major Triad | 根音上叠大三度与纯五度，音色清亮稳定 | 仅供参考 | — |
| minor_triad | 小三和弦 · Minor Triad | 根音上叠小三度与纯五度，颜色内敛 | 仅供参考 | — |
| dominant_seventh | 属七和弦 · Dominant Seventh | 属三和弦上加小七度，有走向主和弦的倾向 | 仅供参考 | — |
| secondary_dominant | 副属和弦 · Secondary Dominant | 为非主和弦引入其属功能，短暂改变重心 | 近似表达 | techniques=['副属'] |
| modal_interchange | 调式借用 · Modal Interchange | 借用同主音其他调式的和弦，和声突然换色 | 近似表达 | techniques=['借用'] |
| suspended_chord | 挂留和弦 · Suspended Chord | 二度或四度取代三度，明暗未定 | 仅供参考 | — |
| pedal_point | 持续音 · Pedal Point | 其他声部变化时保留固定音高，低处持续施压 | 近似表达 | techniques=['持续低音'] |
| half_cadence | 半终止 · Half Cadence | 乐句停在属和弦，结尾像一个问号 | 近似表达 | function=V, velocity=68 |
| deceptive_cadence | 阻碍终止 · Deceptive Cadence | 属和弦转向预期主和弦之外的和弦，预期落空 | 仅供参考 | — |
| authentic_cadence | 正格终止 · Authentic Cadence | 属功能进行到主功能，明确回家 | 仅供参考 | — |
| unresolved_dominant | 未解决属和弦 · Unresolved Dominant | 保留属到主的期待，余韵悬空 | 仅供参考 | — |

## 节奏 Rhythm（8）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| syncopation | 切分 · Syncopation | 弱位强调或延续过强位，律动更有弹性 | 近似表达 | syncopation=True |
| triplet | 三连音 · Triplet | 三等分通常二等分的时值，滚动推进 | 近似表达 | techniques=['三连音'] |
| dotted_rhythm | 附点节奏 · Dotted Rhythm | 附点延长原时值的一半，步伐有棱角 | 仅供参考 | — |
| anacrusis | 弱起 · Anacrusis | 从首个强拍前引入乐句，有起势感 | 近似表达 | techniques=['弱起'] |
| ostinato | 固定音型 · Ostinato | 循环短小节奏或旋律，脉搏反复催促 | 音符约束 | pitch=55, velocity=80, duration=180, interval=5, complexity=2 |
| polyrhythm | 复节奏 · Polyrhythm | 叠置不同节奏分割，多股脉搏交织 | 仅供参考 | — |
| rhythmic_displacement | 节奏移位 · Rhythmic Displacement | 保持节奏轮廓并改变起点，重心偏移 | 仅供参考 | — |
| rhythmic_dropout | 节奏抽空 · Rhythmic Dropout | 短时移除鼓组，速度感突然消失 | 直接执行 | — |

## 织体 Texture（8）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| sparse_texture | 稀疏织体 · Sparse Texture | 减少单位时间发音数量，对白间能听到呼吸 | 近似表达 | density=30, space=75 |
| dense_texture | 密集织体 · Dense Texture | 提高发音密度，声音更饱满 | 近似表达 | density=80 |
| monophony | 单声织体 · Monophony | 仅保留单一旋律线，焦点集中 | 仅供参考 | — |
| homophony | 主调织体 · Homophony | 主旋律与和声支撑分工，主次清楚 | 仅供参考 | — |
| polyphony | 复调织体 · Polyphony | 并置独立旋律线，不同视角同时展开 | 仅供参考 | — |
| arpeggiation | 分解和弦 · Arpeggiation | 和弦音依次发声，音符如水流动 | 仅供参考 | — |
| counterpoint | 对位 · Counterpoint | 独立声部按纵向关系结合，线条彼此牵引 | 仅供参考 | — |
| imitation | 模仿 · Imitation | 声部错时重述乐思，像远近呼应 | 近似表达 | techniques=['模仿'] |

## 曲式与结构 Form（7）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| phrase | 乐句 · Phrase | 以呼吸或终止组织乐思，有起落和断句 | 仅供参考 | — |
| repetition | 重复 · Repetition | 重述同一材料，加深记忆 | 近似表达 | techniques=['重复'] |
| variation | 变奏 · Variation | 保留骨架并改变细节，熟悉中带变化 | 近似表达 | techniques=['变奏'] |
| development | 展开 · Development | 分解发展已有主题，冲突不断延伸 | 仅供参考 | — |
| recapitulation | 再现 · Recapitulation | 对比段后回归主题材料，旧景重现 | 仅供参考 | — |
| transition | 过渡 · Transition | 连接不同段落的材料，画面衔接平滑 | 仅供参考 | — |
| coda | 尾声 · Coda | 主体之后补充收束段，留下回味 | 仅供参考 | — |

## 配器 Orchestration（6）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| register_separation | 音区分离 · Register Separation | 将不同声部置于分离音区，层次更清楚 | 仅供参考 | register=高音区 |
| octave_doubling | 八度加倍 · Octave Doubling | 同一旋律相隔八度叠奏，轮廓更宽 | 仅供参考 | instrument=弦乐 |
| unison | 齐奏 · Unison | 多个声部同音同节奏，力量集中 | 仅供参考 | instrument=弦乐 |
| layering | 声部叠加 · Layering | 叠加不同音色与线条，声音逐渐变厚 | 仅供参考 | instrument=弦乐 |
| instrumental_contrast | 配器对比 · Instrumental Contrast | 交替不同音色组合，空间和角色分明 | 仅供参考 | instrument=弦乐 |
| orchestral_build | 配器渐增 · Orchestral Build | 逐步引入新声部，规模渐大 | 仅供参考 | instrument=弦乐 |

## 力度 Dynamics（6）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| crescendo | 渐强 · Crescendo | 逐步提高力度，能量上升 | 近似表达 | tension=渐强 |
| decrescendo | 渐弱 · Decrescendo | 逐步降低力度，声音远去 | 近似表达 | tension=渐弱 |
| sforzando | 突强 · Sforzando | 单个音或和弦突然加强，瞬时受惊 | 仅供参考 | — |
| subito_piano | 突弱 · Subito Piano | 突然进入弱力度，距离突然拉远 | 仅供参考 | — |
| dynamic_contrast | 力度对比 · Dynamic Contrast | 并置不同力度层次，前后反差鲜明 | 近似表达 | tension=两次起伏 |
| dynamic_swell | 力度起伏 · Dynamic Swell | 渐强后渐弱，像一次深呼吸 | 近似表达 | tension=先扬后抑 |

## 演奏法 Articulation（6）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| legato | 连奏 · Legato | 相邻音衔接紧密，线条绵长 | 直接执行 | legato=True |
| staccato | 断奏 · Staccato | 缩短发声并分隔音符，轻巧跳跃 | 仅供参考 | articulation=断奏 |
| pizzicato | 拨弦 · Pizzicato | 以拨奏代替弓奏，音头清晰短促 | 仅供参考 | articulation=拨奏 |
| tremolo | 震音 · Tremolo | 快速重复或交替发音，声音细密颤动 | 近似表达 | pitch=67, velocity=68, duration=60 |
| accent | 重音 · Accent | 突出局部发音力度，注意力集中在一点 | 音符约束 | pitch=72, velocity=108, duration=180 |
| marcato | 强调奏法 · Marcato | 赋予各音鲜明起音和轮廓，步伐坚定 | 仅供参考 | articulation=断奏 |

## 音乐张力 Musical Tension（6）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| minor_second_dissonance | 小二度不协和 · Minor Second Dissonance | 同时奏响相距一个半音的双音，相邻音高产生刺痛感 | 音符约束 | pitch=59, velocity=86, duration=360, interval=1 |
| tritone | 三全音 · Tritone | 构造六半音音程，重心不稳 | 音符约束 | pitch=60, velocity=90, duration=360, interval=6 |
| chromaticism | 半音化 · Chromaticism | 引入自然音阶外的半音，调性感变得游移 | 仅供参考 | — |
| delayed_resolution | 延迟解决 · Delayed Resolution | 推迟倾向音或和声的解决，期待被拉长 | 仅供参考 | — |
| dominant_prolongation | 属功能延长 · Dominant Prolongation | 扩展属功能区域，终点迟迟不到 | 仅供参考 | — |
| harmonic_tension | 和声张力 · Harmonic Tension | 改变不稳定和声的比重，有迫切的方向感 | 近似表达 | light=25 |

## 影视配乐 Film Scoring（19）

| ID | 专业名称 | 听感与原理 | 能力 | 默认参数或技法 |
| --- | --- | --- | --- | --- |
| hit_point | 画面同步重音 · Hit Point | 在视觉节点放置强调音，动作和声音同时落下 | 音符约束 | pitch=67, velocity=108, duration=180 |
| stinger | 短促强调乐句 · Stinger | 快速勾勒短小音型，瞬间留下记忆 | 音符约束 | pitch=72, velocity=106, duration=120, interval=5 |
| riser | 上升蓄力 · Riser | 逐步抬高音高和能量，期待逼近顶点 | 近似表达 | tension=渐强 |
| impact | 冲击音 · Impact | 叠加低频与瞬态重击，低处猛击一下 | 近似表达 | pitch=36, velocity=121, duration=240 |
| braam | 低沉冲击音效 · Braam | 低铜管与合成音色叠加处理，巨大的低频压迫 | 暂不支持 | — |
| drone | 持续音响 · Drone | 长时间维持音高背景，空间空旷而紧绷 | 音符约束 | pitch=36, velocity=60, duration=1920 |
| leitmotif | 主导动机 · Leitmotif | 反复关联角色与特征动机，角色一出现就能认出 | 仅供参考 | — |
| underscoring | 画面衬乐 · Underscoring | 用背景音乐支撑叙事，不抢画面注意力 | 近似表达 | density=35 |
| dialogue_underscoring | 对白衬乐 · Dialogue Underscoring | 限制对白区间伴奏力度，人声前方留出空间 | 直接执行 | velocity=48 |
| mickey_mousing | 动作同步配乐 · Mickey Mousing | 逐一匹配动作与音乐轮廓，动作更夸张 | 仅供参考 | — |
| button_ending | 强调式收尾 · Button Ending | 最后一次重击后停声，干净利落地结束 | 音符约束 | pitch=72, velocity=112, duration=240 |
| false_ending | 假结束 · False Ending | 制造收束后重新开始，意外回归 | 仅供参考 | — |
| general_pause | 全体休止 · General Pause | 指定区间所有声部休止，像屏住呼吸 | 直接执行 | — |
| build_up | 情绪累积 · Build-up | 逐步增加节奏或力度，情绪不断积累 | 近似表达 | tension=渐强 |
| drop | 能量释放 · Drop | 蓄力后引入强节奏，能量集中爆发 | 近似表达 | techniques=['爆发'] |
| dramatic_accent | 戏剧性重音 · Dramatic Accent | 以强力度突出叙事节点，角色更有分量 | 音符约束 | pitch=43, velocity=117, duration=360 |
| abrupt_cutoff | 突然截断 · Abrupt Cutoff | 尾部切断所有音符，余音戛然而止 | 直接执行 | — |
| preserve_lead | 保留主旋律 · Preserve Lead | 原样保留主旋律音符，只改变伴奏 | 直接执行 | keepLead=True |
| humanized_timing | 人性化律动 · Humanized Timing | 对部分弱拍引入细微偏移，节拍不再机械 | 直接执行 | timing=55 |
