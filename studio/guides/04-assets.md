# 第 4 步 · 资产（assets）创作引导

**这一步产出**：人物卡、场景卡、道具卡、声线卡 + 参考图。**后续所有镜头只引用这些卡。**

## 开始前

- 分镜表已签核（有引用时）。
- 确定本集风格前缀（来自系列 bible）。

## 操作步骤

1. **人物定妆**：先生成正面、侧面 45°、全身三张；不满意重抽，满意后锁定版本。
2. **服化文字化**：颜色、材质、纹样写清楚（如"月白缎面立领衫，肩部绒花刺绣"），这是防漂的关键。
3. **场景空镜**：先出不带人物的基准图；换机位用扩图，不重新生成。
4. **道具特写**：手部戏多的道具必须建卡，写材质与磨损细节。
5. **声线试音**：用 `./studio/run voice <ep> --id voice-narrator --sample ref.wav --authorization "本人" --transcribe --separate --clean` 一步完成样本清洗、建 Voicebox 档案、上传样本与写卡；噪声底 > -42 dB 会被拦，先加 `--separate`（demucs）或 `--clean`。已有卡要重做加 `--force`。
6. **锁定参数**：模型、seed 写进 `episode.json.locks`。

## 外部素材（montage 主素材 / 其他管线 b-roll）

1. **检索**：`./studio/run fetch <ep> --capability stock-video --query "old courtyard threshold" --max 8`（只列候选：尺寸/时长/许可/作者/来源）。
2. **给用户选**：把候选清单原样呈现，用户确认要哪几条（和 brief/script 一样，确认后才下载）。
3. **下载登记**：`./studio/run fetch <ep> ... --pick 1,3`，自动写入 `footage/sources.csv`（URL/作者/许可/hash）并记 `tool_calls`。
4. **核对**：`./studio/run check <ep>`，`assets.footage-sources` 与 `assets.footage-license` 必须 PASS；手工放入的素材自己补 `sources.csv`。
5. **使用**：分镜/剪辑引用相对路径；b-roll 不超过总镜头 1/3，同一素材不超过 3 镜，画面不得与旁白事实冲突。

密钥（`PEXELS_API_KEY` / `PIXABAY_API_KEY`）只走环境变量；Openverse 免密钥但只有图片。OpenMontage 可作检索/下载入口，产物放进 `footage/` 并补台账即可，流程不依赖它。许可白名单见 [materials-spec](../spec/materials-spec.md)。

## 合格示例（人物卡片段）

```md
## 一致性锚点（最不能变的三项）
1. 月白立领衫与肩部绒花刺绣
2. 低盘发 + 素银簪
3. 细长眉形与眼尾微挑
```

## 常见错误

- 只有图没有文字描述 → 跨镜头照样漂。
- 每次重新描述外貌，不建卡 → 人脸越拍越歪。
- 场景图带人物当基准 → 换机位时人物重复出现。
- 声线不建卡，临时换音色 → 音色分段。
- 样本带 BGM/环境声 → 克隆出杂音；`audio.voice-sample` 会拦，用 `run voice --separate/--clean` 重做。
- 样本短于 3s 或长于 30s → 音色不稳定；推荐 5–15s 干净人声。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `assets.cards`（各类型至少 1 卡） | `assets.attest-consistency` | 三视图是同一人吗？ |
| `assets.refs`（分镜引用的卡存在） | montage：`assets.attest-footage` | 服化细节写全了吗？ |
| `assets.footage-sources` / `assets.footage-license`（有外部素材时） | | 基准图不带人物吗？素材许可与作者查得到吗？ |

## 过关后

`./studio/run advance <ep>` → 进入配音（先声音后画面）。
