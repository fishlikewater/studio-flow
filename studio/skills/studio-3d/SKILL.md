---
name: studio-3d
description: 为 studio-flow 的 anime 管线做全 3D 动漫制作：Blender 建模、绑定、布局、动画、灯光、分层渲染与摄影合成。当用户要求"3D 动漫/用 Blender 做/建模绑定动画/镜头没有电影感"时使用；不用于 AI 图生视频抽卡。
---

# 3D 动漫制作（anime 管线）

## 进入前必读

1. `studio/spec/anime-spec.md`（建模/绑定/布局/动画/灯光/渲染硬规范）
2. 当前工序的 `./studio/run guide <ep>`（11-model … 16-render）
3. 系列 `bible.md`、风格卡「3D 渲染风格」节、资产卡「3D 建模 / 绑定」节

## 输入输出

- 输入：`script.md`、`storyboard.csv`、配音音频、资产卡与设定图
- 输出：`assets/models/*.blend`、`3d/` 工程、`shots/Sxx/`（prompt.md + refs + takes）、`takes/Sxx-final.mp4`

## 工序步骤

1. **建模（model）**：按资产卡建低模（主角 20–40k tris、场景 ≤150k），cel 材质与描边按风格卡；转台渲染三视图写回资产卡。
2. **绑定（rig）**：骨骼/控制器命名固定；表情 ≥4 shape key、口型 ≥5 viseme；极限姿势测试图入库。
3. **布局（layout）**：每镜相机焦距/机位/走位定死；低采样 EEVEE 出构图预演存 `refs/`；呈现给用户确认后 `approve <ep> shots`。
4. **动画（animate）**：先按音频铺口型，再做身体表演；blocking → polish；24fps，单镜 ≤6 秒；每镜出 `takes/Sxx-anim.mp4`。
5. **灯光（light）**：色彩脚本先行；三点布光 + 动机光；每镜灯光测试帧；相邻镜并排比对连戏。
6. **渲染（render）**：EEVEE 采样 ≥64、分层 beauty/depth/normal/AO；摄影合成做景深/辉光/颗粒/调色；输出 `takes/Sxx-final.mp4`。

## 工具与锁定

- `3d` 能力：Blender 4.x（bpy + `blender -b` CLI）；先 `./studio/run env --capability 3d`。
- 计划：`./studio/run plan <ep> --set 3d=local:blender --set render=local:ffmpeg --set tts=local:voicebox --confirm`。
- 调用后把 Blender 版本、渲染参数写进 `episode.json.locks.toolchain`；密钥只走环境变量。

## 文件与命名

- 模型：`assets/models/char-<id>.blend`、`scene-<id>.blend`；对象 `char-<id>_body`，材质 `m_<id>_<部位>`。
- 本集工程：`3d/`（场景库引用 + 相机/时间线）；相机 `cam_Sxx`。
- 镜头：`shots/Sxx/prompt.md` 分节填写（模型/风格/参考图/布局/动画/灯光/渲染/take/验收）。
- 入库：`.blend` 与压缩贴图入库；`3d/cache/`、`3d/renders/`、takes 视频不入库。

## 门禁对应

| 工序 | 自动检查 | 签核 |
|---|---|---|
| model | `model.build` | `model.attest-build` |
| rig | `rig.armature` `rig.expression` `rig.lipsync` `rig.test` | `rig.attest-range` |
| layout | `layout.shots` `layout.camera` `layout.previz` `layout.style` `layout.approved` | `layout.attest-camera` |
| animate | `animate.keys` `animate.lipsync` `animate.preview` | `animate.attest-acting` |
| light | `light.setup` `light.mood` | `light.attest-lighting` |
| render | `render.setup` `render.outputs` `render.qc` | `render.attest-quality` |

## 与 AI 的边界

- AI 只做概念图、贴图辅助、参考图反推；不把 AI 生成的"伪 3D"镜头混进成片。
- 需要快速出样另开 `drama` 试点，不占用 anime 集。

## 常见坑

- 没锁布局就开动画，改机位全部返工。
- 先身体后口型，嘴型重做。
- 每镜重新打光/调色，光影不连戏。
- 渲染分辨率/帧率与 `episode.json.output` 不符。
- 合成过重：辉光糊脸、颗粒像噪声。
