# 第三方 API 供应商规范

出图与出视频按 **API 优先**：模型能力交给第三方平台，仓库只负责选择、记账与审计。
机器可读注册表：[studio/providers.json](../providers.json)；密钥只走环境变量。

## 一、选择维度（沿用供应商打分思路）

| 维度 | 权重 | 看什么 |
|---|---|---|
| `fit` 匹配度 | 0.25 | 是否支持所需能力、单次时长、参考素材、首尾帧 |
| `quality` 质量 | 0.20 | 画面/运动质量、废片率 |
| `cost` 成本 | 0.20 | 单位产出成本，越便宜越高分 |
| `speed` 速度 | 0.15 | 排队与生成速度 |
| `chinese` 中文 | 0.10 | 中文提示词理解 |
| `consistency` 一致性 | 0.10 | 角色/场景一致性、口型支持 |

权重在 `providers.json.policy.weights`，分数在 `providers[*].scores`，都按实测和最新价格更新。

## 二、选择与记录

```bash
./studio/run providers                          # 看全部供应商与评分
./studio/run pick --capability image2video      # 加权推荐（不写集）
./studio/run pick <ep> --capability image2video # 推荐并写入 locks.toolchain
```

选择结果写入 `episode.json.locks.toolchain.<capability>`：供应商、模型、当日、得分。
**同一集不中途换供应商**；必须换时重跑该能力已产出的镜头并做一致性抽检。

`providers.json` 中可用 `video_profiles` 针对具体模型版本记录官方输入模式、参考数量、时长/分辨率、音频和负向字段、提示写法及价格口径，并保存核验日期和来源。未核实的字段保持未知，不能从同品牌其他模型推断。运行 `./studio/run guide <ep>` 会把当前计划/锁定版本翻译成具体镜头设计建议。初始评分只是全局起点，按同系列真实 take 和账单复盘，样本不足时不自动调权重。

## 三、预算与记账

每集有预算上限（`episode.json.budget.credits`，单位自定义为 credits）：

```bash
./studio/run spend <ep> --capability image2video --provider jimeng --credits 20 --model "Seedance 2.x" --note "4 镜各 5 积分"
```

- 每次调用记一条台账到 `episode.json.tool_calls`，累计到 `metrics.credits`
- 超过上限：记录后警告并退出码 1；确认要继续时加 `--force`
- `./studio/run calls <ep>` 查看台账

## 四、审计要求

- `shots` 工序（`provider_policy=api`）要求至少一条生成调用台账，否则 `shots.calls` FAIL
- 台账包含：时间、能力、供应商、模型、credits、备注
- `review.md` 记录本集总花费；发布后与数据一起回填 `metrics`

## 五、密钥管理

- 只使用环境变量，变量名在 `providers.json` 的 `auth_env` 声明（如 `JIMENG_API_KEY`）
- **不把密钥写进仓库、不打印密钥值**；`./studio/run env` 只显示"已配置/未配置"
- 换 key 只改环境变量，不改仓库

## 六、演练模式（无 API 验证流程）

没有可用 API 时，流程仍可完整验证：

```bash
./studio/run mock <ep>     # audio/shots/edit 工序补占位文件
```

- 占位文件名含 `.mock.`，台账记 `provider=mock, credits=0`，不污染预算
- `edit` 阶段自动跳过成片参数与音轨校验
- `publish` 阶段 `publish.mock-assets` 强制拦截，防止演练片误发
- 文本/资产工序不造占位，按模板填真实内容（不依赖 API）

## 八、本地兜底

断网、预算用完或需要完全可控时，切换到 `local-comfy`（ComfyUI）。本地模型清单与安装见 `capabilities.json`；切换后同样走 `pick` 与 `spend` 记录，保持审计一致。
