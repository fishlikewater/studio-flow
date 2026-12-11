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

1. **选供应商**：`./studio/run pick <ep> --capability image2video`，同集不换。
2. **写提示词**：按公式 `主体@ID + 动作表情 + 场景 + 景别运镜 + 光线风格`；风格前缀来自 bible。
3. **生成**：图生视频只做微动；台词镜头用近景正脸。
4. **抽卡筛选**：每镜记 take 数与废片原因（崩脸/崩手/背景穿帮）。
5. **修复**：崩了的局部重绘；修不好换一镜，不带病使用。
6. **记账**：每次调用 `./studio/run spend <ep> --capability image2video --provider <id> --credits N`。
7. **抽检**：每镜抽一帧与定妆卡比对五官/发型/服化。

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

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `shots.dirs` `shots.prompt-md` `shots.takes` `shots.refs` `shots.approved` | `shots.attest-consistency` | 每镜像同一个人吗？ |
| native-av：`shots.audio-brief` | drama/talking：`shots.attest-lipsync`；graphic：`shots.attest-visual` | 台词镜口型自然吗？ |
| `shots.calls`（调用台账） | | 废片原因记了吗？ |

## 过关后

`./studio/run advance <ep>` → 进入剪辑。
