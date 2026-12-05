# 六场女单标注

[数据清单](dataset.json) 按比赛 ID 绑定原视频的时长、大小和 SHA-256。[人工 GT](gt/) 保存整秒回合区间，字段 `start_s` 与 `end_s` 均为视频偏移秒。输入文件路径 `videos/<id>.mp4` 相对于原片归档根。本地实验归档在 `.runtime/experiments/20261113-001/`。

[裁剪位置](layout/) 使用同一横向校准逻辑，按视频 ID 对应。[评价口径](../../../001-rally-detection.md#数据与评价)说明 IoU、数据复用和边界限制。
