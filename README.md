# studio-flow

给 AI 视频创作加一套项目内的规范约束流程。

每条视频按所选**管线**走固定工序：选题 → 剧本 → 分镜 → 资产 → 配音 → 画面制作（AI 生成或 3D 渲染）→ 剪辑 → 审片 → 发布。每道工序有引导、有自动检查、有签核，过不了不能进下一步。进度和管线快照存在 `episode.json` 里，隔一周回来、换个会话，都清楚做到哪一步。

## 它解决什么

- 选题方案、台词、镜头清单定稿前先呈现给你，确认后才继续。
- 每道工序都有明确的产出物、自动检查和签核记录，不靠聊天记录回忆进度。
- 先定声音再生成画面，避免口型和情绪对不上。
- 人物、场景、道具、声线一次建卡、全片引用，角色和声音不漂。
- 发布前统一过物料检查：封面、标题、话题、合集。

## 内置管线

| ID | 名称 | 工序 | 适用 |
|---|---|---|---|
| `portrait` | 人物写真流 | 选题→剧本→分镜→资产→配音→生成→剪辑→审片→发布 | 非遗女神、古风美人 |
| `drama` | AI 短剧连载 | 同 portrait；追加台词/口型签核、景别检查、生成前检查与逐镜验收 | 爽文、复仇、连载剧情 |
| `talking` | 数字人口播 | 选题→剧本→资产→配音→生成→剪辑→审片→发布 | 知识、带货、虚拟主播 |
| `graphic` | 图形化口播 | 工序同 talking；无口型要求，适合程序化渲染 | 冷知识、数据科普 |
| `montage` | 素材混剪 / 纪录片 | 选题→剧本→资产(素材)→配音→剪辑→审片→发布 | 解说混剪、老照片 |
| `mv` | AI 音乐 MV | 选题→配乐→分镜→资产→生成→剪辑→审片→发布 | Suno 歌曲卡点 |
| `localize` | 本地化译制 | 选题→剧本(翻译)→配音→剪辑→审片→发布 | 多语种分发 |
| `anime` | 全 3D 动漫制作 | 选题→剧本→分镜→资产→配音→建模→绑定→布局→动画→灯光→渲染→剪辑→审片→发布 | 3D 动漫短片、连载剧情 |

`anime` 是全程序化路线：Blender 建模/绑定/布局/动画/灯光/渲染，角色与场景一次建好跨集复用，镜头语言与摄影质感（景深/辉光/颗粒/调色）完全可控；规范见 [studio/spec/anime-spec.md](studio/spec/anime-spec.md)。

命令行查看全部管线与工序：`./studio/run pipelines`（`--json` 给程序用）。

声音来源是独立维度，建集时用 `--audio-mode` 锁定：

| 模式 | 声音从哪来 |
|---|---|
| `voiceover` | 旁白/解说，不对口型 |
| `native-av` | 视频模型生成时同步出声与口型（即梦 Seedance、Veo、Sora） |
| `tts-lipsync` | 先 TTS 出音，再驱动口型（Voicebox / CosyVoice 等） |
| `music` | 音乐生成器（Suno 等） |
| `source-audio` | 保留或混用原素材声音 |

新增管线只需加一个 JSON，见 [studio/pipelines/README.md](studio/pipelines/README.md)。

## 开始使用

需要 Python 3.10+（只依赖标准库）；`ffprobe` / `ffmpeg` / `demucs` 可选，装了才会做时长、转码与降噪检查。

### 1. 安装

```bash
npm install -g @fishlikewater/studio-flow
sf init --dry-run    # 预览将写入的文件（sf 是 studio-flow 的短别名）
sf init              # 确认后安装，自动识别宿主
```

`init` 把执行器、规范、技能和守则装进你的视频项目（`--host` 可指定 codex / claude-code / qoder / cursor 等宿主）。全局命令 `studio-flow` 与短别名 `sf` 等价；也可以直接在源仓库用 `./sf`（或 `./studio/run`），Windows 用 `sf.cmd`。

### 2. 新建一集

