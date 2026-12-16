# 门禁 01 · 选题（brief）

**目标**：把"想做什么"变成可验证的一页纸。所有管线的第一道工序。
**交付物**：`brief.md`

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `brief.exists` | `brief.md` 存在 |
| `brief.sections` | `## 钩子`、`## 目标`、`## 差异点` 有实质草稿；视觉风格、场景与画面、声音方案、叙事结构、输出规格五项均已填写；模板示例和占位不算内容 |
| `brief.size` | 正文 100–1000 字，模板括号说明不计入 |
| `brief.tool-plan` | 本集工具计划已确认 |
| `brief.output` | 输出规格齐全合法（分辨率/比例/帧率，`./studio/run output` 可调） |
| `brief.creative-confirmed` | 用户已确认创作方案（含输出规格），由 AI 在确认后 `approve` 落盘；brief.md 或规格改动后自动失效 |

## 工具计划（按创作类型选工具）

```bash
./studio/run plan <ep>                              # 看推荐（出图/出视频/渲染）
./studio/run plan <ep> --auto                       # 按推荐一键选
./studio/run plan <ep> --set image=api:jimeng --set video=api:kling --confirm
./studio/run plan <ep> --set video=programmatic:remotion --confirm   # 不用第三方
```

确认后写入 `episode.json.tool_plan`，后续工序按计划执行；改计划需重新确认。

## 人工签核

```bash
./studio/run attest <ep> brief.attest-hook --note "钩子：3 秒内给出悬念，已自评"
```

## 用户确认（owner）

方案必须先原样呈现给用户并取得明确同意（对话中确认即可），再由 AI 执行：

```bash
./studio/run approve <ep> brief --note "用户于对话中确认"
```

摘要锁定 brief.md 与输出规格；任何改动后自动失效，需重新确认。用户未确认前 AI 不得执行 approve。

## 退出标准

- 钩子 3 秒内可感知。
- 至少三种有实质差异的创作方向已向 owner 对照，钩子、目标受众、信息落点、差异点和预算风险齐备。
- 主案的五项创作方案和成功标准可指导剧本、镜头与声音设计。
- 与系列已有集不重复。

## 常见失败

- 只有"拍个非遗美女"，没有钩子和差异点 → 必重复、必平庸。
- 没定目标时长，配音和分镜全部失控。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `llm` | Ollama + qwen2.5 或已配置模型 | cli/http | `brief.md` |
| 联网调研 | LLM 联网检索 | - | 事实出处写入 `brief.md` |

调用后把实际工具与版本写进 `episode.json.locks.toolchain`。
