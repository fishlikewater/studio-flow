---
name: studio-planning
description: 为 studio-flow 做选题与剧本：拆解对标、写钩子、控制单集信息量与时长、把台词镜头化。当用户在当前项目要求"定选题/写脚本/改台词/准备分镜"时使用；不用于已进入生成或剪辑阶段的任务。
---

# 策划：选题与剧本（brief / script）

## 输入输出

- 输入：用户想法、对标视频、事实资料
- 输出：`brief.md`、`script.md`（每段带 `[Sxx]`）

## 步骤

1. **拆对标**：找 3 条同赛道高播放，记录钩子、结构、时长、评论区痛点，写入 `brief.md` 的「差异点」。
2. **定来源**：原创、公版/授权小说或书面授权；来源写进 brief，不拿爆款换皮。
3. **搭骨架（短剧）**：时间地点、主角目标/弱点/能力、对手、触发事件、冲突升级、悬念/反转、集尾钩子；方法见 `studio/spec/drama-spec.md`。
4. **写钩子**：一句话，3 秒内可感知，含悬念或冲突；前 30 秒完成背景与冲突交代。
5. **定信息量**：单集只讲一个冲突；目标字数 ≈ 时长 × 3.2（40 秒约 130 字）。
6. **写台词**：口语短句，一句一镜，标 `[Sxx]`；空镜单独标注；方言/口音与设定一致。
7. **核事实**：非遗/历史/数据列出处，不确定不写。
8. **自检**：`./studio/run check <ep>`，然后补签核。

## 能力与工具

- 首选 `llm`（Ollama qwen2.5 或用户配置的模型），见 `studio/capabilities.json`。
- 调研需要联网时，把出处记进 `brief.md`「事实与出处」表。
- 调用前 `./studio/run env`；长文建议云端模型，7B 本地模型易丢结构。

## 门禁对应

| 工序 | 检查 | 签核 |
|---|---|---|
| brief | `brief.exists` `brief.sections` `brief.size` | `brief.attest-hook` |
| script | `script.exists` `script.duration` `script.shot-refs` | `script.attest-facts`（drama/talking 另加 `script.attest-dialogue`；localize 为 `script.attest-translation`） |

## 常见坑

- 贪多：35 秒塞三个概念，完播必崩。
- 书面腔：台词像报告，观众出戏。
- 不估字数：做完发现 90 秒，被迫砍镜。
- 镜号跳号或重复：`script.shot-refs` 会判 FAIL。
- 前 30 秒还在铺垫背景：钩子失效。
- 改编无授权：版权风险，平台判重复。
