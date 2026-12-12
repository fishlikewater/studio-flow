# 门禁 08 · 剪辑（edit）

**目标**：剪出成片，参数达标，工程可回溯。
**交付物**：`edit/` 工程 + `export/<集ID>-final.mp4`

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `edit.project` | `edit/` 有工程文件，或 `export/` 已出片 |
| `edit.export-params` | 成片 1080×1920、帧率 ≥24、时长目标 ±20%（需 ffprobe） |
| `edit.audio-stream` | 成片必须含音轨（native-av 尤其要验，防止无声导出） |

## 人工签核

| 管线 | 签核 ID | 要求 |
|---|---|---|
| 全部 | `edit.attest-finish` | 字幕零错字、响度 ≈ -14 LUFS、色温统一 |
| drama、talking | `edit.attest-lipsync` | 逐句口型首/中/尾帧抽查通过 |
| mv | `edit.attest-beat` | 换镜与鼓点/歌词节点对齐 |

## 退出标准

- 镜头顺序与分镜一致，转场不跳。
- 对白电平统一、无爆音；字幕零错字且时间轴对齐。
- 曝光/色温统一，调色有示波器依据，不只看滤镜。
- BGM 比人声低 10–15 dB；BGM/环境音/动作音分层，对话段让出人声。
- 工程文件存档，返工不用重来。

## 常见失败

- 不测响度，平台一压人声听不清。
- 字幕识别后不校对，人名/非遗名全错。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `render` | FFmpeg（剪辑/字幕/转码）；Remotion/剪映兜底 | cli | `export/*.mp4` |
| `asr` | faster-whisper / WhisperX | cli/python | 字幕文件 |
| `interpolation` | rife-ncnn-vulkan（24→60fps） | cli | 丝滑成片 |

AI 默认走 FFmpeg 脚本化剪辑；GUI 只在效果确实不够时人工介入。调用后写 `locks.toolchain`。
