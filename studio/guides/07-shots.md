# 第 7 步 · 生成（shots）创作引导

**这一步产出**：每镜 `prompt.md` + 参考图 + take 记录。**先音频，后画面。**

## 开始前

- 配音已定稿（tts-lipsync / voiceover）。
- 资产卡与分镜表就绪，已跑 `scaffold`。
- 每镜 `prompt.md` 写好后，**先给用户看镜头清单**（画面设计/提示词/时长），用户同意后执行：
  ```bash
  ./studio/run approve <ep> shots --note "用户于对话中确认"
  ```
  (`shots.approved` 会比对全部 prompt.md 的摘要；任何一镜改词后需重新确认。)
- 已跑 `./studio/run env` 确认 API 密钥或本地兜底可用。

## 操作步骤

1. **选供应商**：`./studio/run pick <ep> --capability image2video`，同集锁定一个模型；用分辨率/时长/出图数量控成本，不按镜头换模型。
2. **写提示词**：短剧按 `风格/光线/镜头/人物/动作/台词/环境音` 七段写（[prompt-spec](../spec/prompt-spec.md) 第九节）；简单管线用公式 `主体@ID + 动作表情 + 场景 + 景别运镜 + 光线风格`。视频句按初始关系→主体动作→道具/环境可见反应→结束状态写顺序，主体表演和镜头运动分开。把 `scaffold` 摘录的分镜节拍扩成完整动作，别只留“收回指尖”却没有手从哪里来、停在哪。每镜的 `## 风格` 必须原样携带同一段前缀。正文优先写要出现的画面；独立负向字段和 8K 等质量词的用法按 [prompt-spec](../spec/prompt-spec.md) 第五节，不统一往正文追加负面词。
3. **备齐参考图**：一图一行，编号、写用途和实际 `refs/` 文件；缺哪个元素先补图，不要让模型猜。多角色同框每个角色分别选大幅面部身份/全身参考，不用拼满小脸的九宫格；身份图与体型服装图分开。具体分工见 [visual-spec](../spec/visual-spec.md) 第二节。
4. **先试后出**：先低分辨率/5 秒试构图，通过后再出正片；一次少开版本，避免成倍计费。
5. **生成前检查**：`./studio/run precheck <ep>` 必须 PASS——检查模型与锁定一致、各镜风格前缀一致、参考图文件存在且逐行写明用途、资产卡存在及锚点与参考图就位、seed 已填。不 PASS 不出片，避免白花积分。它检查准备材料是否齐全，动作是否真的发生、身份是否稳定仍以试片和验收为准。
6. **生成**：图生视频只做微动；台词镜头用近景正脸。
7. **逐镜验收**：按 [drama-spec](../spec/drama-spec.md) 清单勾一致性/动作/物理/镜头/口型/风格/时长/接缝，结论写进 `prompt.md` 的 `## 验收`（`结论：通过` 或 `结论：未通过（原因）`）。drama 管线由 `shots.acceptance` 强制拦截。
8. **抽卡筛选**：每镜记 take 数与废片原因（崩脸/崩手/穿模/动作缺失/背景穿帮）；预期 1–2 次重抽属正常，预算按 2 次计。
9. **修复**：崩了的局部重绘或换脸；修不好换一镜，不带病使用。
10. **记账**：每次调用 `./studio/run spend <ep> --capability image2video --provider <id> --credits N`。
11. **抽检**：每镜抽一帧与定妆卡比对五官/发型/服化。

## 程序化路线（video=programmatic）

工具计划里视频选了 `programmatic` 时，不走生成模型，用代码出画面：

| 工具 | 适合 | 说明 |
|---|---|---|
| Remotion | 解说、图文、数据、文字动画 | React 组件排时间线，Node 渲染 |
| HyperFrames | 信息卡片、动态排版 | HTML/CSS 动画逐帧渲染 MP4 |
| Three.js | 3D 场景、视差、粒子 | headless 浏览器截帧 + FFmpeg 合成 |

产物仍放 `shots/Sxx/takes/`；台账记 `spend --capability render --provider remotion --credits 0`，`shots.calls` 会按渲染台账校验。整片统一渲染（如 Remotion 工程）时，在每镜 prompt.md 的"模型"节写明渲染工程路径（例：`render/tongqian/src/Final.tsx`），保证可复现。

### 程序化动效（必做）

每镜 `prompt.md` 必须有 `## 动效设计`，按 [motion-spec](../spec/motion-spec.md) 写清：

- 运镜（推/拉/摇/移/俯仰/手持/固定 + 幅度）
- 分层视差（前景/中景/背景各漂多少）
- 元素动效（描线生长/入场/强调/循环微动）
- 动效字幕（逐词弹出/关键词强调/数字滚动）
- 转场（与上一镜怎么接）
- 节奏（本镜运动节点）

`shots.motion` 会检查每镜覆盖 ≥3 项，且全片运动语言 ≥3 类。避免"一句一镜、线稿画完就停"的静态感：至少同时有氛围层（纸纹/颗粒）与机位或主体层在动。

可复用组件在 `studio/render-kit/`：`MotionCamera`（推拉摇移）、`Parallax`（分层视差）、`KineticCaption`（逐词字幕）、`SceneTransition`（划屏/墨滴/水波/遮罩/翻页/冲刷）、`Ambient`（纸纹+粒子）。把它拷进 `render/<ep>/src/` 组合使用，动效参数写死在源码里，不用随机值。

## 合格示例（prompt）

```
@char-ronghua 低头捻一枚绒花，指尖轻捻，眼神柔和；
江南庭院午后，青瓦白墙；中近景，镜头缓慢推近；
暖色侧光，浅景深，国风工笔写实质感
```

## 常见错误

- 大动作/快推拉 → 形变鬼脸。
- 不记 take → 命中率无法复盘。
- 悄悄换模型 → 全片风格割裂。
- 崩脸硬用 → 一条片毁掉质感。
- 缺参考图直接生成 → 模型自由发挥，人物/道具必漂。
- 九宫格里塞满小脸，却指望模型同时记住五官、服化和配饰 → 像素和注意力都被摊薄；身份图一张只回答一个问题。
- 每镜正文都机械追加“不要多余手指、8K” → 质量词不是分辨率参数，负向词也未必抑制目标概念；先锁定目标观感，再按模型实测。
- 只写“镜头持续推进”不写人物动作 → 模型容易只动背景或只让人走远；把主体位移和机位移动分开。
- 便宜模型连抽 3 次仍崩 → 总成本反而更高，及时换模型。
- 验收只写"看起来还行" → 没有逐项结论，等于没验。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `shots.dirs` `shots.prompt-md` `shots.takes` `shots.refs` `shots.approved` | `shots.attest-consistency` | 每镜像同一个人吗？ |
| drama：`shots.precheck`（生成前）`shots.acceptance`（生成后） | drama/talking：`shots.attest-lipsync`；graphic：`shots.attest-visual` | 台词镜口型自然吗？ |
| native-av：`shots.audio-brief` | | 废片原因记了吗？ |
| `shots.calls`（调用台账） | | |

## 过关后

`./studio/run advance <ep>` → 进入剪辑。
