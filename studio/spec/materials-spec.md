# 素材许可规范

适用于任何引入外部素材（免费素材库、OpenMontage 检索、自制拍摄）的管线：`montage` 用作主素材，其余管线可作 b-roll/空镜/背景板。原则：**用得起、说得清、删得掉**。

## 一、许可白名单

| 许可 | 可商用 | 署名 | 备注 |
|---|---|---|---|
| Pexels License | 是 | 不要求（建议） | 禁止转售原片、禁止暗示他人代言 |
| Pixabay License | 是 | 不要求（建议） | 禁止转售原片 |
| CC0 / Public Domain | 是 | 不要求 | 注意来源可信度 |
| CC BY | 是 | **必须署名** | 写进 sources.csv 与片尾/简介 |
| CC BY-SA | 是 | 必须署名 + 同许可 | 衍生作品需同协议，商业项目慎用 |

白名单之外一律拒绝。平台水印、品牌 logo 特写、来源不明的"搬运素材"不得使用。

## 二、来源台账

每个素材文件必须在 `footage/sources.csv` 有一行，字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `file` | 是 | 相对路径，如 `footage/pexels-12345.mp4` |
| `kind` | 是 | `video` / `image` |
| `provider` | 是 | `pexels` / `pixabay` / `openverse` / `openmontage` / `self` |
| `title` | 否 | 素材标题/描述 |
| `page_url` | 是 | 素材详情页（不是下载直链） |
| `download_url` | 是 | 实际下载地址 |
| `author` | 是 | 作者/上传者 |
| `license` | 是 | 许可原文，如 `Pexels License`、`CC BY 4.0` |
| `license_url` | 否 | 许可页面 |
| `downloaded_at` | 是 | 下载日期 |
| `sha256` | 是 | 文件摘要，防替换 |
| `query` | 否 | 检索词，便于复盘 |
| `notes` | 否 | 分辨率、裁切、使用镜号 |

`./studio/run fetch --pick` 会自动写这行；手工放入的素材必须自己补齐，否则 `assets.footage-license` / `publish.footage-license` 拦截。

## 三、检索与使用

```bash
# 1. 检索（只列候选，先给用户看）
./studio/run fetch <ep> --capability stock-video --query "old courtyard threshold" --max 8
# 2. 用户确认后下载（自动写 sources.csv、记 tool_calls，credits 0）
./studio/run fetch <ep> --capability stock-video --query "old courtyard threshold" --pick 1,3
```

- 默认供应商：已配置 `PEXELS_API_KEY` 用 Pexels，其次 `PIXABAY_API_KEY`；Openverse 免密钥但只有图片。密钥只走环境变量。
- OpenMontage 可用来检索/预览/下载，产物放入 `footage/` 并补 `sources.csv`；流程不依赖它。
- 检索词用英文命中率更高；竖屏优先，必要时裁切并记 notes。

## 四、使用规则

1. b-roll 占比：除 `montage` 外，外部素材不超过总镜头数的 1/3；同一素材不重复超过 3 镜。
2. 事实一致：素材画面不得与旁白/字幕事实冲突（如说"北方"却用热带场景）。
3. 肖像与品牌：可识别人脸不得暗示代言；出现品牌 logo/水印的一律不用。
4. 下载原片不入 git（`.gitignore` 已忽略 `footage/*.mp4` 等）；需要留档时保留 `sources.csv` 与 hash。
5. 剪进成片后，如许可要求署名，片尾或简介补署名。

## 五、门禁与验收

- `assets.footage-dir`：montage 必须有素材。
- `assets.footage-sources`：每个素材文件都在 `sources.csv` 有记录。
- `assets.footage-license`：许可在白名单内、作者/来源齐全、sha256 与文件一致。
- `publish.footage-license`：发布前复核同样条件，防止替换素材后台账失配。
- 审片加查：无品牌/水印/意外人脸；素材与旁白事实不冲突。
