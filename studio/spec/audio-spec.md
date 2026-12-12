# 声音规范

## 零、先分清声音从哪来（audio_mode）

建集时在 `episode.json` 锁定一种声音模式。**不同工具的能力不一样，必须在流程里显式声明，不能凭感觉。**

| 模式 | 声音从哪来 | 2026 典型工具 | 适用管线 |
|---|---|---|---|
| `native-av` | 视频模型生成时**同步产出声音与口型** | 即梦 Seedance 2.x（原生音画同步、多语言）、Veo 3.x、Sora 2、Vidu Q4 | drama、talking（可选） |
| `tts-lipsync` | 先 TTS 出音，再驱动口型 | Voicebox（Qwen3-TTS 等）/ CosyVoice / GPT-SoVITS + 平台对口型、HeyGen、Wav2Lip | drama、talking（默认） |
| `voiceover` | 旁白/解说，画面不对口型 | Voicebox / CosyVoice / 剪映朗读、魔音工坊 | portrait（默认）、montage、localize |
| `music` | 音乐生成器 | Suno、海绵音乐 | mv |
| `source-audio` | 保留/混用原素材声音 | 混剪、译制 | montage、localize |

### 怎么判断一个模型是否原生带声音（实操四步）

1. **看结果**：生成后播放，或 `ffprobe` 查有没有 audio stream。
2. **看开关**：平台是否有"音频/对白/声音"开关；文档是否写"原生音画同步 / 音效同步 / 支持对白"。
3. **看口型**：原生音画同步通常直接对上说话口型；纯画面模型不会。
4. **看限制**：多数原生音画同步只支持有限语言与音色，不支持的语言会退化成"对不上"。

结论写进该集 `episode.json.audio_mode`，不要靠记忆。

### 硬约束

- 同一集只用一个主声音模式，**不混用**（BGM 除外）。
- `native-av` 也必须先定台词稿（`audio.csv` 的 `text` 必填，`file` 可空），音色在声线卡指定。
- `native-av` 的口型质量要看平台与语言，不达标的镜头退回 `tts-lipsync`。
- 成片必须验音轨：`edit.audio-stream` 检查，防止导出忘带声音。

## 一、声线卡制度

每个角色、每个固定旁白各建一张 `assets/voices/voice-<id>.md`：

| 字段 | 必填 | 说明 |
|---|---|---|
| id | 是 | `voice-<角色id>` 或 `voice-narrator` |
| 来源 | 是 | 克隆样本来源 / 平台音色名 / 授权说明 |
| 克隆工具 | 是 | Voicebox / CosyVoice2 / GPT-SoVITS / 平台音色 |
| 参数 | 是 | 音色ID、语速、音调、情感，一次定死 |
| 样本 | 是 | 参考音频（≥5 秒干净人声） |
| 授权 | 真人克隆必填 | 授权人、日期、范围；无授权不得使用 |
| 机器参数块 | 新卡必填 | 文末 JSON 代码块：`tool / profile_id / engine / model / language / seed` |

同一角色跨集沿用同一张声线卡，不得临时换音色。`native-av` 模式同样要用声线卡指定音色。

### 1.1 机器参数块

声线卡末尾放一个 JSON 代码块，`./studio/run tts` 与 `audio.voice-lock` 读取它：

```json
{"tool": "voicebox", "profile_id": "abc123", "engine": "qwen", "model": "0.6B", "language": "zh", "seed": 42, "instruct": "温柔克制，语速 0.95"}
```

- `tool` 用工具 id（voicebox / cosyvoice2 / gpt-sovits / edge-tts）；**同集所有声线卡必须一致**。
- `voicebox` 必须有 `profile_id`（Voicebox 里建好的声线档案）。
- OpenAI 兼容路径同样用 `profile_id`，填服务要求的 voice 名（如 `alloy` 或自定义音色名）。
- `engine` 用 Voicebox 引擎 id：`qwen` / `qwen_custom_voice` / `qwen_voice_design` / `luxtts` / `chatterbox` / `chatterbox_turbo` / `tada` / `kokoro` / `omnivoice`；`model` 与引擎匹配（qwen：0.6B/1.7B；tada：1B/3B）。
- `instruct` 可选，用自然语言写语气/语速（Qwen3-TTS 支持）；`seed` 固定，防止同角色跨句音色漂。
- 旧卡没有 JSON 块时门禁 SKIP，不追溯判 FAIL；新集必须写。

### 1.2 工具选择与锁定

TTS 与画面类工具走同一套"先计划、后调用、再记账"：

```bash
./studio/run env --capability tts                    # 探活：Voicebox 用 HTTP /health
./studio/run plan <ep> --set tts=local:voicebox --confirm
./studio/run pick <ep> --capability tts              # 按 auto_order + 探活写入 locks.toolchain.tts
./studio/run tts <ep>                                # 逐句合成，写 locks.tts 与调用台账
```

- `capabilities.json.tts.auto_order`：`voicebox → cosyvoice2 → gpt-sovits → edge-tts`，探活通过的第一个即为推荐（Voicebox 与 CosyVoice2 并列首选）。
- `./studio/run tts` 内置两种协议：Voicebox REST（`api_style=voicebox`）与 OpenAI 兼容 `/v1/audio/speech`（`api_style=openai`）。任何兼容服务都可用 `--api openai --provider openai-compatible --base-url ... --profile <voice>` 接入。
- 地址优先级：`--base-url` → `VOICEBOX_BASE_URL` / `STUDIO_FLOW_TTS_BASE_URL` → `capabilities.json` 条目的 `base_url` → 内置默认；执行器不写死某台机器的地址。
- 引擎/模型枚举从运行中的 Voicebox `/openapi.json` 读取，失败时回退内置列表并交由服务端校验。
- 锁定结果写 `episode.json.locks.toolchain.tts`（provider / profiles / model / language / seeds / api），声线逐个记在 `locks.tts.profiles`。
- 调用后必须记账（本地 `credits=0` 也要记），`./studio/run tts` 自动写 `tool_calls`。
- 换工具视为换声线：必须重跑该集已产出的音频并重新签核。

