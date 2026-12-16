# 更新日志

## 0.0.9

- **执行器模块化**：将 `studio/tools/sf.py` 拆为 CLI 入口与 `studio/tools/studio_flow/` 模块包，按工作流、门禁、工具链、创作指导、学习复盘等职责组织；命令行为保持兼容，新增 `return` 命令与 `guide` 的集上下文输出。
- **上下文创作指导**：`guide <ep>` 结合当前草稿、工具计划与模型版本、系列历史 take 生成阶段专属编导单。`brief` 先发散三个真正不同的方向再收敛；`script` 先写可见变化和可拍事件链；`board` 分开主体表演与摄影机运动、按镜头存在理由设计并标出高风险试片候选；`shots` 引导低档试片与逐 take 单变量调整；`review` 用独立观众复述、逐镜定位和返修单推进。
- **take 记录与系列复盘**：从镜头卡 `## take 记录` 汇总成片与废片，按身份漂移、动作未完成、形变穿模、镜头失控、口型声音、构图光影等原因归因，并汇总本集与同系列历史；样本不足时不自动输出模型排名或调整权重。
- **模型能力档案与工具计划**：`providers.json` 将即梦默认视频模型更新为 `doubao-seedance-2-5-260628`，补充 Seedance 2.5、Seedance 2.0 与 MiniMax-Hailuo-2.3 的核验档案（输入方式、参考上限、时长/分辨率、原生音频、约束与计价口径）；未核验字段显式标明待核实。已确认或草稿工具计划优先于历史锁和全局评分，历史锁定模型不因默认模型升级而漂移。
- **质量门禁与返修闭环**：`brief` 要求钩子、目标、差异点及创作方案五项具有实质内容；`precheck` 增加计划与锁定供应商一致性、逐图用途、文件存在与资产锚点检查；`review.current` / `review.pass` 检查返修后的新导出与新报告；`return <ep> edit --note` 仅允许审片失败后退回剪辑，并使旧签核及旧 PASS 失效。审片只认独立的 `结论：pass` / `结论：fail` 行。
- **文档与测试同步**：同步 8 条管线、规范、引导、门禁、模板、技能与 README；新增与调整 33 项测试，发布门禁共 88 项测试通过。

## 0.0.8

- 新增 `run pipelines` 命令：列出全部管线的工序、说明与默认规格，支持 `--json`；`new --pipeline` 帮助同步更新。
- 新增 `anime` 管线（全 3D 动漫制作）：Blender 建模→绑定→布局→动画→灯光→渲染→摄影合成，默认 24fps；工序池扩展 `model/rig/layout/animate/light/render`，新增对应自动检查与 3D 镜头模板。
- 新增 `3d` 能力（Blender 4.x，bpy + CLI，EEVEE 优先）与工具计划支持：`plan --set 3d=local:blender --set render=local:ffmpeg`；`capabilities.json` / `toolchain-spec` / `tool-plan` 同步。
- 新增规范 `studio/spec/anime-spec.md`：建模预算与命名、绑定/表情/viseme、布局焦距表与轴线、动画口型顺序、灯光色彩脚本、渲染通道与摄影合成、8 项验收；`spec/index.md` 工序池与不变量更新（3D 镜头不受"只做微动"约束，单镜 ≤6 秒仍适用）。
- 新增引导 `11-model`…`16-render` 与门禁 `11-model`…`16-render`；`anime` 管线的镜头清单确认落在 `layout` 工序（`approve shots`），`<!-- 布局锁定 -->` 之后的内容不纳入确认摘要。
- 模板：新增 `shot-3d.md`；`character-card` 增加「3D 建模 / 绑定」节，`scene-card` 增加「3D 场景」节，`style-card` 增加「3D 渲染风格」节。
- 建集支持管线可选字段 `default_fps`、`dirs`、`shot_template`；`run mock` 支持 `animate/render` 占位；`.gitignore` 忽略 3D 渲染缓存与 `.blend1` 备份。
- 文档同步：AGENTS 工序表/先声音后画面/生成红线/工具选择、README 与 `pipelines/README` 管线表与工序池。
- 测试：新增 `anime` 管线建集、3D 模板 scaffold、工具计划与门禁冒烟用例。

## 0.0.7

