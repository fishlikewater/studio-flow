---
name: studio-visual
description: 为 studio-flow 做分镜与视觉资产：排镜头表、建人物/场景/道具卡、写结构化提示词、锁定一致性。当用户要求"排分镜/定角色/写生图提示词/角色老是漂"时使用；不用于配音或剪辑。
---

# 视觉：分镜与资产（board / assets）

## 输入输出

- 输入：`script.md`、系列 `bible.md`
- 输出：`storyboard.csv`、`assets/{characters,scenes,props}/*.md`、`refs/` 图

## 步骤

1. **排镜**：一句台词一镜或拆分，单镜 1–6 秒；写清景别、运镜、动作、资产 ID。
2. **建卡**：
   - 人物：正/侧/45° 参考图 + 服化文字（颜色/材质/纹样）
   - 场景：空镜基准图 + 元素清单（结构/陈设/光源/天气）
   - 道具：特写 + 材质细节
3. **生图**：用 `image-gen` 能力（ComfyUI HTTP API），风格前缀来自 Bible。
4. **锁一致性**：参考图与首帧同机位同光位；抽帧与定妆卡比对。
5. **补骨架**：`./studio/run scaffold <ep>` 建镜头目录与 prompt.md。
6. **自检**：`./studio/run check <ep>`，签核。

## 能力与工具

- `image-gen`：ComfyUI + SD1.5/SDXL（6GB 上 SD1.5 稳定）。
- `depth`（可选）：Depth Anything V2，做 2.5D 视差替代视频模型。
- 调用前 `./studio/run env`；实际模型/参数写 `episode.json.locks`。

## 提示词

- 结构化公式与微动白名单见 `studio/spec/prompt-spec.md`。
- 有参考图时主体写 `@char-xxx`，不重新描述外貌。
- 台词镜头近景正脸（drama 由 `board.lipsync-framing` 自动检查）。

## 门禁对应

| 工序 | 检查 | 签核 |
|---|---|---|
| board | `board.csv-exists` `board.header` `board.shot-duration` `board.duration-match`（drama 加 `board.lipsync-framing`） | `board.attest-boards` |
| assets | `assets.cards` `assets.refs`（montage 为 `assets.footage-*`） | `assets.attest-consistency` / `assets.attest-footage` |

## 常见坑

- 单镜写 8–10 秒，模型必崩。
- 远景拍台词，口型没法看。
- 资产卡只有图没有文字描述，跨镜头照样漂。
- 换参考图不升版本，返工无法追溯。
