# 门禁 06 · 配乐（music）

**目标**：歌曲/BGM 先定稿，分镜按节拍排。
**交付物**：`music/` 或 `audio/` 下的音轨
**适用管线**：mv

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `music.track` | `music/` 或 `audio/` 下存在 mp3/wav/m4a/flac |
| `music.duration` | 音轨时长 ≥ 目标 × 0.8（需 ffprobe，缺失则 SKIP） |

## 人工签核

```bash
./studio/run attest <ep> music.attest-music --note "Suno 生成，已确认商用条款；副歌节点标记完成"
```

## 退出标准

- 音轨完整、可循环或已裁剪。
- 生成工具的商用条款已确认并记录。
- 副歌/鼓点位置标注，供分镜卡点。

## 常见失败

- 先做画面再找歌 → 卡点永远对不齐。
- 商用条款没确认就发。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `music-gen` | ACE-Step / MusicGen（6GB 短曲可试） | python/api | `music/*.wav` |
| `qc` | ffprobe | cli | 时长核验 |

生成参数与模型写 `locks.toolchain`；长曲建议云 GPU 跑同一模型。
