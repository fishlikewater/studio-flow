# 规范索引

本目录是硬规范。执行顺序：**用户指令 > 本目录 spec > gates 清单 > 管线定义 > templates**。

| 文件 | 管什么 | 何时必读 |
|---|---|---|
| `visual-spec.md` | 人物/场景/道具一致性、画幅帧率、运镜边界、调色 | 建资产卡、写提示词、生成任何镜头前 |
| `shot-language-spec.md` | 景别、机位角度、焦段透视、构图、布光、剪辑衔接、AI 友好度 | 排分镜、定镜头语言前 |
| `motion-spec.md` | 动效分层、机位语法、转场库、动效字幕、节奏、验收 | 排分镜、写程序化镜头提示词、剪辑前 |
| `audio-spec.md` | 声线卡、口型规则、响度、BGM | 配音、对口型、混音前 |
| `prompt-spec.md` | 结构化提示词公式、短剧分节提示、参数锁、take 记录 | 每次生图/生视频前 |
| `drama-spec.md` | 短剧剧作、角色设定图、轴线与正反打、生成前检查、图生视频验收、成本 | 写短剧剧本、排对话戏、生成与验收镜头前 |
| `anime-spec.md` | 全 3D 动漫线：建模/绑定/布局/动画/灯光/渲染/摄影合成规范与验收 | anime 管线；或任何 3D 镜头前 |
| `naming-spec.md` | 系列/集/镜/资产/文件的命名 | 新建任何文件前 |
| `provider-spec.md` | 第三方供应商选择维度、预算记账、审计、密钥、演练模式 | 选 API 供应商、记账、审计前 |
| `toolchain-spec.md` | 工具链原则、能力矩阵、本机策略、调用模板、记录规范 | 定工具计划、调用本地工具前 |
| `platform-spec.md` | 抖音发布要求：画幅时长、封面标题、话题合集、发布物料清单 | 发布前 |

## 工序与管线的硬约束

1. 工序池顺序固定：`brief → script → board → assets → audio/music → model/rig/layout/animate/light/render（3D 线）/ shots（AI 生成线）→ edit → review → publish → archive`。
2. **audio/music 必须早于画面生成工序**（`shots` 与 3D 线的 `layout/animate/light/render`），任何管线不得调换。
3. 管线只能从工序池裁剪，不能发明新工序；新增工序须同时改 `sf.py` 与本文。
4. 管线定义在 `studio/pipelines/*.json`；建集时快照进 `episode.json`，之后以快照为准。
5. `shots`（AI 生成）与 `model→rig→layout→animate→light→render`（3D）是同层的两条画面路线，同一集只走其中一条。

## 不变量（任何管线都不得违反）

1. 镜头引用资产 ID，不重新描述外貌。
2. 先音频后画面。
3. 单镜 ≤ 6 秒；AI 生成镜头运镜只做微动；3D 渲染镜头按 [anime-spec](anime-spec.md) 机位语法（允许真正的 dolly/crane，但不炫技）；程序化图形按 `motion-spec.md` 保证每镜有运动层。
4. 每镜记录 prompt + take + 废片原因。
5. 分镜按 [shot-language-spec](shot-language-spec.md) 填景别/角度/焦段/构图/光位/视点；景别与角度要有变化，台词镜头近景正脸。
6. TTS 工具与声线档案必须锁定：同集一个 `tool`，声线卡机器参数与 `locks.toolchain.tts` 一致；参考样本须干净（无 BGM、3–30s），台词文本须与已生成音频一致（hash）。
7. 短剧/多角色内容遵守 [drama-spec](drama-spec.md)：对话戏按轴线与正反打排镜；生成前过 `shots.precheck`（模型/风格/参考/锚点一致），生成后每镜有 `## 验收` 记录，`结论：通过` 才可推进。
8. 3D 线遵守 [anime-spec](anime-spec.md)：布局经 owner 确认后才开动画；摄影合成参数全片统一；`.blend` 源文件入库、渲染缓存不入库。
9. `brief/script/board/shots/review` 的 `guide <ep>` 按当前草稿、模型档案和同系列真实 take 记录生成阶段性创作提示。自动门禁只验证字段与资产完整性，审片和 owner 确认保留故事、表演与审美判断。
