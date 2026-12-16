# 门禁 09 · 审片（review）

**目标**：以"第一次看的人"为准，判断能不能发。
**交付物**：`review.md`（结论：pass / fail）

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `review.cold-start` | 至少 3 个独立观众各有实际复述和卡点/未卡说明；仅有 A/B/C 占位不通过 |
| `review.current` | 首次审片无需返修；经过 `return` 后必须改出新导出，并修改 `review.md` 形成新审片记录 |
| `review.pass` | `review.md` 有独立结论行 `结论：pass` 且没有独立 `结论：fail` 行；返修后对应新导出和新审片记录 |

## 人工签核

```bash
./studio/run attest <ep> review.attest-cold-start --note "3 位无背景观众能复述核心信息"
```

审片 fail 后使用 `./studio/run return <ep> edit --note "<问题和期望效果>"`。该命令只允许 `review → edit`，保存旧报告与导出标记，清除旧冷启动签核；重新导出和更新报告后 `review.current` 才通过。

## 退出标准

- 至少 3 位无背景观众各有实际复述；任何一人说不清核心内容，须先记录并修正，不能只写“测试通过”。
- 一致性复检无崩坏镜头。
- 节奏检查：无 3 秒以上完全静止（金句定格除外）、无同一转场连用 3 次、无连续 3 镜同机位同方向；抽 3 帧相邻差异肉眼可见（按 [motion-spec](../spec/motion-spec.md)）。

## 常见失败

- 自己看觉得没问题 → 找外人看往往"看不懂"。
- 发现问题只记不改。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `qc` | ffprobe / ffmpeg loudnorm / 黑帧检测 | cli | 数值写入 `review.md` |

自动查参数与音轨，人为查“人话是否讲清”；两端结论都要落到 `review.md`。
