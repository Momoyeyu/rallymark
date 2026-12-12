# 实验数据索引

数据按研究问题、实现快照、实验条件归档。条件分组的独立单位是输入、模型、后处理参数和运行环境的组合。相同输入可以参与多个条件，评估时应按实际条件区分。

## 数据集

| 数据 | 一次观察 | 内容 |
| --- | --- | --- |
| [六场女单](datasets/six-match/) | 一个回合区间 | 整秒人工 GT、原视频哈希、校准位置。三个调参阶段共享。 |
| [完整转播](datasets/wtt-full-matches/) | 一局或一次记分更新 | 3 场分局实验的人工参考，另含 38 场转播索引。 |

## 回合检测与分局

| 实现快照 | 实验条件 | 数据 |
| --- | --- | --- |
| FTT `540cc9f`，RallyMark 评价器 `f081bd8` | 固定裁剪与横向校准，Top-N × 邻域 | [原始 TAD/OCR、评估与压缩网格 CSV](rally-detection/ftt-540cc9f/calibration-and-top-k/) |
| RallyMark `f0b1fbf` | 原规则扩搜、保护规则、细化、确认和保守重筛，冻结模型输出 | [搜索协议、阶段汇总、稳定性和逐 GT 复核](rally-detection/rallymark-f0b1fbf/extended-search/) |
| FTT `c836c83` | OCR 加分修复前后、比分约束与三轮选参 | [观测、输出、网格、配置、消融与性能基准](rally-detection/c836c83/score-constraints/) |
| RallyMark `180cb09` → `04979c7` | 三局样片，整片融合与按局融合 | [基线原始输出](multi-game/180cb09/whole-video/) · [分局版原始输出](multi-game/04979c7/game-aware/) · [人工计分匹配与运行配置](multi-game/comparison/) |
| RallyMark `7bd20a6` | 按局融合，打满五局与七局 | [BO5、BO7 原始预测与评价](multi-game/7bd20a6/game-aware/) |

[文件清单](artifacts.json) 是本目录内导入实验产物的索引。每行逻辑记录包含 `logical_path`、实际文件 `path`、当前文件 `sha256`、原始相对路径 `source_path` 和原始指纹 `source_sha256`。多个条件共享同一份内容时按 `path` 读取，目录中只保存一份。例如比分约束版复用基线的 TAD 候选。导入只将历史机器路径中的文件名保留为来源标识，数值与时序未改变。初次网格以确定性 gzip 保存，解压后与原始 CSV 一致。

## 计分观测、故障注入与选择性删减

这些实验以 RallyMark `f4d1704` 的实现为对照。新增记录按实验条件保留在同一版本的子目录中，旧输入继续使用上表的指纹索引。复算路径和表字段见各报告末节。

| 报告 | 输入与去重方式 | 结果与单位 |
| --- | --- | --- |
| [006](../006-score-ablation.md) | 使用 `artifacts.json` 指向的两代 OCR 与同一 TAD，不重复存放输入 | [逐视频、逐球覆盖变化与汇总](score-ablation/)，每种配置六场 |
| [007](../007-layout-audit.md) | [原版校准探针与参考读数](layout-audit/)，用帧 ID 与解码后像素指纹配对 | [四格读数与对照](score-lattice/)，31 帧开发、62 帧自然抽样。原片和帧缓存在数据目录之外 |
| [008](../008-score-paths.md) | [计分观测与解码](score-paths/)，两份逐帧观测各存一次。相同输出依据 `stream_for_method` 共享。原始逐分标注取自转播库 `annotated/` | 每场 26 个观测条件、五种解码。首五分校准另表记录 |
| [009](../009-selection-risk.md) | 复用 006。仅存故障参数、时间位置和评分，按脚本重放 | [选择性删减](selection-risk/)，同一视频、场景、位置、方法、深度一行 |
| [010](../010-learned-selection.md) | 复用 009 的干预与候选，按视频分外折拟合 | [模型、折外打分与预算对照](learned-selection/)，阈值选择与测试标签隔离 |

## 性能与媒体实验

FTT 项目是下列共享证据的保存端。本索引固定到同一 FTT Git 提交，包含按阶段的原始记录、每次测量、轨迹和消融。

| 实现或实验版本 | 条件 | 详细数据 |
| --- | --- | --- |
| RallyMark `d784d2f` | 4090 D 单卡，串行，两次浏览器上传 | [原始采样、计时口径与轨迹](https://github.com/Momoyeyu/ftt-demo/tree/a00cedabb9ea5a0db05bf1e00ccfc6cff3f73682/docs/data/003-upload-to-result-baseline) |
| FTT `a5143b9`，RallyMark `c0539af` | 并行 TAD/OCR、解码预取、CPU/CUDA OCR、候选一致性与跳转预热 | [消融与轨迹](https://github.com/Momoyeyu/ftt-demo/tree/a00cedabb9ea5a0db05bf1e00ccfc6cff3f73682/docs/data/parallel-inference) |
| FTT `4781dc8` | 4080 SUPER，单任务 1/2/4 卡，四任务积压 | [重复测量与输入、区间一致性](https://github.com/Momoyeyu/ftt-demo/tree/a00cedabb9ea5a0db05bf1e00ccfc6cff3f73682/docs/data/adaptive-gpu) |
| CRF 对照 | 1080p/50 fps，原片及 CRF 23/28/32 | [逐场评价、画质帧和上传轨迹](https://github.com/Momoyeyu/ftt-demo/tree/a00cedabb9ea5a0db05bf1e00ccfc6cff3f73682/docs/data/video-compression) |
| 帧率对照 | 原片、50 fps 重编码、30/25/15 fps；30 fps 后处理消融与原片共同候选池 | [测速、逐场评价及搜索全表](https://github.com/Momoyeyu/ftt-demo/tree/a00cedabb9ea5a0db05bf1e00ccfc6cff3f73682/docs/data/009-frame-rate-ablation) |
| RallyMark `df59cc9` | 原片、MOV 码流复制与 HEVC 转换；缓存输出适配一致性 | [转码重复测量](https://github.com/Momoyeyu/ftt-demo/tree/a00cedabb9ea5a0db05bf1e00ccfc6cff3f73682/docs/data/008-mobile-video-compatibility) · [RallyMark 六场适配](media/df59cc9/original-input-parity.json) · [封装前后指纹](media/df59cc9/remux-packet-audit.json) |

`remux-packet-audit.json` 从原片验收的业务端记录提取编码包摘要、帧数、容器与输入指纹，去掉任务标识和业务探测字段。

## 大文件与外部数据

- 扩展搜索原始全网格由现有归档 `backups/experiments/20261113-002-metadata.tar.gz` 保存，SHA-256 为 `4749249ce134bd9f2509d0db8fc31623992253e635fe7d7f91765db5a6176e5b`。`20261113-002/{unchanged,guarded,refined,confirmation,conservative}/grid.csv` 分别对应五组搜索或重筛。各网格共享候选的一部分，按搜索阶段读取，跨阶段按参数与视频 ID 去重。仓库保存小型逐场与搜索汇总，完整 CSV 需要该归档。
- 六场原片通过[数据集清单](datasets/six-match/dataset.json)的字节数和 SHA-256 匹配。38 场转播与媒体标注在 `mac-studio:~/Projects/school/table-tennis-broadcasts/`。同一场有多个文件时，先匹配指纹再使用标注时间。
- 运行权重依[版本和权重说明](../../services/algorithm/vendor/PROVENANCE.md)核对。模型权重和视频由其既有存储端提供。
