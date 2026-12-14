# 第 11 步 · 建模（model）创作引导

**这一步产出**：`assets/models/*.blend`（角色/场景/道具）+ 资产卡「3D 建模」节 + 三视图/基准渲染。

## 开始前

- `assets` 工序已签核：人物卡四锚点、服化拆解、场景元素清单齐全。
- 风格卡已写「3D 渲染风格」（描边/色阶/材质/摄影）。
- `./studio/run env --capability 3d` 探活 Blender；MISS 先安装（`winget install BlenderFoundation.Blender`）。

## 操作步骤

1. **定规格再动手**：写清头身比与身高（与设定图同比例）、面数预算（主角 20–40k tris、配角 10–20k、场景 ≤150k、道具 ≤30k）、对象/材质/骨骼命名前缀。竖屏近景多，头、手、上半身的精度优先。
2. **先剪影后细节**：低模 + 基础材质，先在 9:16 画幅里看剪影与比例；剪影过了再细化。不要一上来雕五官。
3. **材质走 cel 路线**：色阶 2–3 层（base/shadow/highlight），描边用 Solidify/Inverted Hull 或 Freestyle；颜色从风格卡取，不临时调。贴图色彩空间：base color 用 sRGB，normal/roughness 用 Non-Color。
4. **角色**：按四锚点建模，标志配饰单独成对象（便于换装与特写）；头发用片状分层而非整块。
5. **场景**：搭到"可多机位"的完整度（墙面、门窗、主陈设），预留相机可运动的空间；不要只做一个机位的背景板。
6. **转台渲染**：正交或统一布光下出正面/45°/背面三张（1080×1920）存 `refs/`；场景出基准渲染一张。写回资产卡「3D 建模」节。
7. **入库**：`.blend` 源文件入库（低模、贴图压缩）；渲染帧与缓存不入库（`.gitignore` 已挡 `3d/cache/` 等）。

## 文件与命名

```text
assets/models/char-ronghua.blend
assets/models/scene-courtyard.blend
对象：char-ronghua_body / char-ronghua_hair / prop-velvet-flower
材质：m_ronghua_skin / m_ronghua_costume
集合：CHARS / SCENES / PROPS
```

## 合格标准

- 资产卡「3D 建模」节四项齐全：文件、面数、材质、三视图 refs。
- 三视图与设定卡并排比对：剪影、比例、服化纹样可辨认一致。
- `./studio/run check <ep>` 的 `model.build` PASS。

## 常见错误

- 面数爆表：竖屏近景根本看不出百万面，渲染时间全浪费。
- 材质写实 PBR + 卡通描边混用，画面不伦不类。
- 模型与设定图不同比例，后面绑定和动画全部返工。
- 转台图用透视图冒充三视图，无法核对比例。
- 模型文件不入库，换机器无法复现。