- 新增《镜头语言规范》`studio/spec/shot-language-spec.md`：景别、机位角度、焦段透视、构图、布光、运镜语义、剪辑衔接与 AI 生成友好度分级。
- 分镜表新增 `angle` / `lens` / `composition` / `lighting` / `pov` 可选列；模板、示例集与排镜引导同步填写。
- 新增门禁 `board.language`：启用新列时校验逐镜填写、≥4 镜景别 ≥3 种、≥3 镜角度 ≥2 种、不连续 3 镜同景别；旧表无这些列时 SKIP。

## 0.0.6

- 新增 `sync` 命令：按 `.studio-flow/install.json` 记录的宿主同步框架文件，保留 `series/`、`assets/`；`--dry-run` 只预览。`sf version` 新增 `--path`，读取项目安装记录并显示 `frameworkVersion`，落后时提示 `sf sync`。
- 移除流程中的版权/授权/事实核验环节：删除 `studio/spec/materials-spec.md` 与 `studio/templates/sources.csv`；`fetch` 只负责检索、下载与记账，不再写来源台账。
- 删除门禁 `assets.footage-sources`、`assets.footage-license`、`publish.footage-license`、`publish.music`、`publish.aigc`、`script.attest-facts`、`publish.attest-platform`、`assets.attest-footage`；`audio.voice-lock` 不再要求授权行。
- `publish` 字段精简为 `title` / `topics` / `cover`；`voice` 命令移除 `--authorization`。
- 规范、引导、技能、示例集与打包白名单同步清理相关条目。

## 0.0.5

- 已安装项目升级：`sf init --force` 覆盖 `studio/` 框架文件（保留 `series/`、`assets/`）；不带 `--force` 时若检测到版本差异会输出 `[WARN]` 提示，`install.json` 新增 `frameworkVersion` 记录 `studio/` 实际版本。
- 新增 `version` / `upgrade` 命令：`sf version` 显示版本、Python 与安装方式（npm 全局 / 源码仓库）；`sf upgrade` 检查 npm 最新版并执行全局升级，`--check` 只看不装，均支持 `--json`。
- 仓库根新增 `sf` / `sf.cmd` 短启动器（与 npm 全局的 `sf` 一致，委托 `studio/run`）；README 与 `docs/install.md` 文档化 `sf` 短别名与升级用法。

## 0.0.4

- `.agents/skills/` 不再入库：改为本地 `npm run sync:skills` 按需生成并加入 `.gitignore`；`check:skills` 在副本未生成时跳过，生成后仍校验与 `studio/skills/` 一致。
- 文档与技能打磨：修复 `sf.py` 生成的守则里指向不存在的 `studio/AGENTS.md`（改为项目根 `AGENTS.md`）；`AGENTS.md` 章节编号 2.5 改回 2.4；`spec/index.md` 补全 `provider-spec` 与 `toolchain-spec`；README 修正 `--json` 列表、`assets`/归档说明与发版顺序；统一 CLI 写法为 `./studio/run` 并修正技能 description 的「本仓库」限定与术语（抽卡 → 多 take 筛选）。
- 启动器统一：根 `studio-flow` / `studio-flow.cmd` 改为委托 `studio/run` / `studio/run.cmd`，复用同一套 Python 3.10+ 发现；修复 `studio/run`、`studio-flow`、`studio/hosts/state.sh` 缺失的 git 执行位。

## 0.0.3

- 技能源迁入 `studio/skills/`（随 npm 包分发）；仓库根的 `.agents/skills/` 改为同步副本，只供本仓库自身被宿主识别，不再进包。新增 `npm run sync:skills` 与 `npm run check:skills`（已并入 `release:check`），防止源与副本漂移。
- `.gitignore` 忽略 `.idea/`、`*.iml`；`npm run release` 提示补充「先推 main 再推 tag」的顺序。

## 0.0.2

- npm 包名迁移到 `@fishlikewater/studio-flow`：原名 `studio-flow` 与既有包 `studioflow` 相似被 npm 拒绝；全局命令仍是 `studio-flow` / `sf`。
- 发布流程切换为 GitHub Actions：推送 `v*` tag 触发 CI，校验通过后由 Trusted Publishing（`NPM_TOKEN` 兜底）发布 npm 并自动创建 GitHub Release。0.0.1 为本地手动发布，0.0.2 起由 CI 发布。

