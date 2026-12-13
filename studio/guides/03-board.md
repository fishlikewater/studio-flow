# 第 3 步 · 分镜（board）创作引导

**这一步产出**：`storyboard.csv`，把台词拆成可生成的镜头清单。

## 开始前

- `script.md` 已签核。
- 资产卡可以还没建完，但要在表里写清资产 ID。

## 操作步骤

1. **排调度（短剧必做）**：谁在哪、面向谁、做什么、从哪进出画；对话戏按"全景定关系 → 过肩正反打 → 单人特写"覆盖，遵守 180° 轴线。有条件先用 3D 导演台或平面图预演机位，规则见 [drama-spec](../spec/drama-spec.md)。
2. **拆镜**：一句台词一镜；动作复杂时拆成两镜，单镜 **1–6 秒**。
3. **定景别**：按 [shot-language-spec](../spec/shot-language-spec.md) 第一节选景别；近景/中近景为主，台词镜头一律近景正脸（drama 会被自动检查），避免连续 3 镜同景别。
4. **定角度与视点**：`angle` 写机位角度（平视/俯拍/仰拍/侧 45°/背面/过肩等），`pov` 写客观/主观 POV/过肩；对话戏保持轴线一侧。
5. **定焦段与构图**：`lens` 写 24–35mm / 50mm / 85mm / 135mm 及景深；`composition` 写三分/中心/对称/引导线/框景/负空间等，一镜只用一个主构图。
6. **定光位**：`lighting` 写主光方向 + 色温 + 光比，如"左侧 45° 暖主光+右侧冷补光"；同场景主光方向一致。
7. **定运镜（`camera` + `motion`）**：`camera` 只写运动类型（固定/推近/拉远/横移/上下摇/手持），`motion` 写方向与幅度；连续 3 镜不得同机位同方向，固定机位全片 ≤25%。
8. **写动效（`fx`）**：按 [motion-spec](../spec/motion-spec.md) 五层——氛围（纸纹/颗粒）、背景漂移、主体入场/描线、动效字幕；每镜至少两层在动。
9. **定转场（`transition`）**：除首镜外逐行写与上一镜的衔接方式（硬切/叠化/划屏/墨滴/水波/遮罩/翻页）；≥5 镜至少 2 种。
10. **填资产 ID**：`char-xxx`、`scene-xxx`、`prop-xxx`，没有就留空，后面补卡。
11. **对齐音频**：`audio_ref` 填对应音频文件名，第 5 道工序（配音）会校验覆盖。
12. **跑脚手架**：`./studio/run scaffold <ep>` 自动建 `shots/Sxx/`。

## 合格示例（一行 CSV）

```csv
S01,0,4.5,char-ronghua,scene-courtyard,prop-velvet-flower,近景,侧 45°,85mm,三分法,左侧 45° 暖主光+右侧冷补光,客观,推近,缓慢推近 6%,描线生长 + 纸纹呼吸,开场硬切,低头捻绒花,她手里这支绒花,audio/A01.wav,,
```

## 节奏示范（六镜短片）

| 镜 | shot_type | angle | lens | composition | camera | transition |
|---|---|---|---|---|---|---|
| S01 | 近景 | 侧 45° | 85mm | 三分法 | 推近 | 开场硬切 |
| S02 | 中景 | 平视 | 50mm | 引导线 | 横移 | 划屏 |
| S03 | 特写 | 俯拍 15° | 100mm | 中心 | 固定 | 墨滴 |
| S04 | 中近景 | 平视 | 85mm | 三分法 | 上下摇 | 遮罩生长 |
| S05 | 中近景 | 仰拍 10° | 50mm | 对称 | 拉远 | 水波 |
| S06 | 近景 | 平视 | 85mm | 负空间 | 推近 | 色彩冲刷 |

运镜与动效幅度按 [motion-spec](../spec/motion-spec.md)；AI 生成友好度分级见 [shot-language-spec](../spec/shot-language-spec.md) 第九节。

## 常见错误

- 单镜 8–10 秒 → 模型必崩，拆开。
- 台词镜头用远景/全景 → `board.lipsync-framing` 拦截。
- 全片平视正面、同一焦段 → 画面像 PPT；`board.language` 拦单一景别/角度。
- 人物特写用 24–35mm 广角 → 脸被拉宽变形；特写用 50–85mm。
- `camera` 与 `motion` 写同一件事（如都写"推近"）→ 按"类型 + 幅度"拆开。
- 全片"固定 + 缓慢推近"一种写法 → `board.motion` 拦截。
- 写"一个美丽的古风女子"而不是引用资产 ID → 一致性失控。
- 累计时长与剧本差太多 → 配音对不上。
- 对话戏没有正反打/越轴 → 空间关系乱，观众出戏。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `board.csv-exists` `board.header` `board.shot-duration` `board.duration-match` | `board.attest-boards` | 每镜能回答：谁/在哪/什么景别/什么角度/什么光/怎么接 |
| `board.motion` `board.language` | | 景别和角度有变化吗？ |
| drama 专属 `board.lipsync-framing` | | 有没有一镜讲两件事？ |

## 过关后

`./studio/run advance <ep>` → 进入资产；先补卡再生成。
