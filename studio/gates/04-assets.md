# 门禁 04 · 资产（assets）

**目标**：定妆、场景、道具、声线、素材来源全部落卡——后续所有生成只引用资产。
**交付物**：`assets/` 下的资产卡；外部素材为 `footage/` + `footage/sources.csv`

## 自动检查（`./studio/run check`）

| ID | 判据 | 适用 |
|---|---|---|
| `assets.cards` | 管线要求的资产类型各至少 1 张卡 | 除 montage |
| `assets.refs` | 分镜引用的 char/scene/prop 卡存在 | 有分镜的管线 |
| `assets.footage-dir` | `footage/` 有素材 | montage |
| `assets.footage-sources` | 每个素材文件都在 `sources.csv` 有记录（URL/作者/许可） | 用到外部素材的管线 |
| `assets.footage-license` | 许可在白名单内、author/source_url 齐全、sha256 与文件一致 | 用到外部素材的管线 |

许可白名单与台账字段见 [materials-spec](../spec/materials-spec.md)。b-roll 用 `./studio/run fetch` 检索，用户确认后 `--pick` 下载并自动登记。

## 人工签核

| 管线 | 签核 ID | 要求 |
|---|---|---|
| portrait、drama、talking、mv | `assets.attest-consistency` | 定妆图多角度一致、服化细节锁定 |
| montage | `assets.attest-footage` | 素材可商用、来源可追溯 |

## 退出标准

- 人物卡含正/侧/45° 参考图与服化文字描述；短剧另含四锚点、表情表、服化拆解。
- 场景卡含空镜基准图与元素清单。
- 系列有 `style-*` 风格卡（短剧）。
- 声线卡含样本、参数、方言/口音与授权信息。
- 外部素材：白名单许可、作者/来源可查、hash 与文件一致；b-roll ≤ 总镜头 1/3。

## 常见失败

- 资产卡只有图没有文字描述 → 跨镜头仍会漂。
- 混用未授权素材 → 下架风险。

## 生成工具（API 优先）

| 能力 | 首选 | 备选 | 产物 |
|---|---|---|---|
| `image-gen` | 即梦 Seedream（API） | 可灵、Vidu、本地 ComfyUI 兜底 | `refs/*.png` |
| `depth`（可选） | 本地 Depth Anything V2 | - | 2.5D 视差准备 |

```bash
./studio/run pick <ep> --capability image-gen     # 加权选择并写入 locks
./studio/run spend <ep> --capability image-gen --provider jimeng --credits 5 --note "定妆3张"
```

密钥只走环境变量（`./studio/run env` 查看配置状态），不写进仓库；同集不中途换供应商。
