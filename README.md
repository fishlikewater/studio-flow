# studio-flow

给 AI 视频创作加一套项目内的规范约束流程。

每条视频按所选**管线（pipeline）**走固定的工序：选题 → 剧本 → 分镜 → 资产 → 配音 → 生成 → 剪辑 → 审片 → 发布。每道工序有自动检查、有签核，过不了就不许进下一步。人物、场景、道具、声线建成资产库，镜头只引用资产；模型版本和 seed 记在案；发布后数据回填，反推下一条怎么改。

每集的进度和管线快照存在 `episode.json` 里，隔一周回来、换个会话，都清楚做到哪一步。

## 核心概念

**工序池**（所有视频可能经过的环节，顺序固定）：

```
brief 选题 → script 剧本 → board 分镜 → assets 资产 → audio 配音 / music 配乐 → shots 生成 → edit 剪辑 → review 审片 → publish 发布 → archive 归档
```

注意 `audio/music` 在 `shots` 之前——这是 AI 视频的铁律：**先定声音，再生成画面**，否则口型和情绪永远对不上。

**管线** = 从工序池里裁剪出的子集 + 必签核项 + 专属检查。同样一套执行器，不同内容走不同工序。

## 内置管线

| ID | 名称 | 工序 | 默认声音 | 适用 |
|---|---|---|---|---|
| `portrait` | 人物写真流 | 选题→剧本→分镜→资产→配音→生成→剪辑→审片→发布 | `voiceover` | 非遗女神、古风美人 |
| `drama` | AI 短剧连载 | 同 portrait，另加台词/口型签核与景别检查 | `tts-lipsync`（可改 `native-av`） | 爽文、复仇、连载剧情 |
| `talking` | 数字人口播 | 选题→剧本→资产→配音→生成→剪辑→审片→发布 | `tts-lipsync`（可改 `native-av`） | 知识、带货、虚拟主播 |
| `graphic` | 图形化口播 | 选题→剧本→资产→配音→生成→剪辑→审片→发布 | `voiceover` | 冷知识、数据科普、图形动画 |
| `montage` | 素材混剪/纪录片 | 选题→剧本→资产(素材)→配音→剪辑→审片→发布 | `voiceover` | 解说混剪、老照片 |
| `mv` | AI 音乐 MV | 选题→配乐→分镜→资产→生成→剪辑→审片→发布 | `music` | Suno 歌曲卡点 |
| `localize` | 本地化译制 | 选题→剧本(翻译)→配音→剪辑→审片→发布 | `voiceover` | 多语种分发 |

**声音来源（audio_mode）**是独立维度，建集时锁定，见 [studio/spec/audio-spec.md](studio/spec/audio-spec.md)：

| 模式 | 声音从哪来 | 典型工具 |
|---|---|---|
| `native-av` | 视频模型生成时同步产声与口型 | 即梦 Seedance 2.x、Veo 3.x、Sora 2、Vidu Q4 |
| `tts-lipsync` | 先 TTS 出音，再驱动口型 | Voicebox（Qwen3-TTS）/ CosyVoice/GPT-SoVITS + 平台对口型 |
| `voiceover` | 旁白/解说，不对口型 | Voicebox / CosyVoice / 剪映朗读、魔音 |
| `music` | 音乐生成器 | Suno、海绵音乐 |
| `source-audio` | 保留/混用原素材声音 | 混剪、译制 |

新增管线只需加一个 JSON，见 [studio/pipelines/README.md](studio/pipelines/README.md)。

## 快速开始

