"""用户确认、内容摘要与确认状态校验。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from .core import EP, _ratio_label, expected_shots, read_text, resolve_ep, result, today


APPROVAL_SECTIONS = {
    "brief": ("创作方案", "brief.md", "风格/场景/声音/结构/时长与工具计划"),
    "script": ("剧本台词", "script.md", "逐句台词与叙事结构"),
    "shots": ("镜头与提示词", None, "每镜画面设计/提示词/时长/运镜"),
}


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def approval_digest(ep: EP, section: str) -> str | None:
    """当前可确认产物的摘要；产物缺失返回 None。brief 摘要含输出规格（改规格也需重新确认）。"""
    if section == "brief":
        p = ep.dir / "brief.md"
        if not p.exists():
            return None
        h = hashlib.sha256(p.read_bytes())
        h.update(json.dumps(ep.data.get("output") or {}, sort_keys=True).encode("utf-8"))
        return h.hexdigest()
    if section == "script":
        p = ep.dir / "script.md"
        return _file_sha256(p) if p.exists() else None
    if section == "shots":
        h = hashlib.sha256()
        ids = expected_shots(ep)
        for sid in ids:
            pm = ep.dir / "shots" / sid / "prompt.md"
            if not pm.is_file():
                return None
            body = read_text(pm)
            # 布局锁定后的动画、灯光和渲染参数，以及生成后的 take 记录可以继续填写。
            marker = re.search(r"<!--\s*布局锁定.*?-->", body, re.S)
            plan = body[:marker.start()] if marker else body.split("## take 记录")[0]
            if not plan.strip():
                return None
            h.update(sid.encode("utf-8"))
            h.update(plan.encode("utf-8"))
        return h.hexdigest() if ids else None
    return None


def approval_result(ep: EP, section: str, cid: str) -> dict:
    label = APPROVAL_SECTIONS[section][0]
    a = (ep.data.get("approvals") or {}).get(section) or {}
    cur = approval_digest(ep, section)
    if cur is None:
        return result(cid, False, f"{label}产物缺失，无法确认")
    if not a.get("digest"):
        return result(cid, False, f"{label}未确认：请向用户呈现方案，用户确认后执行 ./studio/run approve <集> {section} --note ...")
    if a.get("digest") != cur:
        return result(cid, False, f"{label}确认后内容已改动，需用户重新确认（approve {section}）")
    return result(cid, True, f"{label}已由 owner 确认（{a.get('at', '')}）")


def cmd_approve(args) -> None:
    """记录用户对创作方案的确认（AI 只能在用户明确确认后执行），锁定内容摘要。"""
    ep = resolve_ep(args.episode)
    ep.require_active()
    sec = args.section
    if sec not in APPROVAL_SECTIONS:
        sys.exit(f"[FAIL] 未知确认项 {sec}；可选：{list(APPROVAL_SECTIONS)}")
    stage = "layout" if sec == "shots" and "layout" in ep.stages else sec
    if ep.status not in ep.stages or stage not in ep.stages[:ep.stages.index(ep.status) + 1]:
        sys.exit(f"[FAIL] 当前工序 {ep.status} 尚未进入 {stage}，无法确认 {sec}")
    if not (args.note or "").strip():
        sys.exit("[FAIL] --note 必填：注明用户确认依据（如：用户于对话中回复“确认”）")
    digest = approval_digest(ep, sec)
    if digest is None:
        sys.exit(f"[FAIL] 未找到可确认的产物（{sec}）")
    label, fname, desc = APPROVAL_SECTIONS[sec]
    print(f"确认项：{label}｜{desc}")
    if sec == "brief":
        sp = ep.data.get("output") or {"width": 1080, "height": 1920, "fps": 30}
        w, h, f = int(sp.get("width") or 1080), int(sp.get("height") or 1920), int(sp.get("fps") or 30)
        print(f"输出规格：{w}×{h}（{_ratio_label(w, h)}）{f}fps，时长 {ep.data.get('target_duration_s', '?')}s")
    if fname:
        print(f"文件：{fname}｜摘要 sha256:{digest[:12]}")
        print("-" * 60)
        lines = read_text(ep.dir / fname).splitlines()
        print("\n".join(lines[:30]))
        if len(lines) > 30:
            print(f"…（共 {len(lines)} 行，其余请打开文件查看）")
    else:
        for sid in expected_shots(ep):
            pm = ep.dir / "shots" / sid / "prompt.md"
            if pm.exists():
                body = read_text(pm)
                m = re.search(r"```\s*\n(.+?)\n", body, re.S)
                head = (m.group(1).strip().splitlines()[0] if m else body.strip().splitlines()[0])
                print(f"[{sid}] {head[:100]}")
        print(f"摘要 sha256:{digest[:12]}")
    print("-" * 60)
    print("确认后按当前内容锁定摘要；之后任何改动都会让确认自动失效。", flush=True)
    ep.data.setdefault("approvals", {})[sec] = {
        "at": today(), "by": "owner",
        "via": "terminal" if getattr(args, "terminal", False) else "chat",
        "note": args.note.strip(), "digest": digest,
    }
    ep.save()
    print(f"[OK] 已确认 {label}（{today()}）；内容再改动将自动失效，需重新确认")
