---
name: studio-voice-shots
description: 为 studio-flow 做声音与生成：选声音来源模式、克隆声线、先配音后生成、对口型、多 take 筛选（抽卡）与修复。当用户要求"配音/对口型/生成镜头/声音和画面对不上/抽卡"时使用；不用于选题脚本与发布。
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

1. **声线卡**：`./studio/run voice <ep> --id voice-xxx --sample ref.wav --authorization "本人" --transcribe --separate --clean`；样本 5–15s、无 BGM、噪声底 ≤ -42 dB，参数（engine/model/language/seed）写进卡末 JSON 块。
2. **选工具**：`./studio/run plan --set tts=local:voicebox --confirm`；`./studio/run pick <ep> --capability tts` 会探活并按 auto_order 推荐。
3. **分句合成**：`./studio/run tts <ep>` 逐句出 48kHz wav，自动回填 `audio.csv` 的 file/dur、记录文本 hash、写 `locks.toolchain.tts` 与台账；改词后重跑自动 `[REGEN]`。
4. **试听**：签核 `audio.attest-audio`。
5. **生成**：先音频后画面；I2V 微动或口型驱动；短剧按七段提示写，参考图编号并写用途。出片前 `./studio/run precheck <ep>` 必须 PASS。
6. **抽卡（多 take 筛选）**：每镜记录 take 数与废片原因；预期 1–2 次重抽；崩脸/崩手局部重绘、换脸或换镜。
7. **验收**：按 `studio/spec/drama-spec.md` 勾 8 项，结论写进 prompt.md `## 验收`；drama 由 `shots.acceptance` 强制。
8. **口型抽检**：每句首/中/尾帧。

## 能力与工具

- `tts`：Voicebox（REST，中文用 Qwen3-TTS；`./studio/run tts` 内置）→ OpenAI 兼容 `/v1/audio/speech`（`--api openai`）→ CosyVoice2（6GB 可跑）→ GPT-SoVITS → edge-tts 兜底（不支持克隆）
- `music-gen`：ACE-Step → MusicGen
- `lipsync`：MuseTalk / LatentSync / Wav2Lip / LivePortrait
- `image2video`：Wan2.1 1.3B（480p）、AnimateDiff（微动）
- `interpolation`：rife-ncnn-vulkan（成片前统一 60fps）
- 调用前 `./studio/run env --capability tts`；调用后写 `locks.toolchain`、`locks.tts/video_model/seed`

## 门禁对应

| 工序 | 检查 | 签核 |
|---|---|---|
| audio | `audio.csv-exists` `audio.header` `audio.files` `audio.durations` `audio.coverage` `audio.voice-cards` `audio.voice-lock` `audio.voice-sample` `audio.text-hash`（native-av 跳过 files） | `audio.attest-audio` |
| music | `music.track` `music.duration` | `music.attest-music` |
| shots | `shots.dirs` `shots.prompt-md` `shots.takes` `shots.refs`（native-av 加 `shots.audio-brief`；drama 加 `shots.acceptance`） | `shots.attest-consistency`（drama/talking 加 `shots.attest-lipsync`） |

## 常见坑

- 先出画面再配音 → 口型与情绪脱节，返工最贵。
- 样本带 BGM/环境声 → 克隆出杂音；`audio.voice-sample` 拦，用 `./studio/run voice --separate/--clean` 重做。
- 改了台词不重跑 → `audio.text-hash` 拦；重跑 `./studio/run tts` 自动重生成。
- take 不记录 → 命中率无法复盘。
- 同集换声线/换模型 → 音色与画风漂；`audio.voice-lock` 会拦工具/档案不一致。
- 缺参考图直接生成 → 人物/道具必漂；先补图再出。
- 便宜模型连抽 3 次仍崩 → 总成本反而更高，及时换模型。
- native-av 不支持的语言 → 口型崩，退回 tts-lipsync。
- 没启动 Voicebox 就 `./studio/run tts` → 明确 FAIL；先 `./studio/run env --capability tts` 探活。
- 换机器后探活全 MISS → 检查解释器与 PATH；probe 里的 `{python}` 会用当前执行器解释器。
- 用 OmniVoice 出商用片 → 权重 CC-BY-NC，违规。
