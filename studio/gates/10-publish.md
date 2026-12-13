# 门禁 10 · 发布（publish）

**目标**：物料齐全，数据可回填。
**交付物**：`episode.json.publish` 字段 + 封面文件

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `publish.fields` | `title` 非空、`topics` ≥2、`cover` 文件存在 |

## 人工确认

- 封面文字在安全区，标题 ≤12 字。
- 合集已选择/新建。
- 发布后 24h 回填 `views_24h`、`retention_3s`、`retention_5s`、`like_rate`。

## 常见失败

- 发完不回填 → 下一条继续凭感觉。
- 封面字太小或压到平台按钮 → 手机上读不出来。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `publish` | 人工发布 + 数据回填（无可靠开源方案） | gui | `episode.json.publish` / `metrics` |

抖音开放平台需企业资质，默认人工；发布后 24h 回填指标，供下一集复盘。
