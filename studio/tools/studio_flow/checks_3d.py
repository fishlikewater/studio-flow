"""全 3D 线的建模、绑定、布局、动画、灯光和渲染检查。"""
from __future__ import annotations

import re
from pathlib import Path

from .core import EP, ROOT, expected_shots, read_storyboard, read_text, result
from .media import probe
from .approval import approval_result
from .checks_shots import _prompt_section, _section_any


def _split_asset_ids(value: str) -> list[str]:
    return [x for x in re.split(r"[;+,\s、]+", (value or "").strip()) if x]


def _storyboard_assets(ep: EP) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {"characters": set(), "scenes": set(), "props": set()}
    for r in read_storyboard(ep) or []:
        out["characters"].update(_split_asset_ids(r.get("character")))
        out["scenes"].update(_split_asset_ids(r.get("scene")))
        out["props"].update(_split_asset_ids(r.get("prop")))
    return out


def _section_value(seg: str, field: str) -> str:
    # 允许标签带简短后缀，如“色温/氛围：”“帧范围（24fps）：”
    m = re.search(rf"{re.escape(field)}[^：:\n]{{0,8}}[：:]\s*(.+)", seg or "")
    return (m.group(1).strip() if m else "")


def _filled(value: str) -> bool:
    return bool(value) and "待填" not in value and "{{" not in value


def _list_value(seg: str, field: str) -> list[str]:
    value = _section_value(seg, field)
    return _split_asset_ids(value) if _filled(value) else []


def _ref_files(seg: str, base: Path) -> list[str]:
    refs = re.findall(r"refs/([\w\-.]+\.(?:png|jpg|jpeg|webp))", seg or "")
    return [x for x in refs if (base / "refs" / x).is_file()]


def _declared_file(seg: str, base: Path, field: str) -> tuple[str, bool]:
    raw = _section_value(seg, field).strip("`")
    if not _filled(raw):
        return "", False
    p = Path(raw)
    return raw, ((base / p).is_file() or (ROOT / p).is_file())


def checks_model(ep: EP) -> list[dict]:
    """全 3D：角色与场景必须有建模规格卡、模型文件、转台/基准渲染。"""
    assets = _storyboard_assets(ep)
    rows = read_storyboard(ep) or []
    problems: list[str] = []
    if not rows:
        return [result("model.board", False, "缺少 storyboard.csv，先定镜头清单")]
    for kind, label, min_refs in (("characters", "三视图", 3), ("scenes", "基准渲染", 1)):
        for aid in sorted(assets[kind]):
            card = ep.assets / kind / f"{aid}.md"
            if not card.is_file():
                problems.append(f"{aid}(缺资产卡)")
                continue
            seg = _section_any(read_text(card), "建模", "3D 建模", "3D 场景")
            if not seg:
                problems.append(f"{aid}(缺 ## 建模)")
                continue
            rel, ok_file = _declared_file(seg, card.parent, "文件")
            if not _filled(rel):
                problems.append(f"{aid}(模型文件未填)")
            elif not ok_file:
                problems.append(f"{aid}(模型文件缺失：{rel})")
            if not _filled(_section_value(seg, "面数")):
                problems.append(f"{aid}(面数预算未填)")
            if len(_ref_files(seg, card.parent)) < min_refs:
                problems.append(f"{aid}({label}不足 {min_refs} 张)")
    for aid in sorted(assets["props"]):
        card = ep.assets / "props" / f"{aid}.md"
        if not card.is_file():
            continue
        seg = _section_any(read_text(card), "建模", "3D 建模")
        if seg and "贴片" not in seg:
            rel, ok_file = _declared_file(seg, card.parent, "文件")
            if _filled(rel) and not ok_file:
                problems.append(f"{aid}(模型文件缺失：{rel})")
    return [result("model.build", not problems,
                   "角色/场景模型与转台渲染齐备" if not problems else f"建模问题：{problems}")]


