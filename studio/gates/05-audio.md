# 门禁 05 · 配音（audio）

**目标**：全部台词/旁白定稿——先声音后画面。
**交付物**：`audio.csv` + `audio/` 音频文件（`native-av` 模式下音频随画面生成）
**适用管线**：portrait、drama、talking、graphic、montage、localize

## 自动检查（`./studio/run check`）

| ID | 判据 | 说明 |
|---|---|---|
| `audio.csv-exists` | `audio.csv` 存在 | |
| `audio.header` | 含 `seg_id,shot_id,speaker,voice_id,text,file,dur_s` | |
| `audio.files` | 每行 `file` 存在且 ≥2KB | **native-av 时跳过**；同名的 `.mock.wav` 视为演练占位并 SKIP |
| `audio.native-av` | 提示：须在 edit 验收音轨与口型 | 仅 native-av |
| `audio.durations` | 实测时长与 `dur_s` 一致（±20%，ffprobe 缺失则 SKIP） | |
| `audio.coverage` | 剧本每个 `[Sxx]` 段有对应行 | 与模式无关 |
| `audio.voice-cards` | 每个 `voice_id` 有声线卡 | 与模式无关 |
| `audio.voice-lock` | 声线卡有机器参数块时：`tool`/`language` 齐全；`voicebox` 必须有 `profile_id`；同集工具唯一且与 `locks.toolchain.tts` 一致；授权行非空 | 旧卡无 JSON 块则 SKIP |
| `audio.voice-sample` | 卡内 `sample` 存在、3–30s；`sample_noise_floor_db` ≤ -42（有 BGM 会克隆出杂音） | 旧卡无 `sample` 字段则 SKIP |
| `audio.text-hash` | `locks.tts.segments` 的文本 hash 与当前 `audio.csv` 一致 | 旧集无 hash 记录则 SKIP；改词后须重跑 `./studio/run tts` |

> `native-av` 模式：`audio.csv` 仍要填 `text`（台词稿）与 `dur_s`，`file` 可空；音色由声线卡指定。

## 人工签核

```bash
./studio/run attest <ep> audio.attest-audio --note "逐段试听：语气/断句/专名读法通过"
```

## 退出标准

- 每句台词在清单中，且与剧本文本一致。
- 声线卡参数锁定，全集不换；工具与档案写入 `locks.tts` / `locks.toolchain.tts`。
- 参考样本 5–15s、无 BGM、无削波；`audio.voice-sample` PASS（旧卡 SKIP）。
- 声线卡记录音色/语速/情感/方言口音，同集不换。
- 台词文本 hash 与音频一致；改词后已重跑 `./studio/run tts`（`audio.text-hash` PASS 或旧集 SKIP）。
- 专有名词、数字读法核对；单段时长与分镜接近（±20%）。

## 常见失败

- 先出画面再配音 → 口型与情绪脱节。
- `native-av` 换了音色却没更新声线卡 → 跨镜音色漂。
- 长文本整段合成导致吞字。
- 参考样本带 BGM/环境声 → 克隆出杂音；用 `./studio/run voice --separate/--clean` 重做，`audio.voice-sample` 拦。
- 改了台词直接 `check` → `audio.text-hash` 拦；重跑 `./studio/run tts` 自动重生成。
- 多个 `voice_id` 混用不同 TTS 工具 → `audio.voice-lock` 拦。

## AI 可调用工具（先跑 `./studio/run env --capability tts`）

| 能力 | 工具（按 auto_order 自动选可用者） | 接口 | 产物 |
|---|---|---|---|
| `tts` | **Voicebox**（并列首选，REST）/ CosyVoice2 / GPT-SoVITS / edge-tts（无克隆）/ OpenAI 兼容服务 | http / python / cli | `audio/*.wav`（48kHz） |
| `qc` | ffmpeg loudnorm | cli | 响度数值 |

```bash
./studio/run plan <ep> --set tts=local:voicebox --confirm   # 计划阶段锁工具
./studio/run pick <ep> --capability tts                     # 探活并按 auto_order 推荐
./studio/run voice <ep> --id voice-narrator --sample ref.wav \
  --authorization "本人" --transcribe --separate --clean     # assets 工序建档案/写声线卡
./studio/run tts <ep> [--engine qwen] [--only A01,A03]      # Voicebox 逐句合成并回填 dur_s
./studio/run tts <ep> --api openai --base-url <url>         # OpenAI 兼容 /v1/audio/speech
./studio/run mock <ep>                                      # 无服务时演练：生成 .mock.wav 占位
```

`./studio/run voice` 的可选依赖：`--separate` 需要 demucs；`--rnnoise-model` 需要 `.rnnn` 模型；`--transcribe` 需要 Voicebox 已下载 whisper 模型。音色、语速、情感与 `profile_id` 写入声线卡；调用后写 `locks.tts` 与 `locks.toolchain.tts`。Voicebox 权重许可与 OmniVoice 非商用限制见 [audio-spec](../spec/audio-spec.md)。
