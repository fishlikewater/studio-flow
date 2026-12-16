---
name: studio-visual
description: 为 studio-flow 做分镜与视觉资产：排镜头表、建人物/场景/道具/风格卡、写结构化提示词、锁定一致性。当用户要求"排分镜/定角色/写生图提示词/角色老是漂"时使用；不用于配音或剪辑。
---

# 视觉：分镜与资产（board / assets）

## 输入输出

- 输入：`script.md`、系列 `bible.md`
- 输出：`storyboard.csv`、`assets/{characters,scenes,props}/*.md`、`refs/` 图

## 步骤

1. **排调度（短剧）**：谁在哪、面向谁、做什么、从哪进出画；对话戏全景定关系 → 过肩正反打 → 单人特写，遵守 180° 轴线。规则见 `studio/spec/drama-spec.md`。
2. **排镜**：一句台词一镜或拆分，单镜 1–6 秒；写清景别、机位角度、焦段、构图、光位、运镜、动作、资产 ID（字段含义见 `studio/spec/shot-language-spec.md`）。主体动作与结果写入 `action`，起始点 `start_s` 顺排；有意留白或叠化交叠写入 `notes`，不留下无说明的时间缝隙。
3. **建卡**：
   - 人物：面部身份近景、全身与必要的侧面 45° 参考图 + 服化文字（颜色/材质/纹样）；身份图单人单脸、占幅充分、背景干净，全身讲比例与轮廓，不把多张脸拼成九宫格；短剧加四锚点、表情表、服化拆解
   - 场景：空镜基准图 + 元素清单（结构/陈设/光源/天气）
   - 道具：特写 + 材质细节
   - 风格：`style-*` 卡（画幅/镜头/胶片/光线/景深/调色）
4. **生图**：用 `image-gen` 能力（ComfyUI HTTP API），风格前缀来自 Bible/风格卡；可从参考图反推提示词。
5. **锁一致性**：参考图与首帧同机位同光位；抽帧与定妆卡比对。
6. **补骨架**：`./studio/run scaffold <ep>` 建镜头目录与 prompt.md，并摘录分镜的时长、主体动作、机位、运镜、动效和转场；已有稿不覆盖。
7. **自检**：`./studio/run check <ep>`，签核。

## 能力与工具

- `image-gen`：ComfyUI + SD1.5/SDXL（6GB 上 SD1.5 稳定）。
- `depth`（可选）：Depth Anything V2，做 2.5D 视差替代视频模型。
- 调用前 `./studio/run env`；实际模型/参数写 `episode.json.locks`。

## 提示词

- 结构化公式与微动白名单见 `studio/spec/prompt-spec.md`；短剧按七段长提示写（第九节）。
- 视频写“初始关系→动作→可见反应→结束画面”，主体表演与摄影机运动分开；复杂动作分拍，不堆无关质量词。
- 有参考图时主体写 `@char-xxx`，不重新描述外貌；一图一行，按"图1/图2"编号并写具体用途。
- 正文优先写希望出现的画面；只有锁定接口支持独立负向字段时使用 `negative_prompt`。目标分辨率/帧率走输出与调用参数，不靠正文堆 8K 或“不要多余手指”。见 `prompt-spec` 第五节。
- 台词镜头近景正脸（drama 由 `board.lipsync-framing` 自动检查）。
- 每镜图生视频后按 `drama-spec` 验收 8 项，结论写进 prompt.md `## 验收`；drama 由 `shots.acceptance` 拦截。
- 出片前先跑 `./studio/run precheck <ep>`：模型与锁定一致、各镜风格前缀一致、参考图文件存在且逐行写用途、资产卡存在及锚点与参考图就位、seed 齐全。

## 门禁对应

| 工序 | 检查 | 签核 |
|---|---|---|
| board | `board.csv-exists` `board.header` `board.shot-duration` `board.motion` `board.action` `board.timeline` `board.language` `board.duration-match`（drama 加 `board.lipsync-framing`） | `board.attest-boards` |
| assets | `assets.cards` `assets.refs`（montage 为 `assets.footage-dir`） | `assets.attest-consistency` |

## 动效

- 排分镜时按 `studio/spec/motion-spec.md`：`motion` 写机位与幅度，`fx` 写氛围/视差/主体/字幕动效，`transition` 写与上一镜的衔接。
- 机位要有变化（固定 ≤25%），≥5 镜至少 2 种转场；程序化渲染复用 `studio/render-kit/`。
- `board.motion` / `shots.motion` 会拦"全片一种运镜、字幕整段静态"的稿子。

## 外部素材

- 用 `./studio/run fetch` 检索（Pexels/Pixabay/Openverse），候选先给用户确认，`--pick` 后才下载到 `footage/`。
- b-roll 占比：≤1/3 镜头、同一素材 ≤3 镜；风格与本集统一。
- 手工放入的素材直接放 `footage/`，分镜/剪辑引用相对路径。

## 常见坑

- 单镜写 8–10 秒，模型必崩。
- 远景拍台词，口型没法看。
- 资产卡只有图没有文字描述，跨镜头照样漂。
- 换参考图不升版本，返工无法追溯。
