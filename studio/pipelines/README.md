# 制作管线（pipeline）

一条管线 = **工序序列 + 必签核项 + 专属检查**。所有管线共享同一套工序实现，差异只在裁剪与审批点。

## 内置管线

| ID | 名称 | 工序 | 适用 |
|---|---|---|---|
| `portrait` | 人物写真流 | 选题→剧本→分镜→资产→配音→生成→剪辑→审片→发布 | 非遗女神、古风美人 |
| `drama` | AI 短剧连载 | 同 portrait；多口型/台词签核、景别检查与逐镜验收 | 爽文、复仇、连载剧情 |
| `talking` | 数字人口播 | 选题→剧本→资产→配音→生成→剪辑→审片→发布 | 知识、带货、虚拟主播 |
| `graphic` | 图形化口播 | 工序同 talking；无口型要求，适合程序化渲染 | 冷知识、数据科普、图形动画 |
| `montage` | 素材混剪/纪录片 | 选题→剧本→资产(素材)→配音→剪辑→审片→发布 | 解说混剪、老照片 |
| `mv` | AI 音乐 MV | 选题→配乐→分镜→资产→生成→剪辑→审片→发布 | Suno 歌曲卡点 |
| `localize` | 本地化译制 | 选题→剧本(翻译)→配音→剪辑→审片→发布 | 多语种分发 |

## 工序池（所有可能经过的工序）

`brief` 选题 → `script` 剧本 → `board` 分镜 → `assets` 资产 → `audio` 配音 → `music` 配乐 → `shots` 生成 → `edit` 剪辑 → `review` 审片 → `publish` 发布 → `archive` 归档

注意顺序遵循 AI 视频的铁律：**配音（audio/music）在画面生成（shots）之前**。

## 新增一条管线

1. 在 `studio/pipelines/` 新建 `<id>.json`，字段照抄现有文件：
   - `stages`：从工序池里挑，按顺序
   - `attest`：每个工序的必签核 ID（可自定义，如 `edit.attest-beat`）
   - `extra_checks`：按工序挂专属检查（可选，见下）
   - `required_assets`：建集时需要至少各 1 张卡的资产类型
2. 用 `./studio/run new --pipeline <id>` 验证能否建集、check 是否正常。
3. 同步更新根 `README.md` 的管线表。
4. 不需要改 `sf.py`，除非要新增检查项（在 `EXTRA_CHECKS` 里注册）。

`extra_checks` 已注册的专属检查：`board.lipsync-framing`（台词镜不得远景/全景）、`shots.precheck`（生成前模型/风格/参考/锚点一致）、`shots.acceptance`（每镜 `prompt.md` 含 `## 验收` 且 `结论：通过`）。新增检查需在 `sf.py` 的 `EXTRA_CHECKS` 注册。

## 定集快照

新建集时，管线的 `stages / attest / extra_checks` 会复制进该集 `episode.json`。之后改管线文件不影响历史集，行为稳定可复现。
