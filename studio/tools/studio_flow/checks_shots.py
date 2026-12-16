"""逐镜检查、生成前一致性和成片验收。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .core import EP, expected_shots, read_storyboard, read_text, resolve_ep, result
from .approval import approval_result
from .toolchain import preferred_supplier


def shot_dirs(ep: EP) -> list[Path]:
    return sorted(p for p in (ep.dir / "shots").glob("S*") if p.is_dir())


def has_take(text: str, d: Path) -> bool:
    if (d / "takes").is_dir() and any((d / "takes").glob("*")):
        return True
    for ln in text.splitlines():
        m = re.match(r"\|\s*take-\d+\s*\|\s*([^|]*?)\s*\|", ln)
        if m and m.group(1).strip() and m.group(1).strip() != "结果":
            return True
    return False


def checks_shots(ep: EP) -> list[dict]:
    out = []
    expect = expected_shots(ep)
    have = {p.name for p in shot_dirs(ep)}
    missing = [s for s in expect if s not in have]
    if expect:
        out.append(result("shots.dirs", not missing,
                          f"{len(have)} 个镜头目录" if not missing else f"缺目录：{missing}"))
    else:
        out.append(result("shots.dirs", False, "无分镜表也无音频清单，无法确定镜头"))

    plan = ep.data.get("tool_plan") or {}
    route = (plan.get("video") or plan.get("render") or {}).get("route")

    no_prompt, no_take, bad_ref = [], [], []
    for s in expect:
        d = ep.dir / "shots" / s
        pm = d / "prompt.md"
        if not pm.exists():
            no_prompt.append(s)
            continue
        t = read_text(pm)
        for kw in ("模型", "参考", "take", "抽检"):
            if kw not in t:
                no_prompt.append(f"{s}(缺{kw})")
                break
        if not has_take(t, d):
            no_take.append(s)
        for ref in re.findall(r"refs/([\w\-.]+\.(?:png|jpg|jpeg|webp))", t):
            if not (d / "refs" / ref).exists():
                bad_ref.append(f"{s}/{ref}")
    out.append(result("shots.prompt-md", bool(expect) and not no_prompt,
                      "prompt.md 齐全" if not no_prompt else f"问题：{no_prompt}"))
    out.append(result("shots.takes", bool(expect) and not no_take,
                      "take 记录齐全" if not no_take else f"无 take：{no_take}"))
    out.append(result("shots.refs", not bad_ref, "参考图存在" if not bad_ref else f"缺参考图：{bad_ref}"))
    if route == "programmatic":
        weak, cam_terms = [], set()
        for s in expect:
            pm = ep.dir / "shots" / s / "prompt.md"
            t = read_text(pm) if pm.exists() else ""
            seg = t.split("## 动效设计", 1)[1].split("\n## ", 1)[0] if "## 动效设计" in t else ""
            hits = [k for k in ("运镜", "视差", "动效字幕", "转场", "分层", "节奏")
                    if k in seg]
            if not seg:
                weak.append(f"{s}(缺动效设计)")
            elif len(hits) < 3:
                weak.append(f"{s}(动效要素不足：{hits})")
            for k in ("推", "拉", "摇", "移", "俯仰", "手持", "缩放", "视差"):
                if k in seg:
                    cam_terms.add(k)
        need = min(3, max(1, len(expect)))
        variety_ok = len(cam_terms) >= need
        ok = bool(expect) and not weak and variety_ok
        if ok:
            detail = f"动效设计齐全；运动语言 {len(cam_terms)} 类（{sorted(cam_terms)}）"
        else:
            parts = []
            if weak:
                parts.append(f"问题：{weak}")
            if not variety_ok:
                parts.append(f"运动语言仅 {sorted(cam_terms) or '0'} 类，需 ≥{need}")
            detail = "；".join(parts)
        out.append(result("shots.motion", ok, detail))
    if ep.data.get("audio_mode") == "native-av":
        no_audio = [s for s in expect
                    if "## 声音" not in read_text(ep.dir / "shots" / s / "prompt.md")]
        out.append(result("shots.audio-brief", not no_audio,
                          "声音简报齐全（音色/台词/语言）" if not no_audio else f"缺声音简报：{no_audio}"))
    if ep.data.get("provider_policy", "api") == "api":
        caps = ("render", "programmatic") if route == "programmatic" else ("image-gen", "image2video", "lipsync")
        label = "程序化渲染台账" if route == "programmatic" else "生成调用台账"
        calls = [c for c in (ep.data.get("tool_calls") or []) if c.get("capability") in caps]
        out.append(result("shots.calls", bool(calls),
                          f"{label} {len(calls)} 条" if calls else f"无{label}（用 run spend 记账）"))
    out.append(approval_result(ep, "shots", "shots.approved"))
    return out


def extra_lipsync_framing(ep: EP) -> dict:
    rows = read_storyboard(ep)
    if not rows:
        return result("board.lipsync-framing", None, "无分镜表，跳过")
    bad = [r.get("shot_id") for r in rows
           if (r.get("line") or "").strip() and ("远" in (r.get("shot_type") or "") or "全" in (r.get("shot_type") or ""))]
    return result("board.lipsync-framing", not bad, "台词镜头均为近/中景" if not bad else f"台词镜头用了远景/全景：{bad}")


def _prompt_section(t: str, title: str) -> str:
    if f"## {title}" not in t:
        return ""
    return t.split(f"## {title}", 1)[1].split("\n## ", 1)[0]


def _section_any(text: str, *titles: str) -> str:
    for title in titles:
        seg = _prompt_section(text, title)
        if seg:
            return seg
    return ""


REF_PATH_RE = re.compile(r"refs/[\w\-.]+\.(?:png|jpg|jpeg|webp)", re.I)


def _has_ref_purpose(line: str, path: str) -> bool:
    """用途必须写在图号、文件和模板套话之外；有无「控制」二字不算通过。"""
    rest = line.replace(path, " ")
    rest = re.sub(r"^\s*(?:[-*+]|\d+[.、)])\s*", "", rest)
    rest = re.sub(r"图\s*[0-9一二三四五六七八九十]+", " ", rest)
    rest = re.sub(r"(控制什么|控制|用途|图号|文件|参考图|排版|分隔)", " ", rest)
    return any("\u4e00" <= char <= "\u9fff" or char.isalnum() for char in rest)


def _reference_issues(section: str) -> tuple[list[str], list[str]]:
    """解析参考图节；表格和列表都要求一图一行，并逐图校验用途。"""
    refs, issues = [], []
    for line in section.splitlines():
        paths = list(dict.fromkeys(REF_PATH_RE.findall(line)))
        if not paths:
            continue
        refs.extend(path for path in paths if path not in refs)
        if len(paths) > 1:
            issues.append(f"参考图需一图一行：{'、'.join(paths)}")
            continue
        path = paths[0]
        if not _has_ref_purpose(line, path):
            issues.append(f"参考图用途未写：{path}")
    return refs, issues


def extra_shots_precheck(ep: EP) -> dict:
    expect = expected_shots(ep)
    if not expect:
        return result("shots.precheck", None, "无分镜表，跳过")
    plan = ep.data.get("tool_plan") or {}
    route = (plan.get("video") or plan.get("render") or {}).get("route")
    if route == "programmatic":
        return result("shots.precheck", None, "程序化渲染，无生成参数一致性检查")
    lock = ((ep.data.get("locks") or {}).get("toolchain") or {}).get("image2video") or {}
    provider = (plan.get("video") or {}).get("provider") or lock.get("provider")
    if provider == "mock":
        return result("shots.precheck", None, "演练占位，跳过生成前一致性检查")
    locked_model = lock.get("model") or (ep.data.get("locks") or {}).get("video_model")
    if ep.data.get("provider_policy", "api") == "api" and not lock:
        return result("shots.precheck", False, "未锁定生视频供应商/模型（先 run pick）")
    selected_provider, source = preferred_supplier(ep)
    if selected_provider and lock.get("provider") != selected_provider:
        return result("shots.precheck", False,
                      f"{source}指定供应商 {selected_provider}，本集却锁定 {lock.get('provider')}（先重新确认计划并 run pick）")

    rows = {r.get("shot_id"): r for r in (read_storyboard(ep) or [])}
    problems, styles, models = [], {}, {}
    for s in expect:
        pm = ep.dir / "shots" / s / "prompt.md"
        if not pm.exists():
            problems.append(f"{s}(缺 prompt.md)")
            continue
        t = read_text(pm)
        m = re.search(r"生视频[：:]\s*(.+)", _prompt_section(t, "模型"))
        model = (m.group(1).strip() if m else "")
        if not model or "待填" in model or "{{" in model:
            problems.append(f"{s}(生视频模型未填)")
        else:
            models[s] = model
            if locked_model and str(locked_model) not in model:
                problems.append(f"{s}(模型与锁定不一致：{model})")
        style = " ".join(_prompt_section(t, "风格").split())
        style_body = re.sub(r"[（(][^）)]*[）)]", "", style).strip()
        if not style_body:
            problems.append(f"{s}(缺风格前缀)")
        else:
            styles[s] = style
        ref_sec = _prompt_section(t, "参考图")
        refs, ref_issues = _reference_issues(ref_sec)
        problems.extend(f"{s}({issue})" for issue in ref_issues)
        if not refs:
            problems.append(f"{s}(未引用参考图)")
        missing_prompt_refs = [path for path in refs if not (pm.parent / path).is_file()]
        if missing_prompt_refs:
            problems.append(f"{s}(参考图文件缺失：{'、'.join(missing_prompt_refs[:3])})")
        seed = _prompt_section(t, "seed").strip()
        if not re.search(r"\d", seed) and not ("平台托管" in seed and "固定值" not in seed):
            problems.append(f"{s}(seed 未填)")
        row = rows.get(s) or {}
        chars = [x for x in re.split(r"[;+,\s、]+", (row.get("character") or "")) if x]
        scenes = [x for x in re.split(r"[;+,\s、]+", (row.get("scene") or "")) if x]
        props = [x for x in re.split(r"[;+,\s、]+", (row.get("prop") or "")) if x]
        board_refs = [x for x in re.split(r"[;+,\s、]+", (row.get("ref_images") or "")) if x]
        for br in board_refs:
            if br not in ref_sec:
                problems.append(f"{s}(分镜参考图未进 prompt：{br})")
        for aid in chars + scenes + props:
            if aid not in t:
                problems.append(f"{s}(未引用 {aid})")
        for aid in chars + scenes + props:
            if refs and not any(aid in r for r in refs):
                problems.append(f"{s}(参考图未含 {aid})")
        for kind, ids, min_refs in (("characters", chars, 3), ("scenes", scenes, 1), ("props", props, 1)):
            for aid in ids:
                card = ep.assets / kind / f"{aid}.md"
                if not card.exists():
                    problems.append(f"{s}(缺资产卡 {kind}/{aid}.md)")
                    continue
                ct = read_text(card)
                seg = _prompt_section(ct, "一致性锚点") if kind == "characters" else ""
                items = [ln for ln in seg.splitlines() if re.match(r"\s*\d+[.、]\s*\S", ln)]
                if kind == "characters" and len(items) < 3:
                    problems.append(f"{s}({aid} 锚点不足 3 项)")
                card_refs = re.findall(r"refs/([\w\-.]+\.(?:png|jpg|jpeg|webp))", ct)
                if len(card_refs) < min_refs:
                    problems.append(f"{s}({aid} 参考图不足 {min_refs} 张)")
                missing = [f for f in card_refs if not (card.parent / "refs" / f).exists()]
                if missing:
                    problems.append(f"{s}({aid} 参考图缺失：{missing[:3]})")
    if len(set(styles.values())) > 1:
        problems.append("风格前缀不一致（各镜必须原样携带同一段）")
    if len(set(models.values())) > 1:
        problems.append("生视频模型不一致（同集锁定一个模型）")
    return result("shots.precheck", not problems,
                  "生成前参数一致（模型/风格/参考/锁）" if not problems
                  else f"生成前问题：{problems}")


def extra_shots_acceptance(ep: EP) -> dict:
    expect = expected_shots(ep)
    if not expect:
        return result("shots.acceptance", None, "无分镜表，跳过")
    bad = []
    for s in expect:
        pm = ep.dir / "shots" / s / "prompt.md"
        t = read_text(pm) if pm.exists() else ""
        seg = t.split("## 验收", 1)[1].split("\n## ", 1)[0] if "## 验收" in t else ""
        if not seg:
            bad.append(f"{s}(缺验收)")
        elif not re.search(r"(?m)^\s*结论[：:]\s*通过", seg):
            bad.append(f"{s}(未通过)")
    return result("shots.acceptance", not bad,
                  "每镜验收通过" if not bad else f"验收问题：{bad}")


def cmd_precheck(args) -> None:
    ep = resolve_ep(args.episode)
    r = extra_shots_precheck(ep)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"[{r['status']}] {r['id']}  {r['message']}")
    sys.exit(1 if r["status"] == "FAIL" else 0)
