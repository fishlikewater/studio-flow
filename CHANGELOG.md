# 更新日志

## 1.2.0

- 新增 `graphic` 图形化口播管线（brief → script → assets → audio → shots → edit → review → publish）。
- 人机分工：`brief` / `script` / `shots` 三处方案必须先经用户确认，`approve` 记录确认落盘并锁定内容摘要（SHA-256），内容或输出规格改动即失效。
- 输出规格成为一等公民：`new --size 1080x1920 --fps 30`、`output <ep> --size --fps`，`brief.output` 与 `edit` 门禁校验分辨率/帧率/时长。
- 门禁加固：剧本时长下限、配音文件有效性（空壳拦截）与实测时长偏差、剪辑响度（LUFS/TP）、发布导出文件校验。
- 多宿主插件安装器：`init` / `install` 支持 codex / zcode / kimi-code / opencode / qoder / claude-code / cursor / generic，按宿主只投放使用中的文件，`.studio-flow/install.json` 记录安装，`--prune` 清理旧宿主文件。
- npm 包 `studio-flow`：`bin/studio-flow.js` 启动器、`pack:check` 打包内容校验、`release:check` 发布门禁。
- GitHub Actions：`ci.yml`（Ubuntu + Windows，3.10；Node 20/24 兼容）与 `publish.yml`（tag 触发、来源校验、npm Trusted Publishing、自动 GitHub Release）。