def checks_rig(ep: EP) -> list[dict]:
    """全 3D：骨骼/控制器/表情/口型/绑定测试。"""
    assets = _storyboard_assets(ep)
    rows = read_storyboard(ep) or []
    dialogue: set[str] = set()
    for r in rows:
        if (r.get("line") or "").strip():
            dialogue.update(_split_asset_ids(r.get("character")))
    arm: list[str] = []
    expr: list[str] = []
    lip: list[str] = []
    test: list[str] = []
    if not assets["characters"]:
        return [result("rig.characters", None, "分镜未引用角色，跳过绑定检查")]
    for aid in sorted(assets["characters"]):
        card = ep.assets / "characters" / f"{aid}.md"
        if not card.is_file():
            arm.append(f"{aid}(缺资产卡)")
            continue
        seg = _prompt_section(read_text(card), "绑定")
        if not seg:
            arm.append(f"{aid}(缺 ## 绑定)")
            continue
        for field in ("骨骼", "控制器"):
            if not _filled(_section_value(seg, field)):
                arm.append(f"{aid}({field}未填)")
        morphs = _list_value(seg, "表情")
        if len(morphs) < 4:
            expr.append(f"{aid}(表情 {len(morphs)}<4)")
        if aid in dialogue:
            vis = _list_value(seg, "口型")
            if len(vis) < 5:
                lip.append(f"{aid}(口型 viseme {len(vis)}<5)")
        if not _ref_files(seg, card.parent):
            test.append(f"{aid}(绑定测试图未填/缺失)")
    return [
        result("rig.armature", not arm, "骨骼/控制器规格齐全" if not arm else f"问题：{arm}"),
        result("rig.expression", not expr, "表情 ≥4" if not expr else f"问题：{expr}"),
        result("rig.lipsync", not lip if dialogue else None,
               "口型 viseme ≥5" if dialogue and not lip else (f"问题：{lip}" if lip else "本集无台词角色，跳过")),
        result("rig.test", not test, "绑定测试图就位" if not test else f"问题：{test}"),
    ]


def checks_layout(ep: EP) -> list[dict]:
    """全 3D：每镜焦距/机位/运动 + 构图预演；镜头清单须 owner 确认。"""
    expect = expected_shots(ep)
    if not expect:
        return [result("layout.shots", False, "缺少 storyboard.csv，先定镜头清单")]
    missing, camera, previz = [], [], []
    styles: dict[str, str] = {}
    for sid in expect:
        pm = ep.dir / "shots" / sid / "prompt.md"
        if not pm.is_file():
            missing.append(sid)
            continue
        body = read_text(pm)
        seg = _prompt_section(body, "布局")
        if not seg or any(not _filled(_section_value(seg, f)) for f in ("焦距", "机位", "运动")):
            camera.append(sid)
        if not _ref_files(seg, pm.parent):
            previz.append(sid)
        style = " ".join(_prompt_section(body, "风格").split())
        style = re.sub(r"[（(][^）)]*[）)]", "", style).strip()
        if style:
            styles[sid] = style
    out = [
        result("layout.shots", not missing, "每镜有制作卡" if not missing else f"缺 prompt.md：{missing}"),
        result("layout.camera", not camera, "焦距/机位/运动齐全" if not camera else f"布局未填：{camera}"),
        result("layout.previz", not previz, "构图预演就位" if not previz else f"缺构图预演图：{previz}"),
    ]
    if len(styles) < len(expect):
        out.append(result("layout.style", False, "部分镜头缺风格前缀"))
    elif len(set(styles.values())) > 1:
        out.append(result("layout.style", False, "各镜风格前缀不一致（必须原样携带同一段）"))
    else:
        out.append(result("layout.style", True, "各镜风格前缀一致"))
    out.append(approval_result(ep, "shots", "layout.approved"))
    return out


def checks_animate(ep: EP) -> list[dict]:
    """全 3D：动画段填写、台词镜口型、每镜有预览。"""
    expect = expected_shots(ep)
    if not expect:
        return [result("animate.shots", False, "缺少 storyboard.csv")]
    rows = {r.get("shot_id"): r for r in (read_storyboard(ep) or [])}
    keys, lip, preview = [], [], []
    for sid in expect:
        pm = ep.dir / "shots" / sid / "prompt.md"
        if not pm.is_file():
            keys.append(f"{sid}(缺 prompt.md)")
            continue
        seg = _prompt_section(read_text(pm), "动画")
        if not seg or any(not _filled(_section_value(seg, f)) for f in ("帧范围", "关键帧", "表演")):
            keys.append(sid)
        if (rows.get(sid) or {}).get("line", "").strip() and not _filled(_section_value(seg, "口型")):
            lip.append(sid)
        rel = _section_value(seg, "预览").strip("`")
        exists = False
        if _filled(rel):
            p = Path(rel)
            exists = (ep.dir / p).is_file() or (pm.parent / p).is_file()
        if not exists:
            if any((pm.parent / "takes").glob(f"{sid}-anim*.mock.*")):
                continue
            preview.append(sid)
    return [
        result("animate.keys", not keys, "动画段齐全" if not keys else f"未完成：{keys}"),
        result("animate.lipsync", not lip if any((r.get("line") or "").strip() for r in rows.values()) else None,
               "台词镜口型已填" if not lip else f"缺口型：{lip}"),
        result("animate.preview", not preview, "每镜有预览" if not preview else f"缺预览：{preview}"),
    ]


