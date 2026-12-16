"""工序门禁判定、签核、推进与操作引导。"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys

from .core import EP, ROOT, read_text, resolve_ep, result, today
from .pipelines import STAGE_NAMES, gate_error, stage_error
from .approval import approval_result
from .guides import render_guide
from .media import find_export
from .checks import CHECKS, EXTRA_CHECKS


GUIDES = {
    "brief": ("01-brief.md", "一页选题卡：钩子、受众、信息点"),
    "script": ("02-script.md", "台词定稿，每句一镜 [Sxx]"),
    "board": ("03-board.md", "storyboard.csv 镜头表，单镜 ≤6 秒"),
    "assets": ("04-assets.md", "人物/场景/道具/声线卡 + 参考图"),
    "audio": ("05-audio.md", "audio.csv + 全部台词音频"),
    "music": ("06-music.md", "完整音轨 + 节拍标记"),
    "model": ("11-model.md", "角色/场景 3D 资产 + 转台渲染 + 建模规格"),
    "rig": ("12-rig.md", "骨骼/表情/口型 viseme + 绑定测试"),
    "layout": ("13-layout.md", "每镜焦距/机位/走位 + 构图预演，用户确认镜头清单"),
    "animate": ("14-animate.md", "关键帧表演 + 口型对齐 + 每镜预览"),
    "light": ("15-light.md", "主光/辅光/轮廓光 + 全片色彩脚本"),
    "render": ("16-render.md", "分层渲染 + 摄影合成 + 每镜成片"),
    "shots": ("07-shots.md", "每镜 prompt + 参考图 + take 记录"),
    "edit": ("08-edit.md", "剪辑工程 + 成片"),
    "review": ("09-review.md", "review.md 审片结论"),
    "publish": ("10-publish.md", "发布物料 + 数据回填"),
}
ACTION = {
    "brief": ["拆 3 条对标，找钩子与痛点", "写 3 秒钩子句", "定单集一个信息点"],
    "script": ["钩子句 → 主体 → 金句", "一句一镜，标 [Sxx]", "按 3.2 字/秒控时长"],
    "board": ["一句一镜，单镜 1–6 秒", "台词镜近景，运镜只写微动", "填资产 ID，然后 run scaffold"],
    "assets": ["先定妆三视图并锁定版本", "服化细节文字化（防漂关键）", "场景空镜 + 道具特写 + 声线试音"],
    "audio": ["声线参数定死，全集不换", "逐句合成并试听（run tts 或手工）", "写 audio.csv 并核对专名读法"],
    "music": ["定风格，一次生成 3–5 版", "裁到目标时长", "标副歌/重拍节点"],
    "model": ["按资产卡建低模并命名", "材质/描边按风格卡", "转台渲染三视图写回资产卡"],
    "rig": ["骨骼与控制器按规范命名", "表情 ≥4、口型 viseme ≥5", "极限姿势测试图入库"],
    "layout": ["先排调度再定机位与焦距", "渲染构图预演并写进 prompt", "请用户确认镜头清单后 approve"],
    "animate": ["口型先对音频再抠表演", "关键帧控制节奏，单镜 ≤6 秒", "每镜出预览并记录废片"],
    "light": ["主光/辅光/轮廓光定死", "色彩脚本管全片色温", "每镜出灯光测试帧"],
    "render": ["分层渲染 beauty/depth/normal", "摄影合成：景深/辉光/颗粒/调色", "ffprobe 自检分辨率与时长"],
    "shots": ["pick 锁定供应商", "用微动提示词逐镜生成", "抽卡记废片、抽检一致性、spend 记账"],
    "edit": ["台词与画面逐句对齐", "字幕校对 + 统一调色", "RIFE 插帧、响度 -14、导出 60fps"],
    "review": ["写满 3 条实际冷启动复述", "复检崩坏镜头、声音和验收记录", "fail 时 return 回剪辑，返修后重新审片"],
    "publish": ["封面/标题/话题/合集", "发布并截图留档", "24 小时后回填数据"],
}


def snapshot_error(ep: EP) -> str | None:
    stages = ep.data.get("stages")
    if not stages:
        return "缺少工序快照，请运行 migrate 补齐 stages"
    error = stage_error(stages)
    if error:
        return error
    if ep.data.get("status") not in stages:
        return f"当前 status={ep.data.get('status')} 与工序快照不一致，请核对 history"
    if stages[-1] != "archive":
        return "工序快照缺少归档终点 archive，请核对 stages"
    return gate_error(stages, ep.attest_required, ep.extra_checks)


def run_checks(ep: EP) -> list[dict]:
    error = snapshot_error(ep)
    if error:
        return [result("workflow.snapshot", False, error)]
    results = CHECKS[ep.status](ep)
    for name in ep.extra_checks.get(ep.status, []):
        results.append(EXTRA_CHECKS[name](ep))
    if ep.status != "archive":
        results.extend(_prior_locks(ep))
    budget = (ep.data.get("budget") or {}).get("credits")
    if budget is not None:
        used = float((ep.data.get("metrics") or {}).get("credits") or 0)
        results.append(result("budget.within", used <= float(budget), f"已用 {used:g} / 上限 {budget} credits"))
    return results


def _prior_locks(ep: EP) -> list[dict]:
    """跨工序复核已有确认，兼容尚无摘要的历史记录。"""
    previous = ep.stages[:ep.stages.index(ep.status)]
    approvals = ep.data.get("approvals") or {}
    failures = []
    for stage in previous:
        section = "shots" if stage == "layout" else stage
        if section not in ("brief", "script", "shots") or section not in approvals:
            continue
        cid = "brief.creative-confirmed" if stage == "brief" else f"{stage}.approved"
        check = approval_result(ep, section, cid)
        if check["status"] == "FAIL":
            failures.append(check)
    plan = ep.data.get("tool_plan") or {}
    if "brief" in previous and plan.get("confirmed") is False:
        failures.append(result("brief.tool-plan", False, "工具计划已修改，请重新执行 plan --confirm"))
    return failures


class GateReport:
    """一次核验同时供文本报告、JSON、退出码和工序推进使用。"""

    def __init__(self, ep: EP):
        self.ep = ep
        self.results = run_checks(ep)
        self.failures = [r for r in self.results if r["status"] == "FAIL"]
        self.attestations = []
        if not any(r["id"] == "workflow.snapshot" for r in self.failures):
            got = ep.data.get("attestations") or {}
            self.attestations = [(cid, cid in got) for cid in ep.attest_required.get(ep.status, [])]
        self.missing = [cid for cid, done in self.attestations if not done]

    def next_action(self) -> dict:
        ep = self.ep
        if ep.status == "archive":
            return {"id": "new_episode",
                    "command": './studio/run new --series <系列> --id <集ID> --title "<标题>" --pipeline <管线>'}
        review_path = ep.dir / "review.md"
        export = find_export(ep) if ep.status == "review" else None
        if (ep.status == "review" and "edit" in ep.stages and review_path.is_file()
                and export and ".mock." not in export.name and re.search(
                r"(?m)^\s*结论[：:]\s*fail\b", read_text(review_path), re.I)):
            return {"id": "return_edit",
                    "command": f'./studio/run return {ep.dir} edit --note "<返修依据与期望效果>"'}
        if self.failures:
            return {"id": "fix_checks", "command": f"./studio/run check {ep.dir}",
                    "blockers": [r["id"] for r in self.failures]}
        if self.missing:
            return {"id": "attest",
                    "command": f'./studio/run attest {ep.dir} {self.missing[0]} --note "<签核依据>"',
                    "blockers": self.missing}
        return {"id": "advance", "command": f"./studio/run advance {ep.dir}"}


def print_report(report: GateReport) -> None:
    ep = report.ep
    stage = str(ep.status)
    stages = ep.stages if isinstance(ep.stages, list) else []
    idx = stages.index(stage) + 1 if stage in stages else 0
    print(f"集：{ep.data.get('id')}  《{ep.data.get('title')}》")
    print(f"管线：{ep.pipeline_id}  声音：{ep.data.get('audio_mode', 'voiceover')}  阶段：{stage}（{STAGE_NAMES.get(stage, stage)}）  {idx}/{len(stages)}")
    if stage in GUIDES:
        print(f"本步产出：{GUIDES[stage][1]}")
        print("怎么做：" + "｜".join(f"{i}) {s}" for i, s in enumerate(ACTION.get(stage, []), 1)))
        print(f"创作引导：./studio/run guide {ep.dir}")
    print("-" * 60)
    for r in report.results:
        print(f"[{r['status']:4}] {r['id']:26} {r['message']}")
    atts = report.attestations
    if atts:
        print("-" * 60)
        for cid, ok in atts:
            print(f"[{'PASS' if ok else 'MISS'}] {cid}（人工签核）")
    fails, missing = report.failures, report.missing
    action = report.next_action()
    print("-" * 60)
    if stage == "archive":
        print("已归档，流程结束。")
    elif fails:
        print(f"未过门禁：自动失败 {len(fails)} 项，待签核 {len(missing)} 项。")
        for r in fails:
            print(f"  - 修复 {r['id']}：{r['message']}")
    elif missing:
        print(f"自动检查已过，待签核 {len(missing)} 项。")
    else:
        print("门禁已通过。")
    print(f"下一步：{action['command']}")


def cmd_next(args) -> None:
    ep = resolve_ep(args.episode)
    report = GateReport(ep)
    action = report.next_action()
    item = GUIDES.get(str(ep.status))
    guide = str(ROOT / "studio" / "guides" / item[0]) if item else None
    if args.brief:
        print(f"{ep.data.get('id')}｜{ep.status}｜{action['command']}")
        return
    if args.json:
        print(json.dumps({"id": ep.data.get("id"), "pipeline": ep.pipeline_id, "status": ep.status,
                          "checks": report.results, "attest": report.attestations, "action": action, "guide": guide},
                         ensure_ascii=False, indent=2))
        return
    print_report(report)


def cmd_check(args) -> None:
    ep = resolve_ep(args.episode)
    report = GateReport(ep)
    if args.json:
        print(json.dumps(report.results, ensure_ascii=False, indent=2))
    else:
        print_report(report)
    sys.exit(1 if report.failures else 0)


def cmd_attest(args) -> None:
    ep = resolve_ep(args.episode)
    ep.require_active()
    by = (args.by or "ai").strip()
    allowed = ep.attest_required.get(ep.status, [])
    if args.check_id not in allowed:
        sys.exit(f"[FAIL] 当前工序（{ep.status}）不接受签核 {args.check_id}；应签：{allowed or '无'}")
    if not args.note.strip():
        sys.exit("[FAIL] --note 必填：写明签核依据")
    ep.data.setdefault("attestations", {})[args.check_id] = {"by": by, "at": today(), "note": args.note.strip()}
    ep.save()
    print(f"[OK] 已签核 {args.check_id}（{by}，{today()}）")


def _auto_archive(ep: EP) -> list[str]:
    """进入 archive 时自动归档成片与封面（同名不覆盖）。"""
    made = []
    dst_dir = ROOT / "archive" / str(ep.data.get("series") or "未分系列")
    export = find_export(ep)
    if export and ".mock." not in export.name:
        dst_dir.mkdir(parents=True, exist_ok=True)
        target = dst_dir / f"{ep.data.get('id')}_{export.stem}{export.suffix}"
        if not target.exists():
            shutil.copyfile(export, target)
            made.append(str(target.relative_to(ROOT)))
    cover = (ep.data.get("publish") or {}).get("cover")
    if cover:
        c = ep.dir / cover
        if c.is_file():
            dst_dir.mkdir(parents=True, exist_ok=True)
            ct = dst_dir / f"{ep.data.get('id')}_cover{c.suffix}"
            if not ct.exists():
                shutil.copyfile(c, ct)
                made.append(str(ct.relative_to(ROOT)))
    return made


def cmd_advance(args) -> None:
    ep = resolve_ep(args.episode)
    stage = ep.status
    if stage == "archive":
        sys.exit("[FAIL] 已归档，不能推进；新需求请新建集")
    report = GateReport(ep)
    if report.failures or report.missing:
        print_report(report)
        sys.exit(1)
    idx = ep.stages.index(stage)
    nxt = ep.stages[idx + 1]
    ep.data["status"] = nxt
    ep.data.setdefault("history", []).append({"stage": nxt, "entered": today()})
    ep.save()
    print(f"[OK] {stage} -> {nxt}（{STAGE_NAMES.get(nxt, nxt)}）")
    if nxt == "archive":
        for f in _auto_archive(ep):
            print(f"[OK] 已归档：{f}")
    print(f"下一步：./studio/run next {ep.dir}")


def _export_stamp(ep: EP) -> dict | None:
    export = find_export(ep)
    if not export or ".mock." in export.name:
        return None
    stat = export.stat()
    return {"name": export.name, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def cmd_return(args) -> None:
    """审片 fail 后按制片规范回到剪辑，并使旧审片失效。"""
    ep = resolve_ep(args.episode)
    if ep.status != "review" or args.stage != "edit":
        sys.exit("[FAIL] 当前仅支持 review → edit 返修，请先完成 review.md 并写明 fail")
    note = (args.note or "").strip()
    if not note:
        sys.exit("[FAIL] --note 必填：写明返修依据与要达到的效果")
    if not re.search(r"(?m)^\s*结论[：:]\s*fail\b", read_text(ep.dir / "review.md")
                     if (ep.dir / "review.md").is_file() else "", re.I):
        sys.exit("[FAIL] 请先在 review.md 记录具体问题并填写‘结论：fail’")
    if ("edit" not in ep.stages or "review" not in ep.stages
            or ep.stages.index("edit") >= ep.stages.index("review")):
        sys.exit("[FAIL] 管线快照不含可退回的 edit 工序")
    stamp = _export_stamp(ep)
    if not stamp:
        sys.exit("[FAIL] 缺少有效正式成片，无法从 review 退回 edit")
    report = ep.dir / "review.md"
    ep.require_active()
    ep.data.setdefault("review_cycle", {}).update({
        "returned_digest": hashlib.sha256(report.read_bytes()).hexdigest(),
        "returned_export": stamp,
        "note": note,
        "returned_at": today(),
    })
    ep.data.setdefault("attestations", {}).pop("review.attest-cold-start", None)
    ep.data["status"] = "edit"
    ep.data.setdefault("history", []).append({
        "stage": "edit", "entered": today(), "returned_from": "review", "note": note,
    })
    ep.save()
    print(f"[OK] review -> edit：{note}")
    print(f"旧 review.md 已标记過期；剪辑并导出后更新审片记录，再继续推进。")


def cmd_guide(args) -> None:
    if args.stage:
        stage = args.stage
    else:
        if not args.episode:
            sys.exit("用法：./studio/run guide <ep> 或 ./studio/run guide --stage <工序>")
        stage = resolve_ep(args.episode).status
    item = GUIDES.get(stage)
    if not item:
        sys.exit(f"[FAIL] {stage} 工序没有创作引导（archive 无需引导）")
    path = ROOT / "studio" / "guides" / item[0]
    if args.path:
        print(path)
        return
    if args.episode and stage in ("brief", "script", "board", "shots", "review"):
        contextual = render_guide(resolve_ep(args.episode), stage)
        if contextual:
            print(contextual, end="")
            return
    print(read_text(path))