```bash
./studio/run new --series 非遗女神 --id E01-ronghua --title "绒花·枯枝开花" --pipeline portrait --duration 40
```

按管线生成该集需要的全部文件和目录，进度写入 `episode.json`。

### 3. 按工序推进

每道工序都是同一套动作：看引导 → 创作 → 自动检查 → 签核 → 推进。

```bash
./studio/run next <ep>      # 当前工序、门禁缺什么、下一步
./studio/run guide <ep>     # 这道工序怎么做（步骤 / 示例 / 常见错误）
./studio/run check <ep>     # 自动检查，有 FAIL 退出码为 1
./studio/run attest <ep> <ID> --note "依据"   # 人工签核
./studio/run advance <ep>   # 门禁全过后推进
```

`<ep>` 指该集目录，如 `series/非遗女神/episodes/E01-ronghua`。全项目唯一的集 ID 可直接用作简写。多个系列有同名集时，命令会列出可选目录。

其中三道节点必须先经你确认：`brief` 创作方案、`script` 台词、`shots` 镜头清单。AI 把内容原样呈现，你确认后才继续。后续工序会复核已有的确认摘要。改动已确认的方案、规格、台词或镜头设计后，需重新确认对应内容。

## 日常使用

- **继续某一集**：`./studio/run next <ep>`，状态从 `episode.json` 读取，不依赖上一段聊天。
- **配音**：先 `plan` 锁定工具，再逐句合成。

  ```bash
  ./studio/run plan <ep> --set tts=local:voicebox --confirm
  ./studio/run tts <ep>     # 按 audio.csv 逐句合成，转 48kHz、回填时长、记账
  ```

- **出片前自检**：`./studio/run precheck <ep>` 检查模型/风格/参考/锚点是否一致，PASS 再生成。
- **没有 API 时验证流程**：`./studio/run mock <ep>` 给当前工序补演练占位；发布前会强制拦截占位文件，换成真实素材才放行。
- **外部素材可检索**：`./studio/run fetch <ep> --capability stock-video --query "老宅 门槛 特写"`，候选先给人选，选定后下载到 `footage/`。
- **全局看板**：`./studio/run status`。
- **旧集升级**：`./studio/run migrate <ep>` 补齐 `episode.json` 字段，不覆盖已有内容。
- **升级工具**：`sf upgrade` 检查并安装最新版；只看不装用 `sf upgrade --check`。
- **同步已安装项目**：在项目里 `sf sync` 把 `studio/` 框架更新到当前版本（`series/`、`assets/` 不受影响，宿主沿用 `.studio-flow/install.json`）；`sf version` 显示项目框架版本，落后时提示同步。

## 遇到问题

| 情况 | 先做什么 |
|---|---|
| 不知道当前做到哪一步 | `./studio/run next <ep>` |
| 担心生成出来人物漂、风格乱 | 出片前 `./studio/run precheck <ep>` |
| check 有 FAIL 不知道怎么修 | 看 `./studio/run guide <ep>` 和 [studio/gates/](studio/gates/) |
| 不知道工具/API 密钥是否可用 | `./studio/run env` |
| 想换宿主或重装 | `studio-flow init --prune`，见 [docs/install.md](docs/install.md) |
| 不确定命令参数 | `./studio/run --help` 或下方命令速查 |

<details>
<summary>命令速查</summary>

