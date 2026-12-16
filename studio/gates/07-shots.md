# 门禁 07 · 生成（shots）

**目标**：逐镜产出可用画面，每镜可追溯。
**交付物**：`shots/Sxx/`（`prompt.md` + `refs/` + `takes/`）
**适用管线**：portrait、drama、talking、graphic、mv

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `shots.dirs` | 分镜每个 `shot_id` 有对应目录 |
| `shots.prompt-md` | 每镜 prompt.md 含"模型/参考/take/抽检" |
| `shots.takes` | 每镜有 take 文件或已填 take 结果 |
| `shots.refs` | prompt.md 引用的参考图文件存在 |
| `shots.motion` | 【程序化】每镜 prompt 含"## 动效设计"，覆盖运镜/视差/动效字幕/转场/节奏中 ≥3 项；全片运动语言 ≥3 类 |
| `shots.audio-brief` | 【native-av】每镜 prompt 含"声音"简报（音色/台词/语言） |
| `shots.approved` | owner 已确认全部镜头方案；任一 prompt.md 改动后自动失效 |
| `shots.precheck` | 【drama 专属】生成前：模型与锁定一致、各镜风格前缀一致、参考图文件存在且逐图一行写明用途、资产卡存在及锚点与参考图就位、seed 已填（`./studio/run precheck`）。不判断提示词因果写法和参考图视觉质量 |
| `shots.acceptance` | 【drama 专属】每镜 prompt.md 含 `## 验收` 且 `结论：通过` |

## 人工签核

| 管线 | 签核 ID | 要求 |
|---|---|---|
| 全部 | `shots.attest-consistency` | 抽帧与定妆卡比对，崩脸崩手已换/已修 |
| drama、talking | `shots.attest-lipsync` | 台词镜头口型自然、景别合规 |
| graphic | `shots.attest-visual` | 图形/字幕/波形版式符合已确认方案与安全区 |

## 退出标准

- 先音频后画面：台词音频已定稿。
- prompt 引用 `@资产ID`，运镜只微动，单镜 ≤6 秒。
- 每镜记录 take 数与废片原因（复盘命中率用）。
- 生成前 `./studio/run precheck <ep>` PASS；不 PASS 不出片。
- 参考图一图一行编号并写明用途；缺元素先补图。身份图、全身、场景等按问题分工，不拿小脸拼贴当身份参考。
- 提示词按可见因果顺序写主体动作与结果，镜头运动另写；质量词和负向字段按模型能力使用，分辨率由参数控制。
- 每镜验收 8 项（一致性/动作/物理/镜头/口型/风格/时长/接缝）通过，drama 由 `shots.acceptance` 强制。

## 常见失败

- 不存 prompt → 无法复现、无法排查漂移。
- 崩脸硬用 → 一条片一个崩镜头就毁掉质感。
- 悄悄换模型版本 → 全片风格割裂。

## 生成工具（API 优先）

| 能力 | 首选 | 备选 | 产物 |
|---|---|---|---|
| `image2video` | 即梦 Seedance（API） | 可灵、Vidu、海螺；本地 Wan1.3B 兜底 | `takes/*.mp4` |
| `lipsync` | 即梦/可灵对口型（API） | MuseTalk、LatentSync、Wav2Lip（本地） | 口型成品 |
| `depth`（可选） | 本地 Depth Anything V2 | - | 2.5D 视差 |

- 每镜生成前 `pick` 锁定供应商，同一集不换
- 每次调用 `spend` 记账；`shots.calls` 会验调用台账
- 6GB 本地只做 480p 兜底；Wan14B/Flux 走云 GPU
