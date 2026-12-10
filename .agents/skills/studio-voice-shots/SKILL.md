---
name: studio-voice-shots
description: 为 studio-flow 做声音与生成：选声音来源模式、克隆声线、先配音后生成、对口型、抽卡筛选与修复。当用户要求"配音/对口型/生成镜头/声音和画面对不上/抽卡"时使用；不用于选题脚本与发布。
---

# 声音与生成（audio / music / shots）

## 先做决策：声音来源

读 `episode.json.audio_mode`，不要在流程里临时改：

| 模式 | 声音从哪来 | 工具能力 |
|---|---|---|
| `native-av` | 视频模型同步产声 | 平台原生音画同步 |
| `tts-lipsync` | TTS 后驱动口型 | `tts` + `lipsync` |
| `voiceover` | 旁白，不对口型 | `tts` |
| `music` | 音乐生成 | `music-gen` |
| `source-audio` | 原素材声音 | 无生成 |

同一集不混用（BGM 除外）。详见 `studio/spec/audio-spec.md`。

## 步骤（tts-lipsync 为例）

1. **声线卡**：用 `tts` 克隆（CosyVoice2），音色/语速/情感锁死。
2. **分句合成**：逐句出 wav，写 `audio.csv`（text/file/dur）。
3. **试听**：签核 `audio.attest-audio`。
4. **生成**：先音频后画面；I2V 微动或口型驱动。
5. **抽卡**：每镜记录 take 数与废片原因；崩脸/崩手局部重绘或换镜。
6. **口型抽检**：每句首/中/尾帧。

## 能力与工具

- `tts`：CosyVoice2（6GB 可跑）→ GPT-SoVITS → edge-tts 兜底
- `lipsync`：MuseTalk / LatentSync / Wav2Lip / LivePortrait
- `image2video`：Wan2.1 1.3B（480p）、AnimateDiff（微动）
- `interpolation`：rife-ncnn-vulkan（成片前统一 60fps）
- 调用前 `./studio/run env`；调用后写 `locks.toolchain` 与 `locks.tts/video_model/seed`

## 门禁对应

| 工序 | 检查 | 签核 |
|---|---|---|
| audio | `audio.csv-exists` `audio.header` `audio.files` `audio.coverage` `audio.voice-cards`（native-av 跳过 files） | `audio.attest-audio` |
| music | `music.track` `music.duration` | `music.attest-music` |
| shots | `shots.dirs` `shots.prompt-md` `shots.takes` `shots.refs`（native-av 加 `shots.audio-brief`） | `shots.attest-consistency`（drama/talking 加 `shots.attest-lipsync`） |

## 常见坑

- 先出画面再配音 → 口型与情绪脱节，返工最贵。
- take 不记录 → 命中率无法复盘。
- 同集换声线/换模型 → 音色与画风漂。
- native-av 不支持的语言 → 口型崩，退回 tts-lipsync。
