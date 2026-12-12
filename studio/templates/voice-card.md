# 声线卡：{{ID}}

- 来源：（真人授权样本 / 平台音色名）
- 克隆工具：（Voicebox / CosyVoice2 / GPT-SoVITS / 平台音色）
- 参数：音色 ID / 语速 / 音调 / 情感 / 方言或口音
- 参考样本：（文件路径，≥5 秒干净人声）
- 授权（真人克隆必填）：授权人 / 日期 / 范围

## 机器参数（`run tts` 与 `audio.voice-lock` 读取）

```json
{"tool": "voicebox", "profile_id": "", "engine": "qwen", "model": "0.6B", "language": "zh", "seed": 42, "instruct": "温柔克制，语速 0.95", "sample": "assets/voices/samples/voice-id.wav", "sample_dur_s": 8.0, "sample_noise_floor_db": -55.0, "reference_text": "样本逐字稿", "authorized": "本人"}
```

- `tool` 写工具 id（voicebox / cosyvoice2 / gpt-sovits / edge-tts），同集所有声线卡必须一致。
- `voicebox` 必须填 Voicebox 里已建好的 `profile_id`；`engine` 用 Voicebox 引擎 id（`qwen` / `qwen_custom_voice` / `qwen_voice_design` / `luxtts` / `chatterbox` / `chatterbox_turbo` / `tada` / `kokoro` / `omnivoice`）。
- `model` 与引擎匹配：qwen 用 0.6B/1.7B，tada 用 1B/3B；`instruct` 可选（语气/语速等自然语言指令）。
- `seed` 固定以保证跨句音色稳定。
- `sample` 可选（`run voice` 自动写入）：样本需 5–15s、无 BGM；`audio.voice-sample` 按 `sample_dur_s` 与 `sample_noise_floor_db` 校验。
- 不克隆（平台音色）也要如实写 tool 与授权说明。
