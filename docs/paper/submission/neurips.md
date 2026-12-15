# 五篇 NeurIPS 主会论文怎样改变研究设计

本页讨论方法表达、评价与后续推断研究。[主论文](story.md)研究完整转播的逐球索引，文中的选择性复查属于后续假设。迁移论文结构时应首先呈现已完成的联合定位和分局，再讨论证据冲突时的局限。

检索重点是有噪声的时序对齐、动作边界和选择性决策。下列论文有正式主会全文。原文中的数据、结论和本文提出的检验各有独立的适用范围。面向乒乓球的直接先例与视觉写作范本见[同题文献审查](related-work.md)。

## 从引言到讨论的五篇范本

### 1. 引言先展示约束何时失效

**Xu 等，NeurIPS 2022，Don’t Pour Cereal into Coffee: Differentiable Temporal Logic for Temporal Action Segmentation。** §4.2 表 3 在 GRU 和 MS-TCN 上分开加入各类规则。约束的收益随骨干和数据集改变，规则组合有时输给单项。§5 明确指出由标注提取的规则只覆盖真实情形中较干净的一部分，时序依赖稀疏时效果有限。[主会原文，第 9–10 页](https://proceedings.neurips.cc/paper_files/paper/2022/file/5f96a21345c138da929e99871fda138e-Paper-Conference.pdf#page=9)

**迁移到本文。** 在解释计分约束的失效条件时，用同段画面的两种解释。4–2 保持不变既可能意味着重播，也可能意味着记分牌尚未更新。紧接一例高置信错列或延迟，说明系统为什么需要判断“这次规则能否用”。训练时逻辑正则与推理时删减处于不同环节。必须在同一动作流上对照硬约束、无约束和可撤销约束，再检查更换前端是否仍有作用。

### 2. 方法把匹配、跳过和保留写成不同动作

**Dvornik 等，NeurIPS 2021，Drop-DTW: Aligning Common Signal Between Sequences While Dropping Outliers。** §3.2 式 (2) 明确匹配代价与丢弃代价。算法 1 展示单侧可跳过的动态规划，允许两侧丢弃的形式见补充材料。§4.2.2 固定预训练嵌入研究推断策略，§4.5 保留了对齐顺序单调的假设。[主会原文，第 4–9 页](https://proceedings.neurips.cc/paper/2021/file/729c68884bd359ade15d5f163166738a-Paper.pdf#page=4)

**迁移到本文。** 令视觉候选和计分变更各成一列。先比较同代价的单调部分匹配与允许比分重置的路径，再增加“跳过不可靠读数，但保留对应动作以供复看”的决策。重播会让画面顺序与真实得分顺序分离。分别报告漏读、重复显示、首球和局界混淆。现有 008 求解单条读分序列，称其为 Drop-DTW 复现会误导读者。

### 3. 架构图后紧跟可达上限

**Wang 等，NeurIPS 2024，Efficient Temporal Action Segmentation via Boundary-aware Query Voting（BaFormer）。** 图 6 对照查询与逐帧结果，表 3 改变投票方式，表 5 用真值边界替换预测边界，50Salads 的 F1@50 从 83.9 变为 90.2。§5 提到收敛慢、数据需求与不连续掩码问题。[主会原文，第 8–10 页](https://proceedings.neurips.cc/paper_files/paper/2024/file/42770daf4a3384b712ea9c36e9279998-Paper-Conference.pdf#page=8)

**原表复核。** 表 3 的 Query 与 Frame 耗时分别为 0.139、0.187 秒，按其列方向相减为 −0.048 秒，差值行印成 −0.043 秒。两项若都四舍五入至毫秒，差的舍入误差也不足以解释 5 毫秒。该不一致只涉及这格差值，排序方向不变。本文的派生列由同一份原始计数计算，图、表和正文共用分母。

**迁移到本文。** 固定成本，逐一替换完整视觉候选、准确时钟和真实局界，量出各自可回收的回合。每次替换需声明使用了哪些人工信息。上界行不参加可部署基线排序。分割任务的片段 F1 也不能直接当成回合检索成绩。

### 4. 评价先写一个会误导排名的反例

**Traub 等，NeurIPS 2024，Overcoming Common Flaws in the Evaluation of Selective Classification Systems。** §3 提出 AUGRC，图 4 在 CIFAR-10 上展示了 AURC 可能偏好分类与排序表现均较差的系统。这个例子说明，一个汇总面积可能掩盖具体的性能关系。[主会原文，第 9 页](https://proceedings.neurips.cc/paper_files/paper/2024/file/047c84ec50bd8ea29349b996fc64af4b-Paper-Conference.pdf#page=9)

**迁移到本文。** 先画总漏球、额外播放时间和多余跳点的共同工作点，再比较删减触发率和触发条件下的误伤。没有触发的条件下，误伤条件概率记为未定义。匹配可能重分配，同一预测删除的边际损失取决于其他保留项，分类风险面积不能直接替代整场的一对一匹配。

### 5. 讨论把“打分好”与“决策好”拆开

**Rabanser 与 Papernot，NeurIPS 2025，What Does It Take to Build a Performant Selective Classifier?** 表 1 在 CIFAR-100 上对照温度缩放、训练策略和集成。改善概率校准未必改善选择性分类。图 4 和末节讨论分布偏移、误差分量耦合及 0–1 损失在非对称代价下的局限。[主会原文，第 9–10 页](https://papers.nips.cc/paper_files/paper/2025/file/71460926102fade443ea7ec89ae8a73a-Paper-Conference.pdf#page=9)

**迁移到本文。** 先锁每次删减数量，只换排序；再锁排序，只换数量。严格单调的统一分数变换在同一候选集合、同分处理和同删减量下保留相同顺序。若新模型只改善阈值，贡献只写决策门槛。还要给出非回合播放代价和关键发球的截断风险。

## 对原创性最危险的近邻

| 已有结果 | 本稿必须额外证明的内容 |
| --- | --- |
| [Edmonds 与 Fulkerson，1965，§1](https://nvlpubs.nist.gov/nistpubs/jres/69B/jresv69Bn3p147_A1b.pdf) 说明可匹配左顶点具有横截拟阵的增广性质。 | 010 的预算界用于诊断。新贡献候选是如何从带延迟计数中学习何时复查、何时保留，以及在相同成本下能否改善端到端损失。 |
| [Fisch 等，ICML 2022](https://proceedings.mlr.press/v162/fisch22a.html) 已研究限制误报数量的集合预测。[Angelopoulos 等，ICLR 2024，定理 1](https://proceedings.iclr.cc/paper_files/paper/2024/file/f3549ef9b5ff520a7e41ff3cc306ab2b-Paper-Conference.pdf#page=2) 给出可交换条件下的单调有界损失控制。 | 真实代价同时涉及漏球、片段长度与跳点。只有在冻结区间、嵌套集合、固定匹配边和可交换性等条件成立时，才讨论删减增量风险校准。跨域赛事与事后调参可能破坏前提。 |
| [Andéol 等，SeqCRC 作者稿，§III–IV、图 4](https://arxiv.org/html/2505.24038v1) 已讨论检测后多阶段风险与匹配非单调，§V 部分比较取各条件下其他参数的最佳组合。 | 对照同一搜索预算并保留全条件结果。最终候选变宽、合并或重新配对时重新检查单调性。不能把最优组合对单一默认配置的比较写成某个模块的独立贡献。 |
| [Prinster 等，ICML 2026，Conformal Policy Control](https://proceedings.mlr.press/v306/prinster26a.html) 已研究从安全策略数据校准新策略的激进程度。 | 动态复查会改变信息集。必须列出可观测反馈、动作成本和统计假设，不能直接将策略控制定理移植到离散阈值重算的区间集合。 |

## 哪些结果应该撤回主张

- 只有合成错位持续到片尾才有收益，结论限制在该压力条件，真实收益仍空缺。
- 只要同预算的 TAD 排序或均匀复查达到相同表现，删去复杂排序器或主动调度的优越性主张。
- 只有在读牌正确的赛事上成立，报告门控可用比例、拒读后的端到端结果和最差届次。
- 一般化结论需要冻结同一推断定义后在新任务复核。若迁移时需重写规则，限定为具体项目的跨版式结果。

[返回研究问题](learning.md) · [验收指标与实验矩阵](README.md)