## 0.0.1

- 新增 `studio/spec/drama-spec.md`（短剧/漫剧规范）：剧作改编与故事骨架、四锚点与角色设定图、轴线/正反打/景别递进、图生视频验收 8 项、成本与模型选择；`spec/index.md` 增加对应不变量。
- 新增门禁 `shots.precheck`（drama 专属）与 `./studio/run precheck <ep>`：生成前检查模型与锁定一致、各镜风格前缀一致、参考图/用途/seed 齐全、资产卡锚点与参考图就位；不 PASS 不出片。
- 新增门禁 `shots.acceptance`（drama 专属）：每镜 `prompt.md` 必须含 `## 验收` 且 `结论：通过`；`drama.json` 快照新增 `extra_checks.shots`，仅影响新建集。
- `prompt-spec` 增加第九节「短剧分节提示」（风格/光线/镜头/人物/动作/台词/环境音）与参考图编号规则；`visual-spec` 增加短剧角色设定图、表情表、服化拆解、多角色同框与 `style-*` 风格预设。
- 引导补强：`01-brief` 增加商业目标/预算/试点；`02-script` 增加改编授权与故事骨架、集尾钩子；`03-board` 增加调度与对话覆盖；`04-assets` 增加四锚点/风格卡/反推提示词；`07-shots` 增加参考编排/试生成/逐镜验收；`08-edit` 增加电平/字幕/调色/声音分层；`05-audio` 增加表演标注与方言一致性。
- 模板：`brief.md` 增加「商业目标与预算」（`brief.size` 上限同步放宽到 1000 字）；`script.md` 语速基线修正为 3.2 字/秒并增加故事骨架/集尾钩子；`character-card.md` 增加身份/关系/服化拆解/表情表/四锚点/角色风格；`shot-prompt.md` 增加参考图表与 `## 验收`；新增 `style-card.md`；`voice-card.md` 增加方言口音。
- 修正 `studio-planning` 技能与剧本模板中 4.2 字/秒的旧基线（代码与门禁为 3.2）。
- 文档同步：gates 02/03/04/05/07/08、`pipelines/README.md`、AGENTS 生成红线、README 管线表。
- 测试：新增 `shots.precheck` 五条用例（通过/缺风格/风格不一致/参考无用途/未锁定）与 `shots.acceptance` 三条用例（缺验收/模板占位/通过）。
- 配音接入 Voicebox（开源本地语音工作室）：`capabilities.json` 的 `tts` 增加 `auto_order`（voicebox → cosyvoice2 → gpt-sovits → edge-tts）与条目级探活（HTTP `/health` + 本地命令），与 CosyVoice2 并列首选、按可用性自动选。
- 新增 `run tts <ep>`：按 `audio.csv` 逐句调用 Voicebox REST，落地 48kHz wav、ffprobe 回填 `dur_s`、写调用台账与 `locks.tts`/`locks.toolchain.tts`；服务不可达或声线缺 `profile_id` 时明确失败，不假装成功。
- 工具选择统一入口：`plan`/`pick` 覆盖 `tts` 与 `music-gen`（本地候选来自 capabilities 并探活）；计划所需能力按管线与 `audio_mode` 动态决定（native-av/source-audio/music 不要求 tts）。存量集若仍在 `brief` 阶段，需补选 `tts` 并重新确认。
- 声线卡机器可读：卡末 JSON 参数块（tool/profile_id/engine/model/language/seed）；新增 `audio.voice-lock` 校验同集工具唯一、与锁定一致、`profile_id` 与授权说明齐全。
- 新增 `run voice <ep>`（assets 工序）：从参考样本一键完成清洗（可选 demucs 分离/RNNoise/ffmpeg 降噪）、`/transcribe` 取逐字稿、建 Voicebox profile、上传样本并写声线卡；样本 3–30s（建议 5–15s）、噪声底 > -42 dB 直接拦，避免 BGM 被克隆成杂音。
- 新增门禁 `audio.voice-sample`（样本存在/时长/背景声）；`audio.text-hash` 校验 `audio.csv` 文本与已生成音频一致。
- `run tts` 文本变更自动失效：按 sha256 记录每段文本，改词后重跑自动 `[REGEN]`，不再因文件存在而跳过旧音频。
- Voicebox 异步契约修复：按 `/generate/{id}/status`（SSE）与 `/audio/{id}` 取音频，不再依赖不稳定的 `/history`，避免单句 180s 长等待。
- 门禁修复：`run mock` 在 audio 工序生成 `.mock.wav`，`audio.files` 将其视为演练占位（SKIP），不再与空壳拦截冲突；`audio.durations` 容差统一为 ±20%；`edit.loudness` 对齐规范（-14±2 LUFS、峰值 ≤ -1 dBTP）；修复 `shots.dirs` 重复输出。
- 旧集迁移：`episode.json` 增加 `schema: 2`；新增 `run migrate <ep>` 补齐旧字段（不覆盖已有），三个示例集与 `audio.csv` 已同步（wav、native-av 空 file 列）。
- 文档一致性：补齐 `pipelines/README.md` 的 `graphic`；`audio-spec`/`toolchain-spec`/`tool-plan`/gates/guides/skills/README/AGENTS 同步 TTS 工具与锁定规则。
- 跨机器通用：`studio/run` / `run.cmd` 与 npm 启动器统一做 Python 解释器发现（`STUDIO_FLOW_PYTHON` → `python3` → `python` → `py -3`）；capabilities 探活支持 `{python}` 占位并由执行器替换为当前解释器。
- 工具地址去硬编码：Voicebox 的 `base_url` 移入 capabilities 条目，优先级为 `--base-url` → 环境变量 → 注册表 → 内置默认；引擎/模型枚举从运行中的 `/openapi.json` 动态读取，失败时回退并交由服务端校验。
- 通用 TTS 协议：`run tts` 新增 OpenAI 兼容 `/v1/audio/speech` 路径（`--api openai`，`provider=openai-compatible`），任何兼容本地/云端服务可接入。
- 测试：新增 HTTP 探活、tts 计划、mock 闭环、声线卡解析与锁定、Voicebox 异步桩服务端到端、OpenAI 兼容端到端、服务不可达、旧集迁移、文本变更重生成、旧音频 hash 收养、`run voice` 建档写卡、样本背景声门禁等用例（共 31 项）。

