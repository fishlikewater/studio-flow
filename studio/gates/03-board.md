# 门禁 03 · 分镜（board）

**目标**：把台词拆成可生成的镜头清单。
**交付物**：`storyboard.csv`
**适用管线**：portrait、drama、mv（talking/montage/localize 无此工序）

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `board.csv-exists` | `storyboard.csv` 存在 |
| `board.header` | 含必需列 `shot_id,dur_s,character,scene,prop,shot_type,camera,motion,fx,transition,line,audio_ref,ref_images`；`angle,lens,composition,lighting,pov` 为可选列，填了由 `board.language` 检查；新模板另含 `start_s,action` |
| `board.shot-duration` | 每镜 1–6 秒 |
| `board.motion` | 每镜 `motion`/`fx` 非空、非首镜 `transition` 非空；固定机位 ≤25%；同机位同动效不连用 3 镜；≥5 镜至少 2 种转场 |
| `board.action` | 表头启用 `action` 后每镜必填主体动作（旧表缺列 SKIP）；人工审稿判断动作与结果是否可见 |
| `board.timeline` | 表头启用 `start_s` 后起始点非负且顺序衔接，无未说明的间断/提前结束；相邻行 `notes` 可说明有意留白或跨镜覆盖；有交叠时须为混合转场并在当前行 `notes` 说明（旧表缺列 SKIP） |
| `board.language` | 启用 `angle`/`lens`/`composition`/`lighting`/`pov` 列时：各列逐镜非空；≥4 镜景别 ≥3 种；≥3 镜机位角度 ≥2 种；不得连续 3 镜同景别（旧表无这些列则 SKIP） |
| `board.duration-match` | 累计时长与剧本估算差 ≤30% |
| `board.lipsync-framing` | 【drama 专属】有台词的镜头不得用远景/全景 |

## 人工签核

```bash
./studio/run attest <ep> board.attest-boards --note "构图/景别/角度/光位与信息节奏逐镜审阅"
```

## 退出标准

- 每镜能回答：谁、在哪、拿什么、什么景别、什么角度、什么光、怎么动、怎么接。
- 镜头语言六字段按 [shot-language-spec](../spec/shot-language-spec.md) 填写，景别/角度/构图有变化。
- 动效按 [motion-spec](../spec/motion-spec.md)：机位有变化、转场有语言、字幕不整段静态。
- 引用资产 ID，不重新描述外貌。
- 台词镜头近景正脸（由 `board.lipsync-framing` 自动兜底）。
- 对话戏有正反打/过肩覆盖，遵守 180° 轴线；景别有递进（见 [drama-spec](../spec/drama-spec.md)）。

## 常见失败

- 单镜写 8–10 秒，模型必崩。
- 新人物/新场景不建卡直接写描述 → 一致性失控。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `llm` | Ollama / 配置模型，要求结构化 CSV 输出 | cli/http | `storyboard.csv` |

分镜表必须落到 CSV 字段，不接受自由文本；调用后写 `locks.toolchain`。
