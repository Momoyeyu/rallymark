# RallyMark 如何从比赛转播中定位回合

运动员想逐球回看接发球时，需要反复寻找发球起点。RallyMark 把每一球标在原片上，支持连播和手动回查。本文方法结合时序动作检测（TAD）和记分牌 OCR，先在时间上连接两路证据，再用相邻得分事件判断哪些碎片属于同一球。[方法来源](paper/submission/contributions.md) · [怎样验证复盘是否省时](005-playback-and-system-validation.md#运动员复盘时间)

![图一。原视频分别进入动作定位和比分识别，随后生成带局号的回合区间。](assets/how-it-works/pipeline.svg)

**图 1 · 从视频到标记。** TAD 使用上游提供的 FTT 双适配器模型。768 帧窗口按 384 帧步长遍历原片，汇总各窗预测后，通过全局非极大值抑制（NMS）筛选候选。OCR 每秒采样两帧。缺少可信换局证据时采用整段融合，缺少 OCR 时仍可依靠动作候选定位。[模型与权重来源](../services/algorithm/vendor/PROVENANCE.md) · [推理入口](../services/algorithm/src/rallymark_algorithm/runner.py)

## 在全场时间轴上找到局界

![图二。蒯曼对 Jee 的实际全场数据。三行分别对应动作候选、OCR 读到的局内得分之和、输出回合。](assets/how-it-works/match-overview.svg)

**图 2 · 蒯曼对 Minhyung Jee，三局完整回放。** 蓝色短线为 200 个 TAD 候选。褐点为逐帧 OCR 读数，两名球员的局内得分之和随比赛递增，在换局时回落。算法用稳定的已胜局数增量确认胜方，再用低比分重新增长确认下一局，最终输出 53 个回合标记。虚线为原片第 220.50、571.00 秒的局界。[原始观测与输出](data/multi-game/04979c7/game-aware/three-games/)

## 用计分时刻约束动作区间

![图三。从第 200 秒起放大 34 秒。两局的动作候选、计分更新、OCR 回看窗口和输出回合共享横轴。](assets/how-it-works/rally-detail.svg)

**图 3 · 第一局的末球与第二局的首球。** 从第 210 秒的计分更新回推，OCR 窗口为 204.00–209.25 秒。与之重叠的 TAD 候选最早从 203.63 秒开始，因此输出区间为 **203.63–209.25 秒**。第 219.5 秒出现终分 11–3，下一局第一次亮分为 0–1。两者之间的 220.50 秒落在动作空档。第 229.5 秒是新局首次亮分，首球采用 2 秒偏移，输出 **222.25–227.50 秒**。[区间明细](data/multi-game/04979c7/game-aware/three-games/postprocessed.json)

纯 OCR 候选可独立保留。纯 TAD 候选先过时长门槛，再按置信度从高到低检查与已接纳区间的距离。相邻可信比分锚点之间若没有得分，可吸收紧邻碎片、剔除剩余假回合。当前参数及临界值见[完整融合流程](002-multi-game.md#后处理流程)。

## 从数字读数恢复局末比分

![图四。从原片 569.5 秒处裁取记分牌。单元格读到 10–9，随后已胜局数从 1–0 变为 2–0，推断终分 11–9。](assets/how-it-works/score-reading.svg)

**图 4 · 第二局末分。** 在支持的 1080p 版式上，校准器在开场最多 60 秒内抽取 12 帧，按紫色或红色局数列确定裁剪位置。RapidOCR 分读得分和已胜局数，红底深色数字另用阈值分割提取。第 569.5 秒，得分区整体识别为 10–6，逐格识别为 10–9。随后蒯曼已胜局数加一，合法的一分变化给出唯一终分 **11–9**，结果记录为推断。[对应回放帧（WTT）](https://www.youtube.com/watch?v=xTIcEaD6Wzo&t=569s) · [版式校准](../services/algorithm/vendor/ftt/ocr/scoreboard_layout.py) · [数字识别](../services/algorithm/vendor/ftt/ocr/run_scoreboard_ocr.py) · [分局与末分规则](../services/algorithm/src/rallymark_algorithm/scoreboard_games.py)

这一场的 53 个输出中，50 个与人工核对的计分更新一对一匹配，3 个未匹配。标注记录的是计分更新时刻，动作起止的区间误差另以人工回合区间衡量。[整场计分评估](002-multi-game.md#结果) · [六场区间评估](001-rally-detection.md#数据与评价)