### 1.3 Voicebox 接入约束

- 形态：本地桌面 App / Docker，REST 默认 `http://127.0.0.1:17493`（地址从 capabilities 条目读，可用环境变量覆盖）；只连回环地址，不对外暴露。
- 接口：`POST /generate`（profile_id + text + language + model_size + seed；可选 engine / instruct）→ `GET /audio/{id}`；OpenAI 兼容 `POST /v1/audio/speech` 也可直接走 `./studio/run tts --api openai`。以启动后本机 `/docs` 为准。
- 采样率：`./studio/run tts` 用 ffmpeg 统一转 48kHz；ffmpeg 缺失时 WARN，由剪辑阶段统一。
- 许可：代码 MIT，分发二进制含 GPL-3.0 组件；生成音频的商用范围以所用权重为准——**OmniVoice 权重 CC-BY-NC，禁止商用**；Qwen3-TTS / Chatterbox / LuxTTS 等可商用。
- 安全：0.7 起收紧跨站与 DNS rebinding；走反向代理、局域网或 Docker 端口映射前先读官方 changelog。
- 质量：中文用 Qwen3-TTS，先实测专名/数字/断句；不达标换 CosyVoice2 或换更大模型（6GB 显存优先 0.6B）。

### 1.4 参考样本与 `./studio/run voice`

样本质量决定克隆上限：BGM、环境声、削波都会原样进入克隆结果，表现为"杂音"。

```bash
./studio/run voice <ep> --id voice-narrator --sample ref.wav \
  --authorization "本人" --transcribe --separate --clean
# 已有卡重做：加 --force；手写逐字稿：--reference-text "..."（或 @file.txt）
```

- 工序：assets（localize 等无 assets 工序的管线在 audio）。命令会清洗样本 → 调 `/transcribe` 取参考文本 → 建 `/profiles` → 上传 `/profiles/{id}/samples` → 写 `assets/voices/<id>.md`。
- 清洗：`--separate` 用 demucs 分离人声（去 BGM，需 `pip install demucs`）；`--clean` 做高通 + afftdn + 响度标准化；`--rnnoise-model <x.rnnn>` 叠加 RNNoise。
- 样本规范：5–15s（硬限 3–30s）、单声道 48kHz、无 BGM/环境声、无削波；`sample_noise_floor_db` > -42 dB 判定背景声过大，`audio.voice-sample` 会拦。
- 参考文本必须与样本逐字一致；`--transcribe` 默认 `small`，专名多时换 `medium/large` 或手写。
- 声线卡 JSON 记录 `sample / sample_dur_s / sample_noise_floor_db / reference_text / authorized`；旧卡没有这些字段时门禁 SKIP。
- 样本存 `assets/voices/samples/<id>.wav`（10s 约 1MB），属于参考资产；涉隐私可只留本机，团队协作时自行分发并在卡内更新路径。
- Voicebox 0.7.x 的 `/generate` 是异步：`status` 走 `/generate/{id}/status`（SSE），音频走 `/audio/{id}`；适配器不再依赖 `/history`。
- `./studio/run tts` 会为每段记录文本 sha256；改词后重跑自动重生成，`audio.text-hash` 校验文本与音频一致。

## 二、铁律：先声音后画面

台词音频定稿（含语气、停顿）之后，才生成带口型的画面。顺序反了会出现"嘴对上了但表情和情绪脱节"。

`native-av` 的例外：声音与画面同一次生成，但仍须**先定台词稿与音色**，再进 `shots`。

允许的例外：非台词镜头（空镜、拟人、旁白配图）可先出画面。

## 三、口型规则

- 台词镜头：近景或中景、正脸或 15° 内偏脸。
- 禁止：侧脸对白特写、远景口型、手/道具挡嘴、大幅转头说话。
- 口型同步方式优先级：`native-av`（原生）> 音频驱动画面 > 后期对口型。
- 逐句检查：每句台词至少抽首、中、尾各 1 帧，记入 `review.md`。

## 四、响度与混音基线

| 项 | 目标 |
|---|---|
| 成片综合响度 | -14 LUFS（±1） |
| 真峰值 | ≤ -1 dBTP |
| 采样率 | 48 kHz |
| 人声与 BGM 差 | BGM 比人声低 10–15 dB |
| 片头/片尾 | BGM 淡入淡出 ≥ 0.3 秒 |

导出后用剪映/达芬奇响度表或 ffmpeg loudnorm 核验，数值记入 `review.md`。自动门禁 `edit.loudness` 按 **-14±2 LUFS、峰值 ≤ -1 dBTP** 判定（比规范宽 1 LU，避免测量差异误杀）；落在门禁内但超出 ±1 的，审片记录里写明原因。

## 五、多角色对话

- 一人一 voice-id，对白分行生成，后期按镜拼接。
- 旁白单独一张声线卡，不与角色混用。
- 角色声线差异要可辨认（音色/语速至少一项明显不同）。
- 方言、口音、年龄感与人物设定一致，并在声线卡记录；审片时按声音一致性退回（如东北角色不能配出港腔）。

## 六、合规

- 只克隆本人或持有书面授权的声线。
- 平台音色须确认商用条款。
- 生成音频随成片按平台要求标注 AI 生成。