```bash
# 选管线新建一集（自动生成该管线需要的全部文件和目录）
./studio/run new --series 非遗女神 --id E01-ronghua --title "绒花·枯枝开花" --pipeline portrait --duration 40

# 声音来源独立声明（voiceover/native-av/tts-lipsync/music/source-audio）
./studio/run new --series 短剧 --id E01 --title "对峙" --pipeline drama --audio-mode native-av

# 查看当前工序、门禁缺什么、下一步怎么走
./studio/run next series/非遗女神/episodes/E01-ronghua

# 不知道这一步怎么做？打开创作引导（步骤/示例/常见错误）
./studio/run guide series/非遗女神/episodes/E01-ronghua

# 自动检查（有 FAIL 退出码为 1）
./studio/run check series/非遗女神/episodes/E01-ronghua

# 人工签核（必须写依据）
./studio/run attest series/非遗女神/episodes/E01-ronghua script.attest-facts --note "传承人/年代按省级名录核对"

# 自动检查全过 + 签核齐全后推进
./studio/run advance series/非遗女神/episodes/E01-ronghua

# 配音：先计划锁工具，再逐句合成（内置 Voicebox REST；自动转 48kHz、回填 dur_s、记账）
./studio/run env --capability tts
./studio/run plan series/非遗女神/episodes/E01-ronghua --set tts=local:voicebox --confirm
./studio/run tts series/非遗女神/episodes/E01-ronghua

# 旧集补 schema（不覆盖已有字段）
./studio/run migrate series/非遗女神/episodes/E00-old

# 按分镜表批量补建镜头目录
./studio/run scaffold series/非遗女神/episodes/E01-ronghua

# 全局看板
./studio/run status
```

Windows 下也可用 `studio\run.cmd`。所有命令支持 `--json`。

## npm 安装

```bash
npm i -g studio-flow          # 或 npx studio-flow ...
studio-flow init              # 在当前目录安装，自动识别宿主
studio-flow init E:/你的视频项目 --host qoder
```

`npm` 包与仓库同构：`studio-flow` 命令只是 `studio/tools/sf.py` 的 Node 启动器（要求本机 Python 3.10+，可用 `STUDIO_FLOW_PYTHON` 指定解释器）。

## 引导 + 检查

每道工序都是二合一：

- **引导**：`studio/guides/NN-*.md` 写清"产出什么、分几步做、合格示例、常见错误"，`run guide` 直接打开；`run next` 也会显示本步要点。
- **检查**：自动检查（`check`）+ 签核（`attest`，AI 自检 `--by ai`）+ 用户确认（`approve`，用户确认后由 AI 落盘），门禁清单在 `studio/gates/NN-*.md`。

guides 与 gates 一一对应（01–10），同一道工序先看引导、再对检查。

**动效是硬要求**：分镜必须填 `motion`/`fx`/`transition`（`board.motion` 拦全片一种运镜），程序化渲染的每镜 prompt 必须有 `## 动效设计`（`shots.motion` 拦静帧叙述）；机位语法、转场库、节奏按 [studio/spec/motion-spec.md](studio/spec/motion-spec.md)，可复用组件在 [studio/render-kit/](studio/render-kit/)。

**外部素材要留痕**：`run fetch` 接 Pexels/Pixabay/Openverse（OpenMontage 可作检索入口），候选先给人选，下载后自动登记来源/作者/许可/hash；许可白名单与 b-roll 规则见 [materials-spec](studio/spec/materials-spec.md)，门禁为 `assets.footage-license` 与 `publish.footage-license`。

## 没有 API 时验证流程

生成类默认走 API，但**流程本身不依赖真实 API**：

```bash
./studio/run mock <ep>        # 当前工序（audio/shots/edit）补演练占位
```

占位文件名含 `.mock.`：`edit` 阶段自动跳过参数与音轨校验；`publish` 阶段由 `publish.mock-assets` 强制拦截，替换真实素材并删除占位后才放行。文本/资产工序没有占位，按模板填写即可。

## 目录

