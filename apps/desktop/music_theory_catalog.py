"""Offline bilingual scoring vocabulary. Execution is opt-in, never inferred from a name."""
from intent import CURVES, RANGES
from session import ROLES

LEVELS = dict(DIRECT="直接执行", CONSTRAINED="音符约束", APPROXIMATE="近似表达",
              REFERENCE="仅供参考", UNSUPPORTED="暂不支持")
# Name, common request, mechanism, listening cue, scene
_DATA = """
#旋律 Melody
级进|Stepwise Motion|一步步走|相邻音级连续移动|旋律平顺易唱|对白
跳进|Leap|一下跳高|跨过相邻音级|线条突然打开|起飞
半音下行|Chromatic Descent|一点点下沉|连续下行小二度|重心逐步下坠|真相揭露
模进|Sequence|换个高度重复|在不同音高重复乐思|熟悉的句子向前推移|行进
倒影|Inversion|旋律上下翻转|反向处理原动机音程|像原句的镜像|回忆
逆行|Retrograde|旋律倒着来|倒序排列动机音高|熟悉又陌生|时间倒流
动机发展|Motif Development|小主题慢慢变化|拆分重组核心材料|旧线索生出新意|成长
倚音|Appoggiatura|先靠一下再落稳|重拍非和弦音级进解决|短暂牵挂后松开|叹息
#和声 Harmony
大三和弦|Major Triad|明朗三和弦|根音上叠大三度与纯五度|音色清亮稳定|晨光
小三和弦|Minor Triad|暗一点的三和弦|根音上叠小三度与纯五度|颜色内敛|独白
属七和弦|Dominant Seventh|属七|属三和弦上加小七度|有走向主和弦的倾向|转场
副属和弦|Secondary Dominant|临时属和弦|为非主和弦引入其属功能|短暂改变重心|转场
调式借用|Modal Interchange|借用和弦|借用同主音其他调式的和弦|和声突然换色|回忆
挂留和弦|Suspended Chord|三音先悬着|二度或四度取代三度|明暗未定|等待
持续音|Pedal Point|持续低音|其他声部变化时保留固定音高|低处持续施压|潜伏
半终止|Half Cadence|最后不要有结束的感觉|乐句停在属和弦|结尾像一个问号|悬念
阻碍终止|Deceptive Cadence|骗过耳朵|属和弦转向预期主和弦之外的和弦|预期落空|反转
正格终止|Authentic Cadence|属到主收束|属功能进行到主功能|明确回家|大结局
未解决属和弦|Unresolved Dominant|属和弦不解决|保留属到主的期待|余韵悬空|悬念
#节奏 Rhythm
切分|Syncopation|重音错开|弱位强调或延续过强位|律动更有弹性|追逐
三连音|Triplet|一拍分三下|三等分通常二等分的时值|滚动推进|奔跑
附点节奏|Dotted Rhythm|一长一短|附点延长原时值的一半|步伐有棱角|行军
弱起|Anacrusis|强拍前起句|从首个强拍前引入乐句|有起势感|出发
固定音型|Ostinato|反复逼近|循环短小节奏或旋律|脉搏反复催促|战斗
复节奏|Polyrhythm|三对二|叠置不同节奏分割|多股脉搏交织|混战
节奏移位|Rhythmic Displacement|节奏挪半拍|保持节奏轮廓并改变起点|重心偏移|眩晕
节奏抽空|Rhythmic Dropout|鼓突然停下|短时移除鼓组|速度感突然消失|反转
#织体 Texture
稀疏织体|Sparse Texture|别太满|减少单位时间发音数量|对白间能听到呼吸|对白
密集织体|Dense Texture|铺满声音|提高发音密度|声音更饱满|群像
单声织体|Monophony|只要单线条|仅保留单一旋律线|焦点集中|独白
主调织体|Homophony|旋律带伴奏|主旋律与和声支撑分工|主次清楚|告白
复调织体|Polyphony|几条旋律交织|并置独立旋律线|不同视角同时展开|群像
分解和弦|Arpeggiation|和弦拆开弹|和弦音依次发声|音符如水流动|雨景
对位|Counterpoint|两条旋律互相应答|独立声部按纵向关系结合|线条彼此牵引|对峙
模仿|Imitation|另一轨跟着唱|声部错时重述乐思|像远近呼应|追逐
#曲式与结构 Form
乐句|Phrase|一句话的长度|以呼吸或终止组织乐思|有起落和断句|独白
重复|Repetition|再来一遍|重述同一材料|加深记忆|品牌
变奏|Variation|换个花样再来|保留骨架并改变细节|熟悉中带变化|蒙太奇
展开|Development|主题拆开发展|分解发展已有主题|冲突不断延伸|对抗
再现|Recapitulation|主题回来|对比段后回归主题材料|旧景重现|团聚
过渡|Transition|自然接过去|连接不同段落的材料|画面衔接平滑|转场
尾声|Coda|加个小尾巴|主体之后补充收束段|留下回味|片尾
#配器 Orchestration
音区分离|Register Separation|避开人声频段|将不同声部置于分离音区|层次更清楚|对白
八度加倍|Octave Doubling|高低八度同奏|同一旋律相隔八度叠奏|轮廓更宽|英雄
齐奏|Unison|一起奏同一个音|多个声部同音同节奏|力量集中|集结
声部叠加|Layering|一层层加进来|叠加不同音色与线条|声音逐渐变厚|远景
配器对比|Instrumental Contrast|换种乐器回应|交替不同音色组合|空间和角色分明|对话
配器渐增|Orchestral Build|乐器越来越多|逐步引入新声部|规模渐大|登场
#力度 Dynamics
渐强|Crescendo|越来越响|逐步提高力度|能量上升|接近
渐弱|Decrescendo|越来越轻|逐步降低力度|声音远去|离别
突强|Sforzando|猛地加强|单个音或和弦突然加强|瞬时受惊|惊吓
突弱|Subito Piano|一下变轻|突然进入弱力度|距离突然拉远|切镜
力度对比|Dynamic Contrast|强弱反差|并置不同力度层次|前后反差鲜明|觉醒
力度起伏|Dynamic Swell|先响再轻|渐强后渐弱|像一次深呼吸|浪潮
#演奏法 Articulation
连奏|Legato|连起来弹|相邻音衔接紧密|线条绵长|告白
断奏|Staccato|短短地弹|缩短发声并分隔音符|轻巧跳跃|喜剧
拨弦|Pizzicato|用手指拨弦|以拨奏代替弓奏|音头清晰短促|潜行
震音|Tremolo|快速反复拉奏|快速重复或交替发音|声音细密颤动|紧张
重音|Accent|敲重一点|突出局部发音力度|注意力集中在一点|动作
强调奏法|Marcato|每音都强调|赋予各音鲜明起音和轮廓|步伐坚定|行军
#音乐张力 Musical Tension
小二度不协和|Minor Second Dissonance|心里一凉|同时奏响相距一个半音的双音|相邻音高产生刺痛感|真相揭露
三全音|Tritone|隔六个半音|构造六半音音程|重心不稳|悬疑
半音化|Chromaticism|半音进行|引入自然音阶外的半音|调性感变得游移|紧张
延迟解决|Delayed Resolution|晚点落稳|推迟倾向音或和声的解决|期待被拉长|悬念
属功能延长|Dominant Prolongation|多停在属上|扩展属功能区域|终点迟迟不到|等待
和声张力|Harmonic Tension|和弦不安定|改变不稳定和声的比重|有迫切的方向感|悬疑
#影视配乐 Film Scoring
画面同步重音|Hit Point|画面卡点|在视觉节点放置强调音|动作和声音同时落下|切镜
短促强调乐句|Stinger|来个短音标志|快速勾勒短小音型|瞬间留下记忆|品牌
上升蓄力|Riser|声音往上冲|逐步抬高音高和能量|期待逼近顶点|预告
冲击音|Impact|要有冲击力|叠加低频与瞬态重击|低处猛击一下|觉醒
低沉冲击音效|Braam|电影低频轰鸣|低铜管与合成音色叠加处理|巨大的低频压迫|巨物
持续音响|Drone|低沉长音|长时间维持音高背景|空间空旷而紧绷|废墟
主导动机|Leitmotif|角色主题|反复关联角色与特征动机|角色一出现就能认出|人物
画面衬乐|Underscoring|音乐退后一点|用背景音乐支撑叙事|不抢画面注意力|对白
对白衬乐|Dialogue Underscoring|给台词让出空间|限制对白区间伴奏力度|人声前方留出空间|对白
动作同步配乐|Mickey Mousing|跟着动作走|逐一匹配动作与音乐轮廓|动作更夸张|喜剧
强调式收尾|Button Ending|干脆收住|最后一次重击后停声|干净利落地结束|品牌
假结束|False Ending|假装结束|制造收束后重新开始|意外回归|反转
全体休止|General Pause|突然安静一下|指定区间所有声部休止|像屏住呼吸|反转
情绪累积|Build-up|层层蓄力|逐步增加节奏或力度|情绪不断积累|觉醒
能量释放|Drop|一下释放能量|蓄力后引入强节奏|能量集中爆发|战斗
戏剧性重音|Dramatic Accent|登场给个重击|以强力度突出叙事节点|角色更有分量|登场
突然截断|Abrupt Cutoff|突然黑屏|尾部切断所有音符|余音戛然而止|黑屏
保留主旋律|Preserve Lead|锁住主旋律|原样保留主旋律音符|只改变伴奏|改编
人性化律动|Humanized Timing|像真人演奏|对部分弱拍引入细微偏移|节拍不再机械|生活
"""

