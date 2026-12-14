# 门禁 16 · 渲染（render）

**目标**：每镜按输出规格出成片，摄影合成到位，可直接进剪辑。
**交付物**：`shots/Sxx/takes/Sxx-final.mp4` + 分层通道 + 「渲染」节。
**适用管线**：anime

## 自动检查（`run check`）

| ID | 判据 |
|---|---|
| `render.setup` | 「渲染」节引擎/采样/通道已填 |
| `render.outputs` | 每镜 `takes/Sxx-final.mp4` 存在；`.mock.` 占位视为 SKIP |
| `render.qc` | ffprobe 分辨率等于 `episode.json.output`；时长与分镜 `dur_s` 差 ≤0.6 秒 |

## 人工签核

| 签核 ID | 要求 |
|---|---|
| `render.attest-quality` | 景深/辉光/颗粒/调色一致；相邻镜接缝无闪烁、无分辨率跳变 |

## 退出标准

- EEVEE 采样 ≥64、运动模糊按需；Cycles 只做低采样+降噪兜底。
- beauty/depth/normal/AO 至少四路通道；depth 用于景深，不靠全屏模糊。
- 合成参数与风格卡一致，同场复用；颗粒固定 seed。
- 编码 H.264、码率 ≥20 Mbps；文件命名固定，不覆盖旧版。

## 常见失败

- 分辨率/帧率与输出规格不符。
- 合成过重，辉光糊脸、颗粒像噪声。
- 每镜参数各调一套，剪在一起像换片。
- 交付未压缩帧序列占满磁盘。