```
studio-flow/
├── AGENTS.md                  # 制片守则（AI 协作红线）
├── studio/
│   ├── pipelines/             # 管线定义（声明式 JSON）+ 新增指南
│   ├── capabilities.json      # 能力注册表（本机/开源工具）
│   ├── providers.json         # 第三方 API 供应商与评分
│   ├── spec/                  # 硬规范：视觉/声音/提示词/命名/平台/工具链/供应商
│   ├── guides/                # 每道工序的创作引导（步骤/示例/常见错误）
│   ├── gates/                 # 每道工序的门禁清单（含推荐工具）
│   ├── templates/             # 选题卡/设定集/剧本/分镜/声音清单/资产卡/审片单
│   ├── render-kit/            # 程序化动效组件（机位/视差/逐词字幕/转场/氛围）
│   └── tools/sf.py            # 工序执行器
├── assets/                    # 跨系列资产库
│   ├── characters/  scenes/  props/  voices/  styles/
├── series/                    # 按系列组织
│   └── <系列名>/
│       ├── bible.md           # 系列设定集
│       └── episodes/<集>/
│           ├── episode.json   # 进度 + 管线快照（唯一事实源）
│           ├── brief.md  script.md  storyboard.csv  audio.csv  review.md
│           ├── shots/S01/{prompt.md, refs/, takes/}
│           ├── audio/  music/  footage/  source/
│           ├── edit/  export/
└── archive/
```

## 命令

| 命令 | 用途 |
|---|---|
| `new --series --id --title --pipeline [--audio-mode] [--duration] [--size 1080x1920] [--fps 30]` | 按管线建集 |
| `output <ep> [--size] [--fps]` | 调整输出规格（会令 brief 确认失效） |
| `status [--json]` | 全局看板 |
| `env [--json] [--capability tts]` | 检测本机能力、候选工具探活与 API 密钥状态 |
| `providers [--json]` | 第三方供应商与加权评分 |
| `pick [<ep>] --capability` | 选择供应商（画面走 providers；tts/music-gen 走 capabilities 并探活） |
| `plan <ep> [--auto\|--set\|--confirm]` | 计划阶段：确认本集工具计划（含 tts） |
| `tts <ep> [--provider] [--api auto\|voicebox\|openai] [--base-url] [--profile] [--engine qwen] [--only A01,A03] [--force] [--dry-run]` | 按 audio.csv 逐句合成（Voicebox REST 或 OpenAI 兼容）、转 48kHz、回填 dur_s、记账；文本改动会自动重生成 |
| `voice <ep> --id --sample --authorization [--transcribe\|--reference-text] [--separate] [--clean] [--rnnoise-model]` | assets 工序（localize 在 audio）：清洗样本 → 建 Voicebox 克隆档案 → 上传样本 → 写声线卡（含样本体检） |
| `migrate <ep> [--dry-run]` | 把旧集 episode.json 补齐到当前 schema（不覆盖已有字段） |
| `spend <ep> --capability --provider --credits` | 记账，超预算阻断 |
| `fetch <ep> --capability stock-video\|stock-image --query "..." [--max 8] [--pick 1,3]` | 检索免费素材库；用户确认后下载并写 `footage/sources.csv` |
| `calls <ep>` | 查看调用台账 |
| `next <ep>` | 当前工序 + 门禁状态 |
| `guide [<ep>] [--stage] [--path]` | 打开当前工序的创作引导 |
| `check <ep>` | 跑当前工序自动检查 |
| `attest <ep> <ID> --note [--by ai\|owner]` | 记录签核；AI 自检用 `--by ai`，owner 须在用户确认后记录 |
| `approve <ep> brief\|script\|shots --note "依据"` | 记录用户对方案/剧本/镜头的确认（用户确认后由 AI 执行，锁定内容摘要） |
| `advance <ep>` | 门禁通过后推进 |
| `scaffold <ep>` | 按分镜表补建镜头目录 |

| `install --target [--host] [--prune] [--dry-run]` | 按宿主安装到项目（auto 自动检测） |

## 安装到项目

studio-flow 是「项目内插件」：不需要宿主插件市场，也不依赖 Node 或插件 SDK。

