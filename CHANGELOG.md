# 更新日志

## 0.0.1

- 配音接入 Voicebox（开源本地语音工作室）：`capabilities.json` 的 `tts` 增加 `auto_order`（voicebox → cosyvoice2 → gpt-sovits → edge-tts）与条目级探活（HTTP `/health` + 本地命令），与 CosyVoice2 并列首选、按可用性自动选。
- 新增 `run tts <ep>`：按 `audio.csv` 逐句调用 Voicebox REST，落地 48kHz wav、ffprobe 回填 `dur_s`、写调用台账与 `locks.tts`/`locks.toolchain.tts`；服务不可达或声线缺 `profile_id` 时明确失败，不假装成功。
- 工具选择统一入口：`plan`/`pick` 覆盖 `tts` 与 `music-gen`（本地候选来自 capabilities 并探活）；计划所需能力按管线与 `audio_mode` 动态决定（native-av/source-audio/music 不要求 tts）。存量集若仍在 `brief` 阶段，需补选 `tts` 并重新确认。
- 声线卡机器可读：卡末 JSON 参数块（tool/profile_id/engine/model/language/seed）；新增 `audio.voice-lock` 校验同集工具唯一、与锁定一致、`profile_id` 与授权说明齐全。
- 新增 `run voice <ep>`（assets 工序）：从参考样本一键完成清洗（可选 demucs 分离/RNNoise/ffmpeg 降噪）、`/transcribe` 取逐字稿、建 Voicebox profile、上传样本并写声线卡；样本 3–30s（建议 5–15s）、噪声底 > -42 dB 直接拦，避免 BGM 被克隆成杂音。
- 新增门禁 `audio.voice-sample`（样本存在/时长/背景声）；`audio.text-hash` 校验 `audio.csv` 文本与已生成音频一致。
- `run tts` 文本变更自动失效：按 sha256 记录每段文本，改词后重跑自动 `[REGEN]`，不再因文件存在而跳过旧音频。
- Voicebox 异步契约修复：按 `/generate/{id}/status`（SSE）与 `/audio/{id}` 取音频，不再依赖不稳定的 `/history`，避免单句 180s 长等待。
- 门禁修复：`run mock` 在 audio 工序生成 `.mock.wav`，`audio.files` 将其视为演练占位（SKIP），不再与空壳拦截冲突；`audio.durations` 容差统一为 ±20%；`edit.loudness` 对齐规范（-14±2 LUFS、峰值 ≤ -1 dBTP）；修复 `shots.dirs` 重复输出。
- 旧集迁移：`episode.json` 增加 `schema: 2`；新增 `run migrate <ep>` 补齐旧字段（不覆盖已有），三个示例集与 `audio.csv` 已同步（wav、native-av 空 file 列）。
- 文档一致性：补齐 `pipelines/README.md` 的 `graphic`；`audio-spec`/`toolchain-spec`/`tool-plan`/gates/guides/skills/README/AGENTS 同步 TTS 工具与锁定规则。
- 跨机器通用：`studio/run` / `run.cmd` 与 npm 启动器统一做 Python 解释器发现（`STUDIO_FLOW_PYTHON` → `python3` → `python` → `py -3`）；capabilities 探活支持 `{python}` 占位并由执行器替换为当前解释器。
- 工具地址去硬编码：Voicebox 的 `base_url` 移入 capabilities 条目，优先级为 `--base-url` → 环境变量 → 注册表 → 内置默认；引擎/模型枚举从运行中的 `/openapi.json` 动态读取，失败时回退并交由服务端校验。
- 通用 TTS 协议：`run tts` 新增 OpenAI 兼容 `/v1/audio/speech` 路径（`--api openai`，`provider=openai-compatible`），任何兼容本地/云端服务可接入。
- 测试：新增 HTTP 探活、tts 计划、mock 闭环、声线卡解析与锁定、Voicebox 异步桩服务端到端、OpenAI 兼容端到端、服务不可达、旧集迁移、文本变更重生成、旧音频 hash 收养、`run voice` 建档写卡、样本背景声门禁等用例（共 31 项）。

### 初始功能

- 外部素材：`stock-video`/`stock-image` 能力与 `run fetch`（Pexels/Pixabay/Openverse；OpenMontage 可作检索入口），候选确认后下载并自动写 `footage/sources.csv`（来源/作者/许可/hash，credits 0）；门禁新增 `assets.footage-sources`、`assets.footage-license`、`publish.footage-license`，外规见 `materials-spec`。
- 动效系统：`motion-spec`（五层运动、机位语法、转场库、动效字幕、节奏与验收）、`render-kit` 组件（MotionCamera/Parallax/KineticCaption/SceneTransition/Ambient）；分镜表新增 `fx`/`transition` 列，门禁新增 `board.motion` 与 `shots.motion`，拦"整片一种运镜、字幕整段静态"。
- `approve` 不再阻塞等待确认码（PTY 下也不卡住）：对话确认后直接落盘锁定摘要，可选 `--terminal` 标记本人终端确认。
- 新增 `graphic` 图形化口播管线（brief → script → assets → audio → shots → edit → review → publish）。
- 人机分工：`brief` / `script` / `shots` 三处方案必须先经用户确认，`approve` 记录确认落盘并锁定内容摘要（SHA-256），内容或输出规格改动即失效。
- 输出规格成为一等公民：`new --size 1080x1920 --fps 30`、`output <ep> --size --fps`，`brief.output` 与 `edit` 门禁校验分辨率/帧率/时长。
- 门禁加固：剧本时长下限、配音文件有效性（空壳拦截）与实测时长偏差、剪辑响度（LUFS/TP）、发布导出文件校验。
- 多宿主插件安装器：`init` / `install` 支持 codex / zcode / kimi-code / opencode / qoder / claude-code / cursor / generic，按宿主只投放使用中的文件，`.studio-flow/install.json` 记录安装，`--prune` 清理旧宿主文件。
- npm 包 `studio-flow`：`bin/studio-flow.js` 启动器、`pack:check` 打包内容校验、`release:check` 发布门禁。
- GitHub Actions：`ci.yml`（Ubuntu + Windows，3.10；Node 20/24 兼容）与 `publish.yml`（tag 触发、来源校验、npm Trusted Publishing、自动 GitHub Release）。
