# 门禁 09 · 审片（review）

**目标**：以"第一次看的人"为准，判断能不能发。
**交付物**：`review.md`（结论：pass / fail）

## 自动检查（`./studio/run check`）

| ID | 判据 |
|---|---|
| `review.pass` | `review.md` 含 `结论：pass`，且没有 `结论：fail` |

## 人工签核

```bash
./studio/run attest <ep> review.attest-cold-start --note "3 位无背景观众能复述核心信息"
```

## 退出标准

- 冷启动测试通过。
- 一致性复检无崩坏镜头。
- 节奏检查：无 3 秒以上完全静止（金句定格除外）、无同一转场连用 3 次、无连续 3 镜同机位同方向；抽 3 帧相邻差异肉眼可见（按 [motion-spec](../spec/motion-spec.md)）。
- 合规四项（AIGC/音乐/事实/授权）无遗漏。

## 常见失败

- 自己看觉得没问题 → 找外人看往往"看不懂"。
- 发现问题只记不改。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `qc` | ffprobe / ffmpeg loudnorm / 黑帧检测 | cli | 数值写入 `review.md` |

自动查参数与音轨，人为查“人话是否讲清”；两端结论都要落到 `review.md`。