def checks_light(ep: EP) -> list[dict]:
    """全 3D：每镜主光/辅光/轮廓光/色温。"""
    expect = expected_shots(ep)
    if not expect:
        return [result("light.setup", False, "缺少 storyboard.csv")]
    setup, mood = [], []
    for sid in expect:
        pm = ep.dir / "shots" / sid / "prompt.md"
        if not pm.is_file():
            setup.append(f"{sid}(缺 prompt.md)")
            continue
        seg = _prompt_section(read_text(pm), "灯光")
        if not seg or any(not _filled(_section_value(seg, f)) for f in ("主光", "辅光", "轮廓光")):
            setup.append(sid)
        if not _filled(_section_value(seg, "色温")):
            mood.append(sid)
    return [
        result("light.setup", not setup, "三点布光齐全" if not setup else f"灯光未填：{setup}"),
        result("light.mood", not mood, "色温/氛围齐全" if not mood else f"色温未填：{mood}"),
    ]


def checks_render(ep: EP) -> list[dict]:
    """全 3D：渲染参数 + 每镜成片存在 + 分辨率/时长 QC。"""
    expect = expected_shots(ep)
    if not expect:
        return [result("render.setup", False, "缺少 storyboard.csv")]
    rows = {r.get("shot_id"): r for r in (read_storyboard(ep) or [])}
    spec = ep.data.get("output") or {}
    tw, th = int(spec.get("width") or 1080), int(spec.get("height") or 1920)
    setup, outputs, qc = [], [], []
    skipped = 0
    for sid in expect:
        pm = ep.dir / "shots" / sid / "prompt.md"
        if not pm.is_file():
            setup.append(f"{sid}(缺 prompt.md)")
            continue
        seg = _prompt_section(read_text(pm), "渲染")
        if not seg or any(not _filled(_section_value(seg, f)) for f in ("引擎", "采样", "通道")):
            setup.append(sid)
        final = pm.parent / "takes" / f"{sid}-final.mp4"
        if not final.is_file():
            if any((pm.parent / "takes").glob(f"{sid}-final*.mock.*")):
                continue
            outputs.append(sid)
            continue
        info = probe(final)
        if info is None:
            skipped += 1
            continue
        try:
            st = info["streams"][0]
            w, h = int(st["width"]), int(st["height"])
            dur = float(info.get("format", {}).get("duration", 0))
        except Exception:
            qc.append(f"{sid}(ffprobe 解析失败)")
            continue
        try:
            target = float((rows.get(sid) or {}).get("dur_s") or 0)
        except ValueError:
            target = 0.0
        if (w, h) != (tw, th):
            qc.append(f"{sid}(分辨率 {w}x{h}≠{tw}x{th})")
        elif target and abs(dur - target) > 0.6:
            qc.append(f"{sid}(时长 {dur:.2f}s≠{target:g}s)")
    out = [
        result("render.setup", not setup, "渲染参数齐全" if not setup else f"未填：{setup}"),
        result("render.outputs", not outputs, "每镜成片就位" if not outputs else f"缺成片：{outputs}"),
    ]
    if outputs:
        out.append(result("render.qc", None, "仍有成片缺失，QC 待成片齐全后再跑"))
    elif qc:
        out.append(result("render.qc", False, f"QC 问题：{qc}"))
    elif skipped:
        out.append(result("render.qc", None, "ffprobe 不可用，跳过分辨率/时长 QC"))
    else:
        out.append(result("render.qc", True, "分辨率/时长 QC 通过"))
    return out