PATCHES = {
    "sparse_texture": dict(density=30, space=75), "dense_texture": dict(density=80),
    "syncopation": dict(syncopation=True), "legato": dict(legato=True),
    "preserve_lead": dict(keepLead=True), "humanized_timing": dict(timing=55),
    "crescendo": dict(tension="渐强"), "decrescendo": dict(tension="渐弱"),
    "dynamic_swell": dict(tension="先扬后抑"), "build_up": dict(tension="渐强"),
    "dynamic_contrast": dict(tension="两次起伏"), "riser": dict(tension="渐强"),
    "underscoring": dict(density=35), "harmonic_tension": dict(light=25),
    "drop": dict(techniques=["爆发"]), "pedal_point": dict(techniques=["持续低音"]),
}
for key, tag in zip("triplet anacrusis inversion retrograde secondary_dominant modal_interchange imitation variation repetition".split(),
                    "三连音 弱起 倒影 逆行 副属 借用 模仿 变奏 重复".split(), strict=True):
    PATCHES[key] = dict(techniques=[tag])

# Track, pitch, velocity, duration in ticks. Each has a bounded note renderer.
ATTACKS = {
    "hit_point": ("keys", 67, 108, 180), "impact": ("drums", 36, 121, 240),
    "dramatic_accent": ("bass", 43, 117, 360), "accent": ("keys", 72, 108, 180),
    "stinger": ("pluck", 72, 106, 120), "button_ending": ("keys", 72, 112, 240),
    "minor_second_dissonance": ("keys", 59, 86, 360), "tritone": ("keys", 60, 90, 360),
    "chromatic_descent": ("bass", 48, 78, 240), "ostinato": ("pluck", 55, 80, 180),
    "drone": ("bass", 36, 60, 1920), "tremolo": ("keys", 67, 68, 60),
}
SILENCES = {"general_pause", "rhythmic_dropout", "abrupt_cutoff"}
LOCAL = set(ATTACKS) | SILENCES | {"dialogue_underscoring", "half_cadence"}
RANGE = {**RANGES, "velocity": (1, 127), "pitch": (36, 84), "duration": (1, 7680),
         "interval": (1, 12), "tension": CURVES, "register": ("低音区", "中音区", "高音区"),
         "articulation": ("弓奏", "拨奏", "连奏", "断奏"), "instrument": ("弦乐", "钢琴", "铜管", "木管"),
         "function": ("V", "V7"), "complexity": (1, 4), "legato": (True, False),
         "syncopation": (True, False)}
