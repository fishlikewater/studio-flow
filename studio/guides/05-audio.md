# 第 5 步 · 配音（audio）创作引导

**这一步产出**：`audio.csv` + 全部台词音频（48kHz）。**音频定稿后才生成画面。**

## 开始前

- 剧本已定稿。
- 声线卡已建（第 4 步），含机器参数块（`tool` / `profile_id` / `language` / `seed`）。
- 明确 `episode.json.audio_mode`（voiceover / tts-lipsync / native-av）。
- 已跑 `./studio/run env --capability tts`，确认哪个 TTS 工具可用。

## 选工具（计划阶段）

```bash
./studio/run plan <ep> --set tts=local:voicebox --confirm
# 或先看探活结果与候选：./studio/run pick <ep> --capability tts
```

- `tts.auto_order` 为 `voicebox → cosyvoice2 → gpt-sovits → edge-tts`，探活通过的第一个即为推荐。
- 同集锁定一个工具；`audio.voice-lock` 会拦"声线卡工具与锁定不一致"。
- `native-av` / `source-audio` / `music` 不要求 tts 计划。

## 操作步骤

1. **定声线参数**：音色、语速（0.9–1.0）、情感写进声线卡，全集不变；`seed` 固定防跨句漂移。情绪、重音、停顿、方言写进卡末 `instruct`，同一角色全集一致（例：东北口音、语速 0.95、外冷内热）。
2. **建 Voicebox 档案**（用 Voicebox 时）：在 assets 工序跑
   ```bash
   ./studio/run voice <ep> --id voice-narrator --sample ref.wav \
     --authorization "本人" --transcribe --separate --clean
   ```
   自动清洗样本、建 profile、上传样本并写声线卡；样本带 BGM 时优先 `--separate`（demucs），噪声底 > -42 dB 会 FAIL。
3. **逐句合成**：`./studio/run tts <ep>`，按 `[Sxx]` 逐段生成 `audio/*.wav`（统一 48kHz），自动回填 `dur_s`、记录文本 hash 并记账。
   - 改了某句文本后直接重跑即可：hash 不匹配会自动重生成（输出 `[REGEN]`），无需 `--force`。
   - 只补某几段：`--only A01,A03`；覆盖重生成：`--force`；换地址：`--base-url` 或 `VOICEBOX_BASE_URL`；换引擎：`--engine qwen`。
   - 任意 OpenAI 兼容服务：`--api openai --provider openai-compatible --base-url <地址> --profile <voice>`（地址也可用 `STUDIO_FLOW_TTS_BASE_URL`）。
   - 服务未启动会明确 FAIL（不会假装成功）。
4. **试听**：重点听专有名词、数字、断句；不满意改台账文本后重跑 `./studio/run tts`（会自动重生成该段）。
5. **写清单**：`audio.csv` 填 `seg_id/shot_id/speaker/voice_id/text/file/dur_s`（`./studio/run tts` 会自动补 `file` 与 `dur_s`）。
6. **对齐时长**：单段音频时长与分镜 `dur_s` 接近（±20%）。
7. **无服务演练**：`./studio/run mock <ep>` 生成 `*.mock.wav`，`audio.files` 会 SKIP；发布前必须替换真实音频。

## 合格示例

```csv
seg_id,shot_id,speaker,voice_id,text,file,dur_s
A01,S01,旁白,voice-narrator,她手里这支绒花，能让枯枝重新开花,audio/A01.wav,4.5
```

## Voicebox 接入要点

- 启动：Windows MSI 安装后打开 App，服务在 `http://127.0.0.1:17493`；Docker 用 `docker compose up`。
- 探活：`GET /health`；API 文档：`http://127.0.0.1:17493/docs`。
- 中文用 Qwen3-TTS（引擎 id `qwen`；0.6B 对 6GB 显卡更稳）；**OmniVoice 权重是 CC-BY-NC，商用片禁用**。
- 语气/语速可用声线卡 `instruct` 自然语言控制（Qwen3-TTS 支持）。
- 许可：代码 MIT，分发二进制含 GPL 组件（本地创作自用不受影响）；商用输出以具体权重许可为准。
- 安全：默认只连本机回环地址；0.7 起对跨站/DNS rebinding 有收紧，走反向代理或 Docker 端口映射前先读官方 changelog。

## 常见错误

- 整篇一次合成 → 语气漂移、吞字。
- 先出画面再配音 → 口型与情绪脱节。
- 台账里 `shot_id` 与剧本对不上 → `audio.coverage` 拦。
- 换声线不更新卡 → 跨集音色不一致，`audio.voice-lock` 拦。
- 用 `edge-tts` 却指望音色克隆 → 它不支持克隆。
- 参考样本带 BGM/环境声 → 克隆出杂音；`audio.voice-sample` 拦，用 `./studio/run voice --separate/--clean` 重做。
- 方言/口音与人物设定不符 → 审片按声音一致性退回，重建声线卡或改设定。
- 多角色音色太接近 → 观众分不清谁在说话，至少一项（音色/语速/口音）明显区分。
- 改了台词不重跑 → `audio.text-hash` 拦；重跑 `./studio/run tts` 自动重生成。`tts` 现在按 `/generate/{id}/status` 异步取音频，不再依赖 `/history`。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `audio.csv-exists` `audio.header` `audio.files` `audio.durations` `audio.coverage` `audio.voice-cards` `audio.voice-lock` `audio.voice-sample` `audio.text-hash` | `audio.attest-audio` | 每句都听了吗？ |
| native-av：`audio.files` 跳过 | | 专名读法对吗？ |
| | | 每段时长接近分镜吗？ |

## 过关后

`./studio/run advance <ep>` → 进入生成（mv 管线为配乐）。
