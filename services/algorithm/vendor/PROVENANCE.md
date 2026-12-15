# FTT source snapshot

## Released detector

RallyMark loads yubodata’s FTT dual-adapter checkpoint from ModelScope revision
`6dec70ce6e949b0762b22385e62ddc491a02d3f2`. Its SHA-256 is
`19f8fe270cd3cf3da7127db415298316b38338dfae55aa9bdf23f82d5b7d2f40`.
The inference entry point checks the checkpoint format, dataset identifier,
seed 42 and zero-based epoch index 34. [Published asset hashes](https://www.modelscope.ai/models/yubodata/ftt-dual-adapter-tad-ocr-15raw/resolve/6dec70ce6e949b0762b22385e62ddc491a02d3f2/SHA256_MANIFEST.json) · [Checkpoint loader](ftt/code/scripts/infer_ftt_single_video_20261110.py)

The release distinguishes its 343-segment development split from the earlier 400-segment version. It lists 224 training segments,
56 validation segments and 63 reserved for testing. The authors report
freezing the VideoMAEv2-G and V-JEPA2.1 backbones and training internal
adapters, fusion and hierarchical detection and relation layers. They report
35 epochs on four A100 GPUs and approximately 1,484 seconds per epoch.
RallyMark uses the released weights for inference. [Upstream model card](https://www.modelscope.ai/models/yubodata/ftt-dual-adapter-tad-ocr-15raw/resolve/6dec70ce6e949b0762b22385e62ddc491a02d3f2/README.md) · [Upstream training report](https://www.modelscope.ai/models/yubodata/ftt-dual-adapter-tad-ocr-15raw/resolve/6dec70ce6e949b0762b22385e62ddc491a02d3f2/FTT_training_report.md)

## Where the joint method starts

The [initial import](https://github.com/Momoyeyu/ftt-demo/tree/079a10f) preserves the upstream detector, confidence-seeded motion grouping, stable scoreboard readings, legal point filtering and fixed lookback. The release also includes experimental start refinement and local high-rate OCR near score changes. Its default CLI writes motion and scoreboard outputs separately.

The experimental and application repositories share one research lineage. Joint interval fusion, ranked orphan protection, score-constrained fragment absorption, deletion and score inference were developed for this project. The files `code/postprocess_rallies.py` and `code/ftt_score_rules.py` were copied from the project's experimental repository into the vendor tree. Game partitioning and terminal recovery are in [scoreboard_games.py](../src/rallymark_algorithm/scoreboard_games.py). See the [revision and evidence map](../../../docs/paper/submission/contributions.md).

## RallyMark integration

Source repository https://github.com/Momoyeyu/ftt-demo at commit c836c83bbbfa0327a25f6cb6077cafa83bb69f10 (score-constrained postprocessing, OCR, layout calibration and configuration); unchanged backbone/inference snapshot 540cc9fb903698d57658dbd7bd98a758ede577e0.

Includes inference modules, matching configs/class maps, scoreboard OCR and postprocessing,
OpenTAD/V-JEPA2 and the bundled timm compatibility snapshot. Video, GT and weights are excluded.
SHA256_MANIFEST.json records the upstream asset hashes. Code in this directory is a vendor
snapshot and retains its original third-party licenses. OpenTAD, V-JEPA2 and timm license files
are included in their respective trees. No overall relicensing is asserted.

Local adaptation in infer_ftt_single_video_20261110.py sets both backbone paths from
WEIGHTS_ROOT before loading. The inference math, sampling, NMS and checkpoint are unchanged.
Updates should replace this snapshot explicitly and run the sample GPU acceptance test.

The score stage was evaluated first in FTT across six matches and 11,653 configurations.
See docs/001-rally-detection.md and the FTT source commit for the development metrics and limitations.
No model weights, sampling or GPU math changed in this update.

The synthetic score problem fixtures and independent oracle tests are included from this same source commit and run in product CI. Their authority remains the FTT repository.

Performance update: FTT commit a5143b9 adds optional per-thread decoder reuse and bounded ordered prefetch, retaining the 768/384 global windows, frame tensors, inference math and global NMS. All 33 sample-window tensor hashes and all 200 rally / 500 action outputs match the baseline. OCR adds explicit CPU/CUDA selection and provider validation. The product runs the two subprocess branches in parallel with independent logs and cancellation; CUDA OCR failures retry on CPU. See the [throughput report](../../../docs/003-latency-and-throughput.md) for measured ablations. NumPy 1.26.4 and ORT GPU 1.16.3 are pinned in the product GPU lock; the CPU ORT distribution is excluded on Linux to avoid overwriting the shared module.

Multi-GPU update: FTT commit 4781dc8 partitions unchanged global 768/384 windows contiguously across reserved GPUs, concatenates raw window predictions in original order and runs global NMS once. No video segmentation or re-encoding occurs. Hardware allocation is recorded per attempt, separately from immutable inference hyperparameters. See the [throughput report](../../../docs/003-latency-and-throughput.md#多卡分配与积压) for allocation experiments and limits.

Supervisor follow-up: FTT commit 3e05fd4 retains failed-shard output through reader drain, cancels peers promptly and forwards a final OOM cause for bounded retry. A maintained subprocess test covers the exited-shard/final-line race and peer termination. Inference math remains unchanged.