```bash
# 一次性：把本仓库根加入 PATH（Windows 也可直接用 studio-flow.cmd）
studio-flow init                  # 在当前目录安装，自动识别宿主
studio-flow init --host codex     # 指定宿主
studio-flow init E:/你的视频项目    # 指定目录
```

`studio-flow` 即 `studio/tools/sf.py` 的启动器；`init` 是 `install` 的简写（默认当前目录、`--host auto`）。完整参数：

```bash
studio-flow init --force --prune          # 覆盖框架文件，并清理旧宿主文件
studio-flow init --with-example           # 带示例系列
studio-flow init --dry-run                # 预览
studio-flow install --target "E:/..." --host all   # 等价完整写法
```

支持 `codex / kimi-code / opencode / zcode / qoder / claude-code / cursor / generic`。每个宿主的投放位置（技能目录、命令目录、插件清单、规则文件）登记在 `studio/plugins/hosts.json`；安装只投当前宿主的文件，并写清单 `.studio-flow/install.json`。换宿主机重装加 `--prune` 清理旧宿主专属文件（共用技能目录保留）。`studio/plugins/` 是安装器资产，不投放进项目。详见 [docs/install.md](docs/install.md)。

## 技能与工具

**AI 协作技能**（按工序组划分）：

| 技能 | 覆盖 | 用途 |
|---|---|---|
| `studio-flow` | 全部 | 路由、门禁、命令 |
| `studio-planning` | brief、script | 对标拆解、钩子、台词镜头化 |
| `studio-visual` | board、assets | 分镜、资产卡、提示词、一致性 |
| `studio-voice-shots` | audio、music、shots | 声音模式、声线、口型、抽卡 |

**工具链**分两类：**生成类（出图/出视频/口型）以第三方 API 优先**，本地开源兜底；**配音/配乐等（tts/music-gen）同样先计划后调用**，候选在 `capabilities.json` 按 `auto_order` 探活自动选（Voicebox 与 CosyVoice2 并列首选）。供应商评分与预算在 `studio/providers.json`，能力注册表在 `studio/capabilities.json`，调用前先 `./studio/run env`。说明见 [provider-spec](studio/spec/provider-spec.md) 与 [toolchain-spec](studio/spec/toolchain-spec.md)。

## 依赖

- Python 3.10+（仅标准库）
- `ffprobe` 可选：装了才检查导出成片与音轨时长，没装自动 SKIP
- `ffmpeg` 可选：样本清洗、48kHz 转码与响度检查
- `demucs` 可选：`run voice --separate` 分离人声去 BGM（`python -m pip install --user demucs`）

## 约定

- 本仓库所有文本产物使用简体中文、UTF-8。
- 视频/音频大文件不入 git，见 `.gitignore`；参考图与文本工程入库。
- 示例在 `series/_example/`，不要在上面做正片。

## 发版（CI/CD）

本仓库用 GitHub Actions：`.github/workflows/ci.yml` 在每次 push / PR 上跑 `npm run release:check`（单测 + 打包内容校验 + 版本一致性），Windows 与 Ubuntu 各一遍，Node 24 / Python 3.13 另跑兼容任务。

发版三步：

```bash
# 1. 改版本（package.json 与 studio/plugins/manifest.json 必须一致）
npm version 0.0.1 --no-git-tag-version
git commit -am "release: v0.0.1"

# 2. 打 tag 并推送，CI 通过后 publish.yml 自动发 npm 与 GitHub Release
git tag v0.0.1 && git push origin main v0.0.1
```

`publish.yml` 校验 tag = `v<package.version>`、模板版本一致、工作区干净，再用 npm Trusted Publishing（OIDC，无需 `NPM_TOKEN`）发布；已发布的版本自动跳过。补发事故版本可手动触发 `workflow_dispatch` 并填已有 tag。

## 许可

私人项目，未授权不对外分发。
