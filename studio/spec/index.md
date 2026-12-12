# 规范索引

本目录是硬规范。执行顺序：**用户指令 > 本目录 spec > gates 清单 > 管线定义 > templates**。

| 文件 | 管什么 | 何时必读 |
|---|---|---|
| `visual-spec.md` | 人物/场景/道具一致性、画幅帧率、运镜、调色 | 建资产卡、写提示词、生成任何镜头前 |
| `motion-spec.md` | 动效分层、机位语法、转场库、动效字幕、节奏、验收 | 排分镜、写程序化镜头提示词、剪辑前 |
| `materials-spec.md` | 外部素材许可白名单、sources.csv 台账、b-roll 使用规则 | 素材检索/下载、混剪、发布前合规复核 |
| `audio-spec.md` | 声线卡、口型规则、响度、BGM | 配音、对口型、混音前 |
| `prompt-spec.md` | 结构化提示词公式、短剧分节提示、参数锁、take 记录 | 每次生图/生视频前 |
| `drama-spec.md` | 短剧剧作、角色设定图、轴线与正反打、生成前检查、图生视频验收、成本 | 写短剧剧本、排对话戏、生成与验收镜头前 |
| `naming-spec.md` | 系列/集/镜/资产/文件的命名 | 新建任何文件前 |
| `provider-spec.md` | 第三方供应商选择维度、预算记账、审计、密钥、合规、演练模式 | 选 API 供应商、记账、审计前 |
| `toolchain-spec.md` | 工具链原则、能力矩阵、本机策略、调用模板、记录规范 | 定工具计划、调用本地工具前 |
| `platform-spec.md` | 抖音发布合规、AIGC 标识、版权 | 发布前 |

## 工序与管线的硬约束

1. 工序池顺序固定：`brief → script → board → assets → audio/music → shots → edit → review → publish → archive`。
2. **audio/music 必须早于 shots**，任何管线不得调换。
3. 管线只能从工序池裁剪，不能发明新工序；新增工序须同时改 `sf.py` 与本文。
4. 管线定义在 `studio/pipelines/*.json`；建集时快照进 `episode.json`，之后以快照为准。

## 不变量（任何管线都不得违反）

1. 镜头引用资产 ID，不重新描述外貌。
2. 先音频后画面。
3. 单镜 ≤ 6 秒，运镜只做微动；程序化渲染按 `motion-spec.md` 保证每镜有运动层。
4. 每镜记录 prompt + take + 废片原因。
5. 发布必勾 AIGC 标识。
6. 真人声音必须书面授权。
7. 事实必须核验，不确定不写。
8. 外部素材必须许可白名单 + `footage/sources.csv` 逐文件留痕。
9. TTS 工具与声线档案必须锁定：同集一个 `tool`，声线卡机器参数与 `locks.toolchain.tts` 一致；参考样本须干净（无 BGM、3–30s），台词文本须与已生成音频一致（hash）。
10. 短剧/多角色内容遵守 [drama-spec](drama-spec.md)：对话戏按轴线与正反打排镜；生成前过 `shots.precheck`（模型/风格/参考/锚点一致），生成后每镜有 `## 验收` 记录，`结论：通过` 才可推进。
