# 规范索引

本目录是硬规范。执行顺序：**用户指令 > 本目录 spec > gates 清单 > 管线定义 > templates**。

| 文件 | 管什么 | 何时必读 |
|---|---|---|
| `visual-spec.md` | 人物/场景/道具一致性、画幅帧率、运镜、调色 | 建资产卡、写提示词、生成任何镜头前 |
| `audio-spec.md` | 声线卡、口型规则、响度、BGM | 配音、对口型、混音前 |
| `prompt-spec.md` | 结构化提示词公式、参数锁、take 记录 | 每次生图/生视频前 |
| `naming-spec.md` | 系列/集/镜/资产/文件的命名 | 新建任何文件前 |
| `platform-spec.md` | 抖音发布合规、AIGC 标识、版权 | 发布前 |

## 工序与管线的硬约束

1. 工序池顺序固定：`brief → script → board → assets → audio/music → shots → edit → review → publish → archive`。
2. **audio/music 必须早于 shots**，任何管线不得调换。
3. 管线只能从工序池裁剪，不能发明新工序；新增工序须同时改 `sf.py` 与本文。
4. 管线定义在 `studio/pipelines/*.json`；建集时快照进 `episode.json`，之后以快照为准。

## 不变量（任何管线都不得违反）

1. 镜头引用资产 ID，不重新描述外貌。
2. 先音频后画面。
3. 单镜 ≤ 6 秒，运镜只做微动。
4. 每镜记录 prompt + take + 废片原因。
5. 发布必勾 AIGC 标识。
6. 真人声音必须书面授权。
7. 事实必须核验，不确定不写。
