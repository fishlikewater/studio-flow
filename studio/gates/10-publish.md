# 门禁 10 · 发布（publish）

**目标**：合规发布，物料齐全，数据可回填。
**交付物**：`episode.json.publish` 字段 + 封面文件

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `publish.fields` | `title` 非空、`topics` ≥2、`aigc=true`、`cover` 文件存在 |
| `publish.music` | `publish.music` 已记录来源 |
| `publish.footage-license` | 用到外部素材时，sources.csv 覆盖、许可白名单、hash 一致 |

## 人工签核

```bash
./studio/run attest <ep> publish.attest-platform --note "AIGC 标识已勾选并截图；合集已挂"
```

## 退出标准

- 发布界面勾选 AI 生成标识。
- 封面文字在安全区，标题 ≤12 字。
- 合集已选择；24h 后回填数据。

## 常见失败

- 忘勾 AIGC 标识 → 限流甚至处罚。
- 音乐来源不明 → 侵权下架。
- 发完不回填 → 下一条继续凭感觉。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `publish` | 人工发布 + 数据回填（无可靠开源方案） | gui | `episode.json.publish` / `metrics` |

抖音开放平台需企业资质，默认人工；发布后 24h 回填指标，供下一集复盘。
