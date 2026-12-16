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
| `anime` | 全 3D 动漫制作 | 选题→剧本→分镜→资产→配音→建模→绑定→布局→动画→灯光→渲染→剪辑→审片→发布 | 3D 动漫短片、连载剧情 |

## 工序池（所有可能经过的工序）

`brief` 选题 → `script` 剧本 → `board` 分镜 → `assets` 资产 → `audio` 配音 → `music` 配乐 → `model` 建模 → `rig` 绑定 → `layout` 布局 → `animate` 动画 → `light` 灯光 → `render` 渲染 → `shots` 生成 → `edit` 剪辑 → `review` 审片 → `publish` 发布 → `archive` 归档

注意顺序遵循 AI 视频的铁律：**配音（audio/music）在画面生成（shots 或 3D 线的 layout/animate/light/render）之前**。

`shots`（AI 生成线）与 `model→rig→layout→animate→light→render`（3D 线）是同层的两条画面路线，同一集只走其中一条。

## 新增一条管线

1. 在 `studio/pipelines/` 新建 `<id>.json`，字段照抄现有文件：
   - `id` 与文件名一致，`name` 填显示名称
   - `stages` 从 `brief` 开始，按工序池顺序裁剪。MV 可将 `music` 提前到 `board` 之前。建集时自动补齐末尾的 `archive`
   - `audio_modes.default` 声明默认声音模式，`audio_modes.allowed` 列出可选模式
   - `plan_caps` 列出工具计划所需能力，如 `["image", "video", "render"]`。包含 `audio` 且使用 `voiceover` 或 `tts-lipsync` 时，执行器自动补入 `tts`
   - `asset_source` 默认 `cards`，使用 `footage` 时会创建素材目录并检查其中的媒体
   - `attest`：每个工序的必签核 ID（可自定义，如 `edit.attest-beat`）
   - `extra_checks`：按工序挂专属检查（可选，见下）
   - `required_assets`：建集时需要至少各 1 张卡的资产类型
   - `default_fps`：可选，建集默认帧率（默认 30；`anime` 用 24）
   - `dirs`：可选，建集时额外创建的目录（如 `["3d"]`）
   - `shot_template`：可选，逐镜制作卡模板（如 `shot-3d.md`）
2. 运行 `./studio/run pipelines --json` 校验配置，再用 `./studio/run new --pipeline <id> --series <系列> --id <集ID> --title <标题>` 验证建集。工序重复、先画面后声音、混用两条画面路线或未注册检查都会触发错误。
3. 同步更新根 `README.md` 的管线表。
4. 3D 工序池（`model/rig/layout/animate/light/render`）与 `shots` 已内置阶段检查，裁剪进管线无需改 `sf.py`；要新增自定义检查项才需在 `EXTRA_CHECKS` 注册。

`extra_checks` 已注册的专属检查：`board.lipsync-framing`（台词镜不得远景/全景）、`shots.precheck`（生成前检查模型/风格、参考图逐行用途与文件、资产卡锚点一致性）、`shots.acceptance`（每镜 `prompt.md` 含 `## 验收` 且 `结论：通过`）。新增检查需在 [checks.py](../tools/studio_flow/checks.py) 的 `EXTRA_CHECKS` 注册，ID 以所属工序名和点号开头。基础的 `board.action` / `board.timeline` 随工程检查执行，旧分镜表缺列时 SKIP。

## 定集快照

建集会把 `stages`、`attest`（存为 `attest_required`）、`extra_checks`、`required_assets`、`asset_source`、`plan_caps`、`shot_template` 和选定的 `audio_mode` 写进 `episode.json`。后续工序读取该集的快照。`shot_template` 保存模板文件名，`scaffold` 用该文件创建缺失的镜头卡；支持 `{{BOARD_NOTES}}` 的模板会收到分镜里的时长、主体动作、机位、运镜、动效和转场摘录，已有 `prompt.md` 不覆盖。

旧集可先运行 `./studio/run migrate <ep> --dry-run` 查看待补字段。迁移只补缺失字段，原有工序和确认记录以集内数据为准。
