# 安装到项目（多宿主插件）

studio-flow 是「项目内插件」：核心是 `studio/`（执行器 + 管线 + 规范 + 引导 + 门禁）、`AGENTS.md` 守则区块，以及按宿主投放的技能/命令目录。不需要宿主插件市场，也不依赖 Node 或插件 SDK——任何能读文件、跑 shell 的 harness 都能用。

## 一条命令

在 **studio-flow 源仓库** 执行（安装器资产 `studio/plugins/` 不随项目投放，项目内不能再分发）。建议把源仓库根加入 PATH，之后任意目录可用：

```bash
sf init                  # 在当前目录安装，自动识别宿主
sf init --host codex     # 指定宿主
sf init E:/你的视频项目    # 指定目录
```

`studio-flow`（Windows 用 `studio-flow.cmd`）是仓库根启动器，`sf` / `sf.cmd` 是同一入口的短命令；`init` 是 `install` 的简写，默认当前目录、`--host auto`。完整写法：

```bash
# auto：按项目里的宿主目录自动识别（.codex / .kimi-code / .opencode / .zcode / .qoder / .claude / .cursor）
./studio/run install --target "E:/你的视频项目"

# 指定宿主
./studio/run install --target "E:/你的视频项目" --host codex
./studio/run install --target "E:/你的视频项目" --host kimi-code
./studio/run install --target "E:/你的视频项目" --host opencode
./studio/run install --target "E:/你的视频项目" --host zcode
./studio/run install --target "E:/你的视频项目" --host qoder
./studio/run install --target "E:/你的视频项目" --host claude-code
./studio/run install --target "E:/你的视频项目" --host cursor
./studio/run install --target "E:/你的视频项目" --host generic   # 无宿主目录时
./studio/run install --target "E:/你的视频项目" --host all       # 全部宿主
```

参数：`--dry-run` 预览；`--force` 覆盖框架文件（不动 `series/`、`assets/`）；`--prune` 清理上一次安装中当前宿主不再需要的文件；`--with-example` 复制示例系列。

## 每个宿主投放什么

| 宿主 | 守则 | 技能 | 命令 | 插件清单 |
|---|---|---|---|---|
| codex | AGENTS.md 区块 | `.agents/skills` | — | `.codex-plugin/plugin.json` |
| kimi-code | AGENTS.md 区块 | `.agents/skills` | — | `.kimi-plugin/plugin.json` |
| opencode | AGENTS.md 区块 | `.agents/skills` | `.opencode/commands/*.md` | — |
| zcode | AGENTS.md 区块 | `.agents/skills` | — | `.zcode-plugin/plugin.json` |
| qoder | AGENTS.md 区块 | `.agents/skills` | — | `.qoder-plugin/plugin.json` |
| claude-code | AGENTS.md + `CLAUDE.md` 引用 | `.claude/skills` | `.claude/commands/*.md` | `.claude-plugin/plugin.json` |
| cursor | AGENTS.md 区块 + `.cursor/rules/studio-flow.mdc` | —（规则常驻） | — | — |
| generic | AGENTS.md 区块 | `.agents/skills` | — | — |

投放位置登记在 `studio/plugins/hosts.json`。codex / kimi-code / opencode / zcode 读取项目 `.agents/skills` 的行为与 cowork-flow 的宿主探针结论一致（见该仓库 host-assets.json 的 skillDiscovery evidence）。

技能源在 `studio/skills/`（随 npm 包分发），安装时复制到目标项目的 `skillsRoot`。本仓库根部的 `.agents/skills/` 是 `npm run sync:skills` 按需生成的本地副本（已加入 `.gitignore`，不入库），只用于让本仓库自身被宿主识别；改技能只改 `studio/skills/`，`npm run check:skills`（已并入 `release:check`）在副本存在时校验两份一致。

## 只装用得到的

- 框架核心 `studio/` 投放（执行器、管线、规范、引导、门禁都供 AI 读取）；**安装器资产 `studio/plugins/` 不投放**。
- 只投当前宿主的文件；未选宿主不会留下目录。
- `series/_example` 只在 `--with-example` 时复制。
- 每次安装写清单 `.studio-flow/install.json`（版本、宿主、投放文件）。换宿主机重装时加 `--prune`，会删除旧宿主专属文件（如 `.codex-plugin/`），共用目录（`.agents/skills`）检测后保留。

## 同步已安装项目

在项目目录执行（只覆盖 `studio/` 框架文件，`series/` 与 `assets/` 不受影响；宿主沿用安装记录）：

```bash
sf sync
sf sync --dry-run    # 只看会改哪些文件
```

`sf version` 会读安装记录，显示项目框架版本；落后于当前 CLI 时输出 `[WARN]` 并提示 `sf sync`。

`sf init`（不带 `--force`）只更新技能、命令与 `AGENTS.md` 守则区块，`studio/` 保持旧版。安装记录 `.studio-flow/install.json` 里 `version` 是最近一次执行版本，`frameworkVersion` 是 `studio/` 实际版本。

## 可选：会话状态注入

`studio/hosts/state.sh`（Windows 用 `state.cmd`）打印 `./studio/run status` 输出，供宿主 SessionStart / UserPromptSubmit hook 注入。按各宿主 hook 配置为准，例如：

```json
{ "hooks": [ { "type": "command", "command": "sh studio/hosts/state.sh" } ] }
```

不配置也不影响流程，AI 会主动 `./studio/run next`。

## 插件清单（宿主市场分发用）

`studio/plugins/manifests/<宿主>/` 是各宿主的插件描述文件（`plugin.json`，安装时渲染版本号）。项目级安装已覆盖全部功能；如需走宿主插件市场（如 ZCode marketplace、Kimi plugin registry）分发，用这些清单打包。