### 初始功能

- 外部素材：`stock-video`/`stock-image` 能力与 `run fetch`（Pexels/Pixabay/Openverse；OpenMontage 可作检索入口），候选确认后下载并自动写 `footage/sources.csv`（来源/作者/许可/hash，credits 0）；门禁新增 `assets.footage-sources`、`assets.footage-license`、`publish.footage-license`，外规见 `materials-spec`。
- 动效系统：`motion-spec`（五层运动、机位语法、转场库、动效字幕、节奏与验收）、`render-kit` 组件（MotionCamera/Parallax/KineticCaption/SceneTransition/Ambient）；分镜表新增 `fx`/`transition` 列，门禁新增 `board.motion` 与 `shots.motion`，拦"整片一种运镜、字幕整段静态"。
- `approve` 不再阻塞等待确认码（PTY 下也不卡住）：对话确认后直接落盘锁定摘要，可选 `--terminal` 标记本人终端确认。
- 新增 `graphic` 图形化口播管线（brief → script → assets → audio → shots → edit → review → publish）。
- 人机分工：`brief` / `script` / `shots` 三处方案必须先经用户确认，`approve` 记录确认落盘并锁定内容摘要（SHA-256），内容或输出规格改动即失效。
- 输出规格成为一等公民：`new --size 1080x1920 --fps 30`、`output <ep> --size --fps`，`brief.output` 与 `edit` 门禁校验分辨率/帧率/时长。
- 门禁加固：剧本时长下限、配音文件有效性（空壳拦截）与实测时长偏差、剪辑响度（LUFS/TP）、发布导出文件校验。
- 多宿主插件安装器：`init` / `install` 支持 codex / zcode / kimi-code / opencode / qoder / claude-code / cursor / generic，按宿主只投放使用中的文件，`.studio-flow/install.json` 记录安装，`--prune` 清理旧宿主文件。
- npm 包 `studio-flow`：`bin/studio-flow.js` 启动器、`pack:check` 打包内容校验、`release:check` 发布门禁。
- GitHub Actions：`ci.yml`（Ubuntu + Windows，3.10；Node 20/24 兼容）与 `publish.yml`（tag 触发、来源校验、npm Trusted Publishing、自动 GitHub Release）。