ALIASES = {"pedal_point": ["持续低音"], "minor_second_dissonance": ["小二度摩擦"],
           "crescendo": ["cresc."], "general_pause": ["总休止"], "tremolo": ["颤弓"],
           "chromaticism": ["半音进行"], "syncopation": ["切分音"], "build_up": ["build up"],
           "preserve_lead": ["锁定主旋律", "保持主旋律", "锁住主旋律"]}
EXCLUSIVE = [("sparse_texture", "dense_texture"), ("crescendo", "decrescendo"),
             ("legato", "staccato"), ("monophony", "polyphony"),
             ("half_cadence", "authentic_cadence", "button_ending", "abrupt_cutoff")]
CATALOG = {}
for line in _DATA.strip().splitlines():
    if line.startswith("#"):
        category = line[1:]
        continue
    zh, en, phrase, principle, effect, scene = line.split("|")
    cid = en.lower().replace(" ", "_").replace("-", "_")
    if cid in CATALOG:
        raise ValueError(cid)
    patch = PATCHES.get(cid, {})
    defaults = {k: v for k, v in patch.items() if k in RANGE}
    level = "REFERENCE"
    if patch:
        level = "DIRECT" if cid in {"legato", "humanized_timing", "preserve_lead"} else "APPROXIMATE"
    if cid in LOCAL:
        level = "DIRECT" if cid in SILENCES | {"dialogue_underscoring"} else "CONSTRAINED"
    if cid in ("impact", "tremolo", "half_cadence"):
        level = "APPROXIMATE"
    if cid == "braam":
        level = "UNSUPPORTED"
    if cid in ATTACKS:
        track, pitch, velocity, duration = ATTACKS[cid]
        defaults.update(pitch=pitch, velocity=velocity, duration=duration)
        if cid in ("minor_second_dissonance", "tritone", "stinger", "ostinato"):
            defaults["interval"] = {"tritone": 6, "minor_second_dissonance": 1}.get(cid, 5)
        if cid == "ostinato":
            defaults["complexity"] = 2
    elif cid == "dialogue_underscoring":
        defaults["velocity"] = 48
    elif cid == "half_cadence":
        defaults.update(function="V", velocity=68)
    elif cid == "register_separation":
        defaults["register"] = "高音区"
    elif category.startswith("配器"):
        defaults["instrument"] = "弦乐"
    elif category.startswith("演奏法") and not patch:
        defaults["articulation"] = "拨奏" if cid == "pizzicato" else "断奏"
    bounds = {k: RANGE[k] for k in defaults}
    if cid in ("minor_second_dissonance", "tritone"):
        bounds["interval"] = (defaults["interval"],) * 2
    CATALOG[cid] = dict(
        id=cid, category=category, name_zh=zh, name_en=en, aliases=ALIASES.get(cid, [en.lower()]),
        user_phrases=[phrase], plain_label=phrase, explanation=principle, audible_effect=effect,
        suitable_scenes=[scene], related_concepts=[],
        conflicts=[x for group in EXCLUSIVE if cid in group for x in group if x != cid],
        parameters=list(defaults), default_values=defaults, valid_ranges=bounds, intent_patch=patch,
        time_scope="global" if patch else "window", execution_level=level,
        model_condition={"technique": cid, "category": category})
for c in CATALOG.values():
    c["related_concepts"] = [k for k, v in CATALOG.items() if v != c and
                             v["suitable_scenes"] == c["suitable_scenes"] and k not in c["conflicts"]][:4]