| 命令 | 用途 |
|---|---|
| `new --series --id --title --pipeline [--audio-mode] [--duration] [--size] [--fps]` | 按管线建集 |
| `next <ep>` / `guide <ep>` / `check <ep>` | 当前工序 / 创作引导 / 自动检查 |
| `precheck <ep>` | 生成前一致性检查（模型/风格/参考/锚点） |
| `attest <ep> <ID> --note [--by ai]` | 记录签核 |
| `approve <ep> brief\|script\|shots --note` | 记录用户确认（锁定内容摘要） |
| `advance <ep>` | 门禁通过后推进 |
| `return <ep> edit --note` | 审片失败后退回剪辑，要求新成片和新审片记录 |
| `plan <ep> [--auto\|--set\|--confirm]` | 确认本集工具计划（含 tts） |
| `tts <ep> [--only A01,A03] [--force] [--dry-run]` | 逐句合成配音并记账 |
| `voice <ep> --id --sample --authorization` | 清洗样本、建克隆声线并写声线卡 |
| `env` / `providers` / `pick` / `spend` / `calls` | 能力检测 / 供应商 / 选型 / 记账 / 台账 |
| `fetch <ep> --capability stock-video\|stock-image --query "..."` | 检索免费素材并登记来源 |
| `mock <ep>` | 给当前工序补演练占位 |
| `scaffold <ep>` / `migrate <ep>` | 按分镜建镜头目录 / 旧集补 schema |
| `output <ep> [--size] [--fps]` | 调整输出规格 |
| `status` | 全局看板 |
| `pipelines [--json]` | 列出全部管线（工序、说明、默认规格） |
| `install --target [--host] [--prune] [--dry-run]` | 按宿主安装到项目 |
| `version [--json]` | 当前版本、Python 与安装方式（npm 全局 / 源码仓库） |
| `upgrade [--check]` | 检查并升级 npm 全局包（`--check` 只看不装） |

`next`、`check`、`precheck`、`status`、`env`、`providers`、`pick`、`plan`、`calls`、`version`、`upgrade` 支持 `--json`。

</details>

## 目录

- `studio/`：命令行入口（`tools/sf.py`）、执行器模块（`tools/studio_flow/`）、管线、规范、引导、门禁、模板、技能、动效组件
- `assets/`：跨系列资产库（人物 / 场景 / 道具 / 声线 / 3D 模型；风格卡按需建在 `assets/styles/`）
- `series/<系列>/episodes/<集>/`：单集全部产物，`episode.json` 是唯一事实源
- 归档：走 `archive` 工序冻结，不建独立目录；新需求开新集

### 执行器维护

Python 模块位于 [studio/tools/studio_flow/](studio/tools/studio_flow/)。`studio/run`、`studio/run.cmd` 和 npm 命令共用 [sf.py](studio/tools/sf.py) 解析参数。

| 任务 | 模块 |
|---|---|
| 校验管线、建集、迁移与生成镜头骨架 | `pipelines.py`、`episodes.py` |
| 读写单集状态和 CSV 清单 | `core.py` |
| 判定门禁、确认摘要、签核和推进工序 | `workflow.py`、`approval.py` |
| 注册与实现自动检查 | `checks.py`、`checks_shots.py`、`checks_3d.py` |
| 工具计划、供应商选择、记账与媒体处理 | `toolchain.py`、`media.py`、`voice.py`、`stock.py` |
| 安装、同步和版本查询 | `install.py` |

`next`、`check` 和 `advance` 共用 `GateReport`。`check` 遇到自动检查失败会返回退出码 1。自动检查通过后，`advance` 还要求当前工序的签核齐全。快照无效时，`workflow.snapshot` 会给出原因。

## 文档

| 文档 | 内容 |
|---|---|
| [AGENTS.md](AGENTS.md) | 制片守则（AI 协作红线与分工） |
| [studio/spec/index.md](studio/spec/index.md) | 硬规范索引：视觉 / 镜头语言 / 声音 / 提示词 / 动效 / 短剧 / 3D / 平台 |
| [studio/guides/](studio/guides/) | 每道工序的创作引导 |
| [studio/gates/](studio/gates/) | 每道工序的门禁清单 |
| [studio/pipelines/README.md](studio/pipelines/README.md) | 管线定义与新增方式 |
| [docs/install.md](docs/install.md) | 各宿主安装、投放位置与卸载 |
| [docs/tool-plan.md](docs/tool-plan.md) | 工具计划与供应商选择 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变化 |

## 发版

CI 在每次 push / PR 上运行 `npm run release:check`。发版时同步修改 `package.json` 与 `studio/plugins/manifest.json` 的版本，**先推 `main`、再推 `v<version>` tag**；CI 通过后由 Trusted Publishing 自动发布 npm 并创建 GitHub Release。顺序不能反：`workflow_run` 用的是默认分支上的 workflow 文件。

## 许可

[MIT](LICENSE)
