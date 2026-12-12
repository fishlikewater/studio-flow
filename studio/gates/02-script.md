# 门禁 02 · 剧本（script）

**目标**：台词/旁白定稿——它是配音和分镜的共同输入。
**交付物**：`script.md`（每段带 `[Sxx]` 镜号）

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `script.exists` | `script.md` 存在 |
| `script.duration` | 3.2 字/秒估算，须在目标 75%–125% 区间 |
| `script.shot-refs` | 每个台词段带 `[Sxx]`，镜号递增不重复 |
| `script.approved` | owner 已确认台词；script.md 改动后自动失效 |

## 人工签核

| 管线 | 签核 ID | 要求 |
|---|---|---|
| 全部 | `script.attest-facts` | 非遗/历史/数据按官方来源核对 |
| drama、talking、graphic | `script.attest-dialogue` | 台词口语化、语气与角色匹配 |
| localize | `script.attest-translation` | 译文准确、术语统一 |

```bash
./studio/run attest <ep> script.attest-facts --note "传承人/年代按省级名录核对"
```

## 退出标准

- 前 3 秒有钩子句；前 30 秒完成背景与冲突交代。
- 单集只讲一个冲突；连载剧有集尾钩子。
- 改编有授权/公版来源，不拿爆款换皮。
- 事实可溯源；台词口语化，不像书面报告。
- 方言/口音与人物设定一致。

## 常见失败

- 不估时长，做完发现 90 秒被迫砍镜。
- 史实未核验，发布后被评论区纠正。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `llm` | Ollama qwen2.5 / 配置模型 | cli/http | `script.md` |
| `asr`（可选） | faster-whisper（拆解对标口播） | cli | 参考文本 |

调用后把实际工具与版本写进 `episode.json.locks.toolchain`。
