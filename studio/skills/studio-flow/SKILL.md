---
name: studio-flow
description: 按 studio-flow 管线制作或推进 AI 短视频/短剧单集。当用户在当前项目要求"做第 N 集/继续某集/检查某集能不能发/换一种管线"时使用；不用于纯问答。
---

# studio-flow 协作技能

## 进入前必读

1. 仓库根 `AGENTS.md`（制片守则）
2. `studio/spec/index.md` 及当前工序对应 spec
3. 目标集的 `episode.json`（含管线快照与当前工序）

## 管线选择

| 用户描述 | 管线 |
|---|---|
| 国风人物、非遗女神、AI 美人 | `portrait` |
| 连载剧情、对白、多角色 | `drama` |
| 单人口播、知识、带货、虚拟主播 | `talking` |
| 图形动画、数据科普、冷知识讲解（无真人） | `graphic` |
| 解说混剪、老照片、开放素材 | `montage` |
| 歌曲 MV、卡点 | `mv` |
| 翻译配音、多语种 | `localize` |
| 3D 动漫、Blender、建模/绑定/动画 | `anime` |

不确定时读 `studio/pipelines/<id>.json` 的 description，或问用户。

## 专项技能（按工序组）

| 场景 | 技能 |
|---|---|
| 选题、剧本、台词 | `studio-planning` |
| 分镜、角色/场景/道具卡、提示词 | `studio-visual` |
| 声音模式、配音、口型、生成与多 take 筛选 | `studio-voice-shots` |
| 3D 建模/绑定/布局/动画/灯光/渲染 | `studio-3d` |

## 推进方式

```bash
./studio/run status
./studio/run pipelines                    # 全部管线与工序（--json 给程序用）
./studio/run next <episode-dir>
./studio/run guide <episode-dir>        # 当前工序的创作引导（步骤/示例/坑）
./studio/run check <episode-dir>
./studio/run precheck <episode-dir>     # 生成前一致性检查（drama：模型/风格/参考/锚点）
./studio/run attest <episode-dir> <ID> --note "依据"          # AI 用 --by ai（默认）
./studio/run approve <episode-dir> brief|script|shots         # 用户确认后由 AI 执行
./studio/run tts <episode-dir>                                # 按 audio.csv 逐句合成（Voicebox）
./studio/run voice <episode-dir> --id voice-x --sample ref.wav --authorization "本人"  # 建声线卡
./studio/run advance <episode-dir>
./studio/run return <episode-dir> edit --note "审片问题与返修效果"
./studio/run scaffold <episode-dir>
./studio/run migrate <episode-dir>                            # 旧集补 schema
```

进入每道工序先读 `guide`，按引导创作；`next` 会显示本步产出与三步要点。

## 用户确认点（AI 不得自行决定）

| 确认项 | 时机 | 命令 |
|---|---|---|
| 创作方案（风格/场景/声音/结构/时长/**输出规格：分辨率/比例/帧率**） | brief.md 定稿后 | `approve <ep> brief` |
| 台词 | script.md 定稿后 | `approve <ep> script` |
| 镜头清单 | prompt.md 全部写好后、生成前；`anime` 管线在 `layout` 工序（构图预演与机位定稿后、开动画前） | `approve <ep> shots` |

- 流程：AI 原样呈现方案 → 用户明确确认（对话回复即可）→ AI 执行 `approve <ep> <section> --note "用户于对话中确认"` 落盘。
- 用户未确认前不得执行 approve、不得以 owner 名义签核。
- 请用户确认前，有风格类选择时给 2–3 个选项让用户决定。
- 确认后产物改动即失效，需重新确认（`anime` 的 `<!-- 布局锁定 -->` 之后内容除外）。

## 工序允许的文件

| 工序 | 只许动 |
|---|---|
| brief | brief.md |
| script | script.md |
| board | storyboard.csv、shots/ 骨架 |
| assets | assets/ 资产卡，或 footage/ |
| audio | audio.csv、audio/ |
| music | music/、audio/ |
| model | assets/models/、资产卡「3D 建模」节 |
| rig | 资产卡「绑定」节、绑定测试图 |
| layout | shots/Sxx/prompt.md「布局」节、shots/Sxx/refs/ |
| animate | shots/Sxx/prompt.md「动画」节、shots/Sxx/takes/*-anim.* |
| light | shots/Sxx/prompt.md「灯光」节、shots/Sxx/refs/ |
| render | shots/Sxx/prompt.md「渲染」节、shots/Sxx/takes/Sxx-final.mp4 |
| shots | shots/Sxx/ |
| edit | edit/、export/ |
| review | review.md |
| publish | episode.json.publish、封面 |

## 红线

- 禁止手改 `episode.json.status`、`approvals` 或删签核记录。
- 禁止在用户未确认时执行 approve 或以 owner 名义签核；确认记录必须写明依据（`--note`）。
- 禁止调换"先声音后画面"；声音来源以 `episode.json.audio_mode` 为准，同一集不混用。
- 禁止交付"整片静态"的成片：分镜 `motion`/`fx`/`transition` 与程序化 prompt 的"## 动效设计"必须过 `board.motion`/`shots.motion`；镜头语言列须过 `board.language`；节奏按 `studio/spec/motion-spec.md`。
- 禁止把"平台生成成功"说成"门禁通过"。
- 审片失败使用 `return <ep> edit --note ...` 回到剪辑；必须重新导出并更新审片报告，旧 PASS 不能复用。
- drama 生成前必须 `./studio/run precheck` PASS，生成后每镜 `## 验收` 写 `结论：通过` 才能推进。
- `anime` 管线遵守 `studio/spec/anime-spec.md`：布局未确认不得开动画；3D 成片不得用 AI 生成镜头替代；渲染缓存不入库。
