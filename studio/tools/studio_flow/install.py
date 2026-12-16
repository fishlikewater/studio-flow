"""宿主安装、项目同步、版本查询与升级。"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .core import ROOT, read_text


STUDIO_MARKER_START = "<!-- STUDIO-FLOW:START -->"
STUDIO_MARKER_END = "<!-- STUDIO-FLOW:END -->"


def _ignore_pycache(directory, names):
    return [n for n in names if n == "__pycache__"]


def _write_if_changed(path: Path, content: str, dry: bool) -> str:
    if path.exists() and read_text(path) == content:
        return f"SKIP  {path}"
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return f"{'DRY  ' if dry else 'WRITE'} {path}"


def _copy_tree(src: Path, dst: Path, dry: bool, actions: list, label: str, ignore=None) -> None:
    if not src.exists():
        return
    if dry:
        actions.append(f"DRY   copy {label}")
        return
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=ignore or _ignore_pycache)
    actions.append(f"COPY  {label}")


def _agents_block() -> str:
    return f"""{STUDIO_MARKER_START}
## studio-flow 视频制作流程

本项目使用 studio-flow 管理 AI 视频制作；完整守则见项目根 `AGENTS.md`。

- 进度唯一事实源：`series/**/episodes/*/episode.json`，禁止手改 `status`。
- 每道工序先 `./studio/run next <ep>` 看要点与下一步命令，再 `./studio/run guide <ep>` 看步骤。
- 红线：先声音后画面；生成类走第三方 API 并用 `./studio/run spend` 记账。
- 配音：`./studio/run plan` 锁 `tts`，`./studio/run tts` 逐句合成并记账；声线档案写声线卡机器参数块，同集不换。
- 动效红线：分镜必须写 `motion`/`fx`/`transition`，程序化渲染的每镜 prompt 必须有"## 动效设计"；节奏与转场按 `studio/spec/motion-spec.md`。
- 人机分工（硬性）：brief / script / shots 三处方案必须先让用户确认（对话中回复"确认"或选定方案即可），再由 AI 执行 `./studio/run approve <ep> <section> --note "用户于对话中确认"` 落盘；用户未确认前不得执行 approve、不得以 owner 名义签核。请求确认前原样呈现方案，风格/场景/声音等选择给 2–3 个选项让用户定。
{STUDIO_MARKER_END}
"""


INSTALL_RECORD_DIR = ".studio-flow"
INSTALL_RECORD_FILE = "install.json"
SAFE_PRUNE_PREFIXES = (
    ".agents/skills",
    ".claude/skills",
    ".claude/commands",
    ".opencode/commands",
    ".cursor/rules/studio-flow.mdc",
    ".qoder-plugin",
    ".codex-plugin",
    ".kimi-plugin",
    ".zcode-plugin",
    ".claude-plugin",
)


def _plugins_root() -> Path:
    return ROOT / "studio" / "plugins"


def _load_hosts() -> dict:
    return json.loads(read_text(_plugins_root() / "hosts.json"))["hosts"]


def _plugin_meta() -> dict:
    manifest = _plugins_root() / "manifest.json"
    if manifest.is_file():
        return json.loads(read_text(manifest))
    # 项目内只投放执行器，框架版本取安装时写入的记录。
    record = _project_record(ROOT) or {}
    version = record.get("frameworkVersion") or record.get("version")
    if not version:
        sys.exit("[FAIL] 缺少安装版本记录，请在项目根目录执行全局 sf init")
    return {"version": version}


def _detect_hosts(target: Path) -> list:
    hits = []
    for hid, cfg in _load_hosts().items():
        if hid == "generic":
            continue
        if any((target / probe).exists() for probe in cfg.get("detectAny", [])):
            hits.append(hid)
    return hits


def _resolve_hosts(arg: str, target: Path) -> list:
    hosts = _load_hosts()
    if arg == "all":
        return list(hosts.keys())
    if "," in arg:
        wanted = [x.strip() for x in arg.split(",") if x.strip()]
        unknown = [x for x in wanted if x not in hosts]
        if unknown:
            sys.exit(f"[FAIL] 未知 host：{', '.join(unknown)}；可选：{', '.join(hosts)}")
        return wanted
    if arg == "auto":
        hits = _detect_hosts(target)
        if not hits:
            print("[INFO] 未检测到宿主目录，按 generic 安装（AGENTS.md + .agents/skills）")
            return ["generic"]
        print(f"[INFO] 检测到宿主：{', '.join(hits)}")
        return hits
    if arg not in hosts:
        sys.exit(f"[FAIL] 未知 host：{arg}；可选：{', '.join(hosts)}")
    return [arg]


def _host_artifacts(cfg: dict) -> list:
    arts = []
    if cfg.get("skillsRoot"):
        arts.append(cfg["skillsRoot"])
    if cfg.get("commandsPath"):
        arts.append(cfg["commandsPath"])
    if cfg.get("rulesPath"):
        arts.append(cfg["rulesPath"])
    if cfg.get("manifest"):
        src = _plugins_root() / cfg["manifest"]
        if src.is_dir():
            for p in src.iterdir():
                if p.is_dir() and p.name.endswith("-plugin"):
                    arts.append(p.name)
    return arts


def _prune_previous(target: Path, new_hosts: list, dry: bool, actions: list) -> None:
    rec = target / INSTALL_RECORD_DIR / INSTALL_RECORD_FILE
    if not rec.exists():
        return
    try:
        old = json.loads(read_text(rec))
    except Exception:
        return
    removed = sorted(set(old.get("hosts") or []) - set(new_hosts))
    if not removed:
        return
    hosts = _load_hosts()
    keep = set()
    for h in new_hosts:
        keep.update(_host_artifacts(hosts[h]))
    for h in removed:
        cfg = hosts.get(h)
        if not cfg:
            continue
        for rel in _host_artifacts(cfg):
            if rel in keep:
                actions.append(f"KEEP  {rel}（新宿主仍在使用）")
                continue
            if not any(rel == p or rel.startswith(p + "/") for p in SAFE_PRUNE_PREFIXES):
                continue
            p = target / rel
            if not p.exists():
                continue
            if dry:
                actions.append(f"DRY   prune {rel}（旧宿主 {h}）")
                continue
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
            actions.append(f"PRUNE {rel}（旧宿主 {h}）")


def _install_host(target: Path, hid: str, cfg: dict, meta: dict, dry: bool,
                  actions: list, files: list) -> None:
    sr = cfg.get("skillsRoot")
    if sr:
        _copy_tree(ROOT / "studio" / "skills", target / sr, dry, actions, f"{hid}: skills -> {sr}/")
        files.append(sr + "/")
    cp = cfg.get("commandsPath")
    if cp:
        for f in sorted((_plugins_root() / "commands").glob("*.md")):
            dst = target / cp / f.name
            actions.append(_write_if_changed(dst, read_text(f), dry))
            files.append(f"{cp}/{f.name}")
    rp = cfg.get("rulesPath")
    if rp:
        content = (
            "---\ndescription: studio-flow AI 视频制作流程\nglobs:\nalwaysApply: true\n---\n\n"
            "# studio-flow\n\n"
            "- 进度以 `series/**/episodes/*/episode.json` 为准，禁止手改 `status`。\n"
            "- 每道工序：`./studio/run next <ep>` 看要点；`./studio/run guide <ep>` 看步骤；check/attest/advance 推进。\n"
            "- 人机分工：brief/script/shots 方案先让用户确认，再用 `approve` 落盘。\n"
            "- 红线：先声音后画面；生成类走 API 且 `./studio/run spend` 记账。\n"
            "- 完整守则：项目根 `AGENTS.md`。\n"
        )
        actions.append(_write_if_changed(target / rp, content, dry))
        files.append(rp)
    cref = cfg.get("claudeRef")
    if cref:
        cm = target / cref
        ct = read_text(cm) if cm.exists() else ""
        if "@AGENTS.md" not in ct:
            actions.append(_write_if_changed(cm, (ct.rstrip() + "\n\n@AGENTS.md\n") if ct.strip() else "@AGENTS.md\n", dry))
        files.append(cref)
    mf = cfg.get("manifest")
    if mf:
        src = _plugins_root() / mf
        if src.is_dir():
            for f in sorted(src.rglob("*")):
                if not f.is_file():
                    continue
                rel = f.relative_to(src)
                content = read_text(f).replace("{{VERSION}}", str(meta["version"]))
                actions.append(_write_if_changed(target / rel, content, dry))
                files.append(rel.as_posix())


def _studio_ignore(directory, names):
    out = {"__pycache__"} & set(names)
    try:
        if Path(directory).resolve() == (ROOT / "studio").resolve() and "plugins" in names:
            out.add("plugins")
    except Exception:
        pass
    return out


def cmd_init(args) -> None:
    """install 简写：默认当前目录、自动识别宿主。"""
    cmd_install(argparse.Namespace(
        target=args.target or ".",
        host=args.host,
        with_example=args.with_example,
        dry_run=args.dry_run,
        force=args.force,
        prune=args.prune,
    ))


def cmd_install(args) -> None:
    target = Path(args.target).resolve()
    if target == ROOT:
        sys.exit("[FAIL] 目标是 studio-flow 自身；请安装到其他项目目录")
    if not (_plugins_root() / "hosts.json").exists():
        sys.exit("[FAIL] 未找到 studio/plugins/hosts.json：请在 studio-flow 源仓库执行 install"
                 "（安装器资产不随项目投放）")
    if not (ROOT / "studio" / "skills").is_dir():
        sys.exit("[FAIL] 未找到 studio/skills：技能源缺失，请在完整源码仓库执行 install")
    meta = _plugin_meta()
    hosts = _load_hosts()
    chosen = _resolve_hosts(args.host, target)
    dry = args.dry_run
    if not dry:
        target.mkdir(parents=True, exist_ok=True)
    actions: list = []
    files: list = []

    rec_path = target / INSTALL_RECORD_DIR / INSTALL_RECORD_FILE
    prev: dict = {}
    if rec_path.exists():
        try:
            prev = json.loads(read_text(rec_path))
        except (json.JSONDecodeError, OSError):
            prev = {}

    framework_skipped = (target / "studio").exists() and not args.force
    if framework_skipped:
        actions.append("SKIP  studio/（已存在；sf sync 覆盖框架文件，不动 series/assets）")
        prev_ver = prev.get("version")
        if prev_ver and prev_ver != meta["version"]:
            print(f"[WARN] 已安装 {prev_ver}，当前 {meta['version']}；"
                  f"studio/ 仍是旧版，运行 sf sync 升级框架（series/、assets/ 不受影响）")
    else:
        _copy_tree(ROOT / "studio", target / "studio", dry, actions,
                   "studio/（核心框架；installer 资产不投放）", ignore=_studio_ignore)
        actions.append(_write_if_changed(target / "studio" / "AGENTS.md", read_text(ROOT / "AGENTS.md"), dry))

    for sub in ("assets/characters", "assets/scenes", "assets/props", "assets/voices", "assets/styles", "series", "archive"):
        if not dry:
            (target / sub).mkdir(parents=True, exist_ok=True)
        actions.append(f"{'DRY  ' if dry else 'MKDIR'} {sub}/")
    if getattr(args, "with_example", False):
        _copy_tree(ROOT / "series" / "_example", target / "series" / "_example", dry, actions, "series/_example/")

    gi = target / ".gitignore"
    snippet = "# studio-flow\nstudio/tools/**/__pycache__/\n**/takes/*.mp4\n**/takes/*.mov\n**/export/*.mp4\n**/export/*.mov\n**/footage/*.mp4\n**/source/*.mp4\n"
    gt = read_text(gi) if gi.exists() else ""
    if "studio-flow" not in gt:
        actions.append(_write_if_changed(gi, (gt.rstrip() + "\n\n" + snippet) if gt.strip() else snippet, dry))

    ap = target / "AGENTS.md"
    block = _agents_block()
    if ap.exists():
        at = re.sub(r"<!-- STUDIO-FLOW:START -->.*?<!-- STUDIO-FLOW:END -->\n?", "", read_text(ap), flags=re.S).rstrip()
        actions.append(_write_if_changed(ap, (at + "\n\n" + block) if at else block, dry))
    else:
        actions.append(_write_if_changed(ap, block, dry))

    if getattr(args, "prune", False):
        _prune_previous(target, chosen, dry, actions)

    for hid in chosen:
        _install_host(target, hid, hosts[hid], meta, dry, actions, files)

    if not dry:
        rec_dir = target / INSTALL_RECORD_DIR
        rec_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "version": meta["version"],
            "frameworkVersion": prev.get("frameworkVersion", prev.get("version", meta["version"]))
            if framework_skipped else meta["version"],
            "installedAt": datetime.now().isoformat(timespec="seconds"),
            "hosts": chosen,
            "hostFiles": files,
        }
        (rec_dir / INSTALL_RECORD_FILE).write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    tag = "[DRY]" if dry else "[OK]"
    print(f"{tag} 安装到 {target}（host: {', '.join(chosen)}｜版本 {meta['version']}）")
    for a in actions:
        print(f"  {a}")
    if not dry:
        print("已投放：")
        for f in files:
            print(f"  + {f}")
        print(f"清单：{INSTALL_RECORD_DIR}/{INSTALL_RECORD_FILE}（重装时加 --prune 可清理旧宿主文件）")
        print("下一步：")
        print(f"  cd \"{target}\"")
        print("  ./studio/run status")
        print('  ./studio/run new --series <系列> --id E01 --title "<标题>" --pipeline graphic')


NPM_PACKAGE = "@fishlikewater/studio-flow"


def cmd_sync(args) -> None:
    """同步已安装项目的框架文件：等价 init --force，宿主沿用安装记录。"""
    target = Path(args.target or ".").resolve()
    rec_path = target / INSTALL_RECORD_DIR / INSTALL_RECORD_FILE
    if not rec_path.exists():
        sys.exit(f"[FAIL] 未找到 {INSTALL_RECORD_DIR}/{INSTALL_RECORD_FILE}："
                 f"{target} 不是 studio-flow 项目；先运行 sf init")
    try:
        rec = json.loads(read_text(rec_path))
    except (json.JSONDecodeError, OSError):
        rec = {}
    host = args.host or ",".join(rec.get("hosts") or []) or "auto"
    current = rec.get("frameworkVersion") or rec.get("version") or "未知"
    if not (_plugins_root() / "hosts.json").is_file():
        sys.exit("[FAIL] 请在项目根目录运行全局 sf sync，安装器由全局命令提供")
    print(f"同步 {target}：框架 {current} → {_plugin_meta()['version']}（宿主 {host}）")
    cmd_install(argparse.Namespace(target=str(target), host=host, with_example=False,
                                   dry_run=args.dry_run, force=True, prune=False))


def _is_npm_install() -> bool:
    return "node_modules" in ROOT.parts


def _npm_latest() -> str:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("[FAIL] 找不到 npm：升级需要 Node/npm；未安装请先从 nodejs.org 安装")
    r = subprocess.run([npm, "view", NPM_PACKAGE, "version"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        detail = (r.stderr or r.stdout).strip().splitlines()
        sys.exit(f"[FAIL] 查询 {NPM_PACKAGE} 最新版失败：{detail[0] if detail else '未知错误'}")
    return r.stdout.strip()


def _project_record(path: Path) -> dict | None:
    rec_path = path / INSTALL_RECORD_DIR / INSTALL_RECORD_FILE
    if not rec_path.exists():
        return None
    try:
        rec = json.loads(read_text(rec_path))
    except (json.JSONDecodeError, OSError):
        return None
    rec["path"] = str(path)
    return rec


def _version_tuple(text: str) -> tuple:
    try:
        return tuple(int(x) for x in str(text).split("."))
    except ValueError:
        return ()


def cmd_version(args) -> None:
    meta = _plugin_meta()
    current = meta["version"]
    project = _project_record(Path(getattr(args, "path", ".") or ".").resolve())
    install = "npm" if _is_npm_install() else "source"
    if not (_plugins_root() / "manifest.json").is_file():
        install = "project"
    info = {
        "version": current,
        "python": sys.version.split()[0],
        "install": install,
        "root": str(ROOT),
        "project": project,
    }
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
        return
    where = {"npm": "npm 全局", "source": "源码仓库", "project": "项目内框架"}[install]
    print(f"studio-flow {current}")
    print(f"Python {info['python']}｜安装方式：{where}")
    print(f"位置：{info['root']}")
    if project:
        fv = project.get("frameworkVersion") or project.get("version") or "未知"
        print(f"项目：{project['path']}（框架 {fv}，安装于 {project.get('installedAt', '未知')}）")
        if fv != current and _version_tuple(fv) and _version_tuple(current):
            if _version_tuple(fv) < _version_tuple(current):
                print(f"[WARN] 项目框架 {fv} 落后于当前 {current}；"
                      f"运行 sf sync 同步（series/、assets/ 保留）")
            else:
                print(f"[WARN] 项目框架 {fv} 高于当前 CLI {current}；运行 sf upgrade 升级工具")


def cmd_upgrade(args) -> None:
    current = _plugin_meta()["version"]
    latest = _npm_latest()
    result = {"current": current, "latest": latest, "updated": False}
    if current == latest:
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"✓ 已是最新版本：{current}")
        return
    if args.check:
        result["updated"] = False
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"可升级：{current} → {latest}")
            print(f"执行：./studio/run upgrade（或 npm i -g {NPM_PACKAGE}@latest）")
        return
    if not _is_npm_install():
        print(f"[INFO] 当前是源码仓库；升级的是 npm 全局包，源码自身更新请 git pull")
    npm = shutil.which("npm")
    if not npm:
        sys.exit("[FAIL] 找不到 npm：升级需要 Node/npm")
    print(f"升级 {NPM_PACKAGE}：{current} → {latest}")
    r = subprocess.run([npm, "install", "-g", f"{NPM_PACKAGE}@latest"])
    if r.returncode != 0:
        sys.exit("[FAIL] 升级失败：检查 npm 权限（EACCES 时用 nvm 或调整 prefix）后重试")
    result["updated"] = True
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"✓ 已升级到 {latest}；新终端或重新执行命令生效")
        if _is_npm_install():
            print(f"  当前进程仍运行旧版 {current}，下次调用即为新版")
