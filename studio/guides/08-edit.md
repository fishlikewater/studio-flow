# 第 8 步 · 剪辑（edit）创作引导

**这一步产出**：`edit/` 工程 + `export/<集ID>-final.mp4`。

## 开始前

- 所有镜头已签核，音频/配乐就绪。

## 操作步骤

1. **对齐**：按分镜顺序摆放镜头，台词与画面逐句对齐。
2. **字幕**：语音识别出字幕 → 逐句校对（人名、非遗名重点）。
3. **调色**：全片统一 LUT/参数，来自系列 bible；避免逐镜色温跳。
4. **插帧**：24 → 60fps（RIFE），提升丝滑感。
5. **混音**：人声 ≈ -14 LUFS；BGM 比人声低 10–15 dB；片头片尾淡入淡出。
6. **导出**：1080×1920、60fps、码率 ≥20Mbps。
7. **存工程**：`edit/` 留工程文件，返工不用重来。

## 合格示例（导出参数）

```
1080x1920 / 60fps / H.264 / ≥20Mbps / -14 LUFS / 峰值 ≤ -1 dBTP
```

## 常见错误

- 不测响度 → 平台一压人声听不清。
- 字幕不校对 → 名字全错。
- 工程不存 → 改一个字要重做。
- 忘记加音轨 → `edit.audio-stream` 拦。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `edit.project` `edit.export-params` `edit.audio-stream` | `edit.attest-finish` | 字幕零错字吗？ |
| | drama/talking：`edit.attest-lipsync` | 口型逐句对吗？ |
| | mv：`edit.attest-beat` | 换镜卡在鼓点上吗？ |

## 过关后

`./studio/run advance <ep>` → 审片。
