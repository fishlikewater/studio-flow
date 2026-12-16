# 工具计划（计划即契约）

在 `brief` 工序就确定本集用什么工具，之后所有工序按计划执行，避免中途换工具导致风格和成本失控。规范细节（原则、能力矩阵、本机策略、调用模板）见 `studio/spec/toolchain-spec.md`；本文只讲计划命令与流程。

## 三条路线

| 路线 | 适用 | 工具 |
|---|---|---|
| `api` | 要真实感画面/人物 | 即梦、可灵、Vidu、海螺（第三方平台） |
| `local` | 断网、控成本、可控 | ComfyUI（SD1.5/SDXL）、Wan1.3B、CosyVoice、FFmpeg、Blender（3D 线） |
| `programmatic` | 不依赖生成模型，图形/文字/3D 动画 | Remotion、HyperFrames、Three.js、FFmpeg；出图可用 SVG/Canvas，口型用声波动画 |

> 全程序化组合示例：`image=programmatic:svg`、`video=programmatic:remotion`、`lipsync=programmatic:waveform`、`render=programmatic:remotion`，一条 API 都不用。
> 全 3D 组合示例：`3d=local:blender`、`render=local:ffmpeg`、`tts=local:voicebox`。

## 命令

```bash
./studio/run plan <ep>                                  # 看推荐与候选
./studio/run plan <ep> --auto                           # 一键用推荐并待确认
./studio/run plan <ep> --set image=api:jimeng --set video=api:kling --confirm
./studio/run plan <ep> --set video=programmatic:remotion --confirm   # 完全不用第三方
./studio/run plan <ep> --json                           # 结构化（给 Agent 用）
```

按管线需求，计划覆盖的能力不同：

| 管线 | 需要确认 |
|---|---|
| portrait | image、video、tts（voiceover）、render |
| drama | image、video、lipsync、tts（tts-lipsync）、render |
| talking | image、video、lipsync、tts（tts-lipsync）、render |
| graphic | tts、render |
| montage | tts、render |
| mv | image、video、music-gen、render |
| localize | tts、render |
| anime | 3d（Blender）、tts（tts-lipsync）、render |

- `tts` 与 `music-gen` 是**本地能力**，候选来自 `capabilities.json` 的 `auto_order`（Voicebox → CosyVoice2 → GPT-SoVITS → edge-tts；ACE-Step → MusicGen），选择时按探活结果推荐。
- 任意 OpenAI 兼容 TTS 作为通用兜底：`plan --set tts=api:openai-compatible`，再 `./studio/run tts --api openai --base-url <地址> --profile <voice>`；地址也可用 `STUDIO_FLOW_TTS_BASE_URL`。
- `audio_mode` 为 `native-av` / `source-audio` / `music` 时，不要求 `tts`（声音随画面、原素材或生成音乐）。
- 升级提示：当前版本起 `voiceover` / `tts-lipsync` 管线要求确认 `tts`；存量集若仍在 `brief` 阶段，需补选后重新 `--confirm`。

## 确认与变更

- `tool_plan.confirmed=false` 时 `brief` 门禁不放行（`brief.tool-plan`）。
- 更换工具后需要重新 `--confirm`，后续工序也会检查该状态。重复执行 `--auto` 只补缺项，已确认且选择相同的计划保留确认状态。
- `--confirm` 可与 `--json` 合用。确认前会核对所有必需能力，缺项时整次操作失败，原计划保留。分步选择时先用 `--set` 保存草案。
- 计划存 `episode.json.tool_plan`，与 `locks.toolchain`（实际调用记录）配合审计。

## 与工序门禁的关系

- `shots`：API 路线查生成调用台账；`programmatic` 路线查渲染台账（`capability=render`）。
- `edit`：仍验成片参数与音轨，与路线无关。
- `./studio/run spend`：API 按 credits 记账；本地/程序化记 0 credits，保留台账。

## 推荐依据

- `api` 候选来自 `studio/providers.json`（加权评分，可用 `./studio/run pick` 查看）。
- `local` 与 `programmatic` 候选来自清单，见 `studio/capabilities.json`。
- `tts` / `music-gen` 的候选与 `auto_order` 在 `studio/capabilities.json`；`pick <ep> --capability tts` 会先探活再写入 `locks.toolchain.tts`。
- 改推荐：更新 `providers.json` 的分数，或调整 `capabilities.json` 的 `auto_order` 与探活。
