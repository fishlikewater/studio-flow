# 第 3 步 · 分镜（board）创作引导

**这一步产出**：`storyboard.csv`，把台词拆成可生成的镜头清单。

## 开始前

- `script.md` 已签核。
- 资产卡可以还没建完，但要在表里写清资产 ID。

## 操作步骤

1. **拆镜**：一句台词一镜；动作复杂时拆成两镜，单镜 **1–6 秒**。
2. **定景别**：近景/中近景为主；台词镜头一律近景正脸（drama 会被自动检查）。
3. **定运镜**：只用微动——缓慢推近、拉远、水平微移、呼吸感；禁止跑跳、急推。
4. **填资产 ID**：`char-xxx`、`scene-xxx`、`prop-xxx`，没有就留空，后面补卡。
5. **对齐音频**：`audio_ref` 填对应音频文件名，第 5 步会校验覆盖。
6. **跑脚手架**：`./studio/run scaffold <ep>` 自动建 `shots/Sxx/`。

## 合格示例（一行 CSV）

```csv
S01,0,4.5,char-ronghua,scene-courtyard,prop-velvet-flower,近景,固定,缓慢推近,低头捻绒花,她手里这支绒花,audio/A01.wav,,
```

## 常见错误

- 单镜 8–10 秒 → 模型必崩，拆开。
- 台词镜头用远景/全景 → `board.lipsync-framing` 拦截。
- 写"一个美丽的古风女子"而不是引用资产 ID → 一致性失控。
- 累计时长与剧本差太多 → 配音对不上。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `board.csv-exists` `board.header` `board.shot-duration` `board.duration-match` | `board.attest-boards` | 每镜能回答：谁/在哪/拿什么/什么景别/怎么动 |
| drama 专属 `board.lipsync-framing` | | 有没有一镜讲两件事？ |

## 过关后

`./studio/run advance <ep>` → 进入资产；先补卡再生成。
