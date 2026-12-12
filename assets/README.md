# 资产库（示例）

本目录是 studio-flow 的跨系列资产库位置：人物、场景、道具、声线卡按 `assets/{characters,scenes,props,voices}/` 存放，镜头只引用卡 ID，不重新描述外貌。

源仓库里的 4 张卡是 `series/_example` 示例集的配套数据，删掉示例集会断链：

| 卡 | 类型 | 被谁引用 |
|---|---|---|
| `characters/char-ronghua.md` | 人物 | `series/_example/episodes/E01-drama/storyboard.csv` |
| `scenes/scene-courtyard.md` | 场景 | 同上 |
| `props/prop-velvet-flower.md` | 道具 | 同上 |
| `voices/voice-narrator.md` | 声线 | 示例集各 `audio.csv` |

说明：

- 这些卡是示例/模板，不是生产资产；正式创作资产在**用户项目**自己的 `assets/` 里，随项目建卡。
- 本目录不进入 npm 包（`package.json` 的 `files` 未收录），只随源码仓库分发。
- 新增示例卡时同步更新本表；不要把真实创作资产提交到源仓库。
