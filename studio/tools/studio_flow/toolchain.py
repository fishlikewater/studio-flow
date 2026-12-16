"""工具探测、计划、供应商选择和用量台账。"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import cache

from .core import ROOT, plan_caps, read_text, resolve_ep, today


CAP_TO_PROVIDER = {"image": "image-gen", "video": "image2video", "lipsync": "lipsync"}
LOCAL_CAPS = {"tts", "music-gen", "3d"}


@cache
def load_capabilities() -> dict:
    return json.loads(read_text(ROOT / "studio" / "capabilities.json")).get("capabilities", {})


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")


def capability_entries(key: str) -> list[dict]:
    """能力的候选工具：auto_order（如 tts 并列首选）→ preferred → alternatives。"""
    cap = load_capabilities().get(key) or {}
    preferred = cap.get("preferred")
    raw = [preferred, *(cap.get("alternatives") or [])]
    items = [dict(x) for x in raw if isinstance(x, dict)]
    for idx, item in enumerate(items):
        item.setdefault("id", _slug(item.get("tool", "")) or _slug(item.get("repo", "")) or f"tool-{idx + 1}")
        item.setdefault("route", "local")
    order = [str(x) for x in cap.get("auto_order") or []]
    if order:
        rank = {x: i for i, x in enumerate(order)}
        items.sort(key=lambda x: rank.get(x.get("id"), len(rank)))
    return items


def probe_http(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= int(getattr(r, "status", 200)) < 300
    except Exception:
        return False


def probe_entry(entry: dict, cap: dict) -> bool | None:
    """探测单个工具：支持 http 服务与本地命令；{python} 自动换成当前解释器。"""
    p = entry.get("probe") or {}
    if p.get("http"):
        return probe_http(str(p["http"]), float(p.get("timeout_s") or 2))
    cmd = p.get("cmd")
    if cmd:
        raw = str(cmd)
        if "{python}" in raw:
            argv = [sys.executable, *shlex.split(raw.replace("{python}", "", 1).strip())]
        else:
            argv = shlex.split(raw)
        try:
            timeout = int(p.get("timeout_s") or 20)
            return subprocess.run(argv, capture_output=True, timeout=timeout).returncode == 0
        except Exception:
            return False
    return None


def resolve_tts_provider() -> tuple[str | None, dict | None, bool]:
    """按 auto_order + 探活返回推荐 TTS 工具；都不可用时回落第一候选并标不可用。"""
    cap = load_capabilities().get("tts") or {}
    entries = capability_entries("tts")
    for e in entries:
        if probe_entry(e, cap):
            return e.get("id"), e, True
    first = entries[0] if entries else None
    return (first.get("id") if first else None), first, False


def _probe_capability(key: str) -> dict:
    cap = load_capabilities()[key]
    entries = capability_entries(key)
    probed = [(e, probe_entry(e, cap)) for e in entries]
    cap_state = probe_entry({"probe": cap.get("probe")}, cap) if cap.get("probe") else None
    states = [s for _, s in probed] + ([cap_state] if cap_state is not None else [])
    ok = True if any(s is True for s in states) else (False if any(s is False for s in states) else None)
    available = [e for e, state in probed if state]
    rec = (available or entries or [None])[0]
    return {
        "capability": key, "ok": ok, "description": cap.get("description", ""),
        "preferred": cap.get("preferred", {}),
        "recommended": {"id": rec.get("id"), "tool": rec.get("tool"),
                        "interface": rec.get("interface"), "local": rec.get("local"),
                        "route": rec.get("route")} if rec else None,
        "hint": (cap.get("probe") or {}).get("hint"),
        "candidates": [{"id": e["id"], "tool": e.get("tool"), "route": e.get("route", "local"),
                        "interface": e.get("interface"), "local": e.get("local"), "ok": state,
                        "hint": (e.get("probe") or {}).get("hint")}
                       for e, state in probed],
    }


def cmd_env(args) -> None:
    caps = load_capabilities()
    keys = [args.capability] if args.capability else list(caps)
    unknown = [k for k in keys if k not in caps]
    if unknown:
        sys.exit(f"[FAIL] 未知能力：{unknown}；可选：{sorted(caps)}")
    # 按配置顺序输出，各能力的本地探测可并行等待。
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(_probe_capability, keys))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    ok_n = sum(1 for r in rows if r["ok"])
    print(f"Python {sys.version.split()[0]}｜能力可用 {ok_n}/{len(rows)}")
    print("-" * 64)
    for r in rows:
        state = "OK" if r["ok"] else ("MISS" if r["ok"] is False else "N/A ")
        rec = r["recommended"] or {}
        print(f"[{state}] {r['capability']:12} {r['description']}")
        print(f"       推荐：{rec.get('tool', '-')}（{rec.get('interface', '-')}｜"
              f"本机 {rec.get('local', '-')}）")
        cand = "｜".join(
            f"{c['id']} {'OK' if c['ok'] else ('MISS' if c['ok'] is False else 'N/A')}"
            for c in r["candidates"] if c["id"] != rec.get("id"))
        if cand:
            print(f"       候选：{cand}")
        miss_hints = [f"{c['id']}：{c['hint']}" for c in r["candidates"]
                      if c["ok"] is False and c["hint"]]
        if r["ok"] is False and r["hint"]:
            miss_hints.insert(0, r["hint"])
        for h in miss_hints[:2]:
            print(f"       安装：{h}")
    provs = load_providers().get("providers", [])
    print("-" * 64)
    print("第三方 API 密钥（只显示配置状态，不打印值）：")
    for p in provs:
        envname = (p.get("api") or {}).get("auth_env")
        if not envname:
            continue
        state = "OK" if os.environ.get(envname) else "MISS"
        print(f"[{state}] {p['id']:12} {envname}")


@cache
def load_providers() -> dict:
    return json.loads(read_text(ROOT / "studio" / "providers.json"))


def plan_candidates(cap: str) -> list[dict]:
    if cap in LOCAL_CAPS:
        return [{"route": e.get("route", "local"), "tool": e["id"], "name": e.get("tool"),
                 "model": e.get("model"), "note": e.get("note")}
                for e in capability_entries(cap)]
    cfg = load_providers()
    out = []
    mapped = CAP_TO_PROVIDER.get(cap)
    if mapped:
        for p in cfg.get("providers", []):
            if p.get("test_only") or mapped not in (p.get("capabilities") or []):
                continue
            out.append({"route": "local" if p["id"] == "local-comfy" else "api",
                        "tool": p["id"], "name": p.get("name"),
                        "model": (p.get("models") or {}).get(mapped), "note": p.get("notes")})
    if cap == "image":
        out += [{"route": "programmatic", "tool": "svg", "name": "SVG/Canvas 图形",
                 "note": "代码绘制矢量插画，不依赖生成模型"}]
    if cap == "lipsync":
        out += [{"route": "programmatic", "tool": "waveform", "name": "声波动画",
                 "note": "图形主持人用声波/字幕动画代替真人嘴型"}]
    if cap == "video":
        out += [
            {"route": "programmatic", "tool": "remotion", "name": "Remotion 动画", "note": "图形/文字动画代替实拍感视频"},
            {"route": "programmatic", "tool": "hyperframes", "name": "HyperFrames", "note": "HTML 动画逐帧渲染"},
            {"route": "programmatic", "tool": "three", "name": "Three.js", "note": "3D/视差/粒子"},
        ]
    if cap == "render":
        out = [
            {"route": "local", "tool": "ffmpeg", "name": "FFmpeg", "note": "稳定、AI 可直接调用"},
            {"route": "programmatic", "tool": "remotion", "name": "Remotion", "note": "React 时间线"},
            {"route": "programmatic", "tool": "hyperframes", "name": "HyperFrames", "note": "HTML 动画逐帧渲染 MP4"},
            {"route": "programmatic", "tool": "three", "name": "Three.js + 截帧", "note": "3D/视差/粒子"},
        ]
    return out


def cmd_plan(args) -> None:
    ep = resolve_ep(args.episode)
    need = plan_caps(ep)
    candidates = {cap: plan_candidates(cap) for cap in need}
    original = ep.data.get("tool_plan") or {}
    plan = original.copy()
    for item in args.set or []:
        cap, sep, val = item.partition("=")
        if not sep:
            sys.exit("[FAIL] --set 格式：能力=路线:工具，如 video=api:kling")
        if cap not in candidates:
            sys.exit(f"[FAIL] 管线 {ep.pipeline_id} 不需要 {cap}；可设置：{need}")
        options = {f"{c['route']}:{c['tool']}": c for c in candidates[cap]}
        if val not in options:
            sys.exit(f"[FAIL] {cap} 不支持 {val}；可选：{', '.join(options)}")
        plan[cap] = _selection(options[val])
    if args.auto:
        for cap, choices in candidates.items():
            if choices and not (plan.get(cap) or {}).get("tool"):
                plan[cap] = _selection(choices[0])
    if args.confirm:
        missing = [cap for cap in need if not (plan.get(cap) or {}).get("tool")]
        if missing:
            sys.exit(f"[FAIL] 还有未选：{missing}")
        plan.update(confirmed=True, confirmed_at=today())
    elif plan != original:
        plan["confirmed"] = False
        plan.pop("confirmed_at", None)
    if plan != original:
        ep.require_active()
        ep.data["tool_plan"] = plan
        ep.save()
    if args.json:
        print(json.dumps({"pipeline": ep.pipeline_id, "needed": need, "plan": plan,
                          "candidates": candidates}, ensure_ascii=False, indent=2))
        return
    print(f"工具计划（管线 {ep.pipeline_id}）")
    for cap, choices in candidates.items():
        sel = plan.get(cap)
        cur = f"{sel['route']}:{sel['tool']}" if sel else "未选"
        cands = "，".join(f"{c['route']}:{c['tool']}" for c in choices)
        print(f"  {cap:10} 当前：{cur:20} 候选：{cands}")
    if plan.get("confirmed"):
        print("[OK] 工具计划已确认；后续工序按此执行（改计划需重新确认）")
    else:
        print("提示：未确认前 brief 门禁不放行。选好后 ./studio/run plan <ep> --confirm")


def _selection(candidate: dict) -> dict:
    selected = {key: candidate.get(key) for key in ("route", "tool", "model", "name")}
    if candidate.get("route") == "api":
        selected["provider"] = candidate.get("tool")
    return selected


def planned_tool(ep, capability: str) -> dict:
    plan = ep.data.get("tool_plan") or {}
    key = {"image2video": "video", "image-gen": "image"}.get(capability, capability)
    return plan.get(key) or {}


def preferred_supplier(ep, capability: str = "image2video") -> tuple[str | None, str]:
    """已确认计划优先于历史锁和全局分数，避免规划后悄悄换供应商。"""
    plan = ep.data.get("tool_plan") or {}
    selected = planned_tool(ep, capability)
    if selected.get("route") in ("api", "local"):
        return selected.get("provider") or selected.get("tool"), "已确认计划" if plan.get("confirmed") else "计划草稿"
    if selected.get("route") == "programmatic":
        return None, ""
    lock = ((ep.data.get("locks") or {}).get("toolchain") or {}).get(capability) or {}
    if lock.get("provider"):
        return lock["provider"], "本集锁定"
    return None, ""


def model_profile(ep, capability: str, provider: dict) -> tuple[str | None, dict]:
    """计划、旧锁与注册表按版本匹配，避免注册表升级后重选覆盖旧集。"""
    plan = planned_tool(ep, capability)
    lock = ((ep.data.get("locks") or {}).get("toolchain") or {}).get(capability) or {}
    if lock.get("provider") != provider["id"]:
        lock = {}
    model = plan.get("model") or lock.get("model") or (provider.get("models") or {}).get(capability)
    if capability != "image2video":
        return model, {}
    if lock.get("model") == model and lock.get("profile"):
        return model, lock["profile"]
    return model, (provider.get("video_profiles") or {}).get(model, {})


def weighted(p: dict, weights: dict) -> float:
    s = p.get("scores") or {}
    return round(sum(float(s.get(k, 0)) * float(w) for k, w in weights.items()), 2)


def cmd_providers(args) -> None:
    cfg = load_providers()
    weights = cfg.get("policy", {}).get("weights", {})
    rows = [{"id": p["id"], "name": p.get("name"), "capabilities": p.get("capabilities", []),
             "score": weighted(p, weights), "pricing": p.get("pricing"), "notes": p.get("notes")}
            for p in cfg.get("providers", [])]
    rows.sort(key=lambda r: -r["score"])
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    print(f"{'ID':12} {'加权':6} 能力")
    for r in rows:
        print(f"{r['id']:12} {r['score']:<6} {', '.join(r['capabilities'])}")
    print("\n分数按 providers.json 权重计算；改分数/权重立即生效。")


def cmd_pick(args) -> None:
    ep = resolve_ep(args.episode) if args.episode else None
    if ep and planned_tool(ep, args.capability).get("route") == "programmatic":
        sys.exit("[FAIL] 本集计划指定非 API 路线，请按计划使用对应的程序化工具")
    preferred, source = preferred_supplier(ep, args.capability) if ep else (None, "")
    if args.capability in LOCAL_CAPS or args.capability == "render":
        cap = load_capabilities().get(args.capability) or {}
        entries = capability_entries(args.capability)
        if not entries:
            sys.exit(f"[FAIL] capabilities.json 没有 {args.capability} 候选")
        probed = [(e, probe_entry(e, cap)) for e in entries]
        available = [e for e, ok in probed if ok]
        if args.json:
            print(json.dumps([{"id": e["id"], "tool": e.get("tool"), "route": e.get("route", "local"),
                               "available": ok} for e, ok in probed], ensure_ascii=False, indent=2))
            return
        planned = next((e for e in entries if preferred and preferred in (e.get("id"), e.get("tool"))), None)
        if preferred and not planned:
            sys.exit(f"[FAIL] {source}指定的工具 {preferred} 不在 {args.capability} 候选中，请先重新确认 plan")
        planned_state = next((ok for e, ok in probed if e is planned), None)
        if planned and planned_state is False:
            sys.exit(f"[FAIL] {source}指定的工具 {preferred} 当前不可用；按计划安装或启动后重试，不会自动改选")
        best = planned or (available or entries)[0]
        print(f"能力：{args.capability}（按计划锁定 + 探活）" if planned
              else f"能力：{args.capability}（本地/开源候选，按 auto_order + 探活）")
        for i, (e, ok) in enumerate(probed, 1):
            state = "OK" if ok else ("MISS" if ok is False else "N/A")
            print(f"{i}. [{state}] {e['id']:14} {e.get('tool', ''):20} {e.get('interface', '')}")
        print(f"\n推荐：{best['id']}（{best.get('tool')}）" + (f"，遵循{source}" if planned else ""))
        if ep:
            ep.require_active()
            ep.data.setdefault("locks", {}).setdefault("toolchain", {})[args.capability] = {
                "provider": best["id"], "tool": best.get("tool"),
                "model": best.get("model"),
                "route": best.get("route", "local"),
                "available": planned_state if planned else bool(available), "picked": today(),
            }
            ep.save()
            print(f"[OK] 已写入 {ep.data.get('id')} 的 locks.toolchain.{args.capability}")
        return

    cfg = load_providers()
    weights = cfg.get("policy", {}).get("weights", {})
    cands = [p for p in cfg.get("providers", [])
             if args.capability in (p.get("capabilities") or []) and not p.get("test_only")]
    if not cands:
        sys.exit(f"[FAIL] 没有支持 {args.capability} 的供应商")
    ranked = sorted(((weighted(p, weights), p) for p in cands), key=lambda x: -x[0])
    chosen = next(((score, p) for score, p in ranked if p["id"] == preferred), None)
    if preferred and not chosen:
        sys.exit(f"[FAIL] {source}指定的供应商 {preferred} 不支持 {args.capability}，请先重新确认 plan")
    if args.json:
        print(json.dumps([{"id": p["id"], "score": s} for s, p in ranked], ensure_ascii=False, indent=2))
        return
    print(f"能力：{args.capability}")
    for i, (s, p) in enumerate(ranked, 1):
        print(f"{i}. {p['id']:12} {s:<6} {p.get('notes', '')}")
    best_score, best = chosen or ranked[0]
    if chosen:
        print(f"\n推荐：{best['id']}（{best.get('name')}，遵循{source}，不按分数重选）")
    else:
        print(f"\n推荐：{best['id']}（{best.get('name')}）")
    if ep:
        ep.require_active()
        model, profile = model_profile(ep, args.capability, best)
        ep.data.setdefault("locks", {}).setdefault("toolchain", {})[args.capability] = {
            "provider": best["id"], "model": model, "score": best_score, "picked": today(),
            **({"profile": profile} if profile else {}),
        }
        ep.save()
        print(f"[OK] 已写入 {ep.data.get('id')} 的 locks.toolchain.{args.capability}")


def cmd_spend(args) -> None:
    ep = resolve_ep(args.episode)
    ep.require_active()
    m = ep.data.setdefault("metrics", {})
    used = float(m.get("credits") or 0)
    new_total = round(used + float(args.credits), 2)
    budget = (ep.data.get("budget") or {}).get("credits")
    if budget is not None and new_total > float(budget) and not args.force:
        sys.exit(f"[FAIL] 将超预算：{new_total:g} / {budget} credits；确认继续请加 --force")
    ep.data.setdefault("tool_calls", []).append({
        "at": today(), "capability": args.capability, "provider": args.provider,
        "model": args.model, "credits": args.credits, "note": args.note,
    })
    m["credits"] = new_total
    ep.save()
    print(f"[OK] 已记账 {args.credits} credits（{args.provider}/{args.capability}），累计 {new_total:g}")


def cmd_calls(args) -> None:
    ep = resolve_ep(args.episode)
    calls = ep.data.get("tool_calls") or []
    if args.json:
        print(json.dumps(calls, ensure_ascii=False, indent=2))
        return
    if not calls:
        print("暂无调用台账。")
        return
    print(f"{'日期':12} {'能力':14} {'供应商':10} {'credits':8} 备注")
    for c in calls:
        print(f"{c.get('at', ''):12} {c.get('capability', ''):14} {c.get('provider', ''):10} {c.get('credits', 0):<8} {c.get('note', '')}")
    print(f"合计：{(ep.data.get('metrics') or {}).get('credits', 0)} credits")
