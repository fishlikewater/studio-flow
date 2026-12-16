"""基础工序检查与检查项注册表。"""
from __future__ import annotations

import hashlib
import re
from math import isfinite
from pathlib import Path

from .core import (
    ASSET_DIRS, AUDIO_HEADER, EP, ROOT, SB_HEADER, _ratio_label, _text_sha, plan_caps,
    read_audio, read_storyboard, read_text, result, script_estimate, script_lines,
)
from .media import (
    AUDIO_EXT, PROJECT_EXT, _audio_stats, _mock_audio_path, find_export, find_tool,
    footage_media, has_audio_stream, measure_loudness, probe, probe_audio, voice_card_params,
)
from .approval import approval_result
from .checks_3d import (
    checks_animate, checks_layout, checks_light, checks_model, checks_render, checks_rig,
)
from .checks_shots import (
    checks_shots, extra_lipsync_framing, extra_shots_acceptance, extra_shots_precheck,
)


MOTION_STILL = {"", "固定", "无", "static"}


def checks_brief(ep: EP) -> list[dict]:
    out = []
    p = ep.dir / "brief.md"
    out.append(result("brief.exists", p.exists(), "brief.md 存在" if p.exists() else "缺少 brief.md"))
    if p.exists():
        t = read_text(p)
        missing = missing_brief_fields(t)
        out.append(result("brief.sections", not missing,
                          "钩子、目标、差异点和五项创作方案均有内容" if not missing
                          else f"未完成创作字段：{missing}"))
        body = re.sub(r"[#|\-\s]", "", _remove_template_copy(t))
        out.append(result("brief.size", 100 <= len(body) <= 1000, f"正文 {len(body)} 字（100–1000）"))
    else:
        out.append(result("brief.sections", False, "brief.md 缺失"))
        out.append(result("brief.size", False, "brief.md 缺失"))
    plan = ep.data.get("tool_plan") or {}
    need = plan_caps(ep)
    miss = [c for c in need if not (plan.get(c) or {}).get("tool")]
    plan_ok = plan.get("confirmed") is True and not miss
    out.append(result("brief.tool-plan", plan_ok,
                      "工具计划已确认" if plan_ok else (f"工具计划未确认，缺：{miss}" if miss else "工具计划未确认（run plan）")))
    spec = ep.data.get("output") or {}
    ow, oh, of = int(spec.get("width") or 0), int(spec.get("height") or 0), int(spec.get("fps") or 0)
    spec_ok = ow > 0 and oh > 0 and ow % 2 == 0 and oh % 2 == 0 and 24 <= of <= 120
    out.append(result("brief.output", spec_ok,
                      f"输出规格 {ow}×{oh}（{_ratio_label(ow, oh)}）{of}fps" if spec_ok
                      else "输出规格缺失/非法（用 run output 设定 分辨率与帧率）"))
    out.append(approval_result(ep, "brief", "brief.creative-confirmed"))
    return out


def _section_text(text: str, title: str) -> str:
    match = re.search(rf"(?ms)^##\s*{re.escape(title)}[^\n]*\n(.*?)(?=^##\s|\Z)", text)
    return match.group(1) if match else ""


def _remove_template_copy(text: str) -> str:
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("（") and s.endswith("）"):
            continue
        if "{{" in s and "}}" in s:
            continue
        s = re.sub(r"（[^（）]*例：[^（）]*）", "", s)
        s = re.sub(r"（[^（）]*\{\{[^（）]*）", "", s)
        lines.append(s)
    return "\n".join(lines)


def _filled(value: str) -> bool:
    value = value.strip(" \t\r\n.-…—_*")
    return bool(value and value.lower() not in {"待定", "待填", "待测", "待补充", "todo", "tbd"})


def missing_brief_fields(text: str) -> list[str]:
    missing = [field for field in ("钩子", "目标", "差异点")
               if not _filled(_remove_template_copy(_section_text(text, field)))]
    creative = _section_text(text, "创作方案")
    for field in ("视觉风格", "场景与画面", "声音方案", "叙事结构", "输出规格"):
        if not _filled_brief_field(creative, field):
            missing.append(f"创作方案/{field}")
    return missing


def _filled_brief_field(section: str, field: str) -> bool:
    for line in section.splitlines():
        match = re.match(rf"\s*[-*]?\s*{re.escape(field)}[：:]\s*(.*)", line)
        if not match:
            continue
        value = re.sub(r"（[^（）]*）", "", match.group(1)).strip()
        value = re.sub(r"\{\{[^}]*}}", "", value).strip()
        return _filled(value) and "待填" not in value
    return False


def checks_script(ep: EP) -> list[dict]:
    p = ep.dir / "script.md"
    if not p.exists():
        return [result("script.exists", False, "缺少 script.md"),
                result("script.duration", False, "缺少 script.md"),
                result("script.shot-refs", False, "缺少 script.md")]
    out = [result("script.exists", True, "script.md 存在")]
    target = ep.data.get("target_duration_s")
    est = script_estimate(ep)
    if target and est:
        lo, hi = target * 0.75, target * 1.25
        out.append(result("script.duration", lo <= est <= hi,
                          f"估算 {est}s / 目标 {target}s（允许 {lo:.0f}–{hi:.0f}s）"))
    else:
        out.append(result("script.duration", False, "无法估算（缺目标时长或台词）"))
    ids = [int(x) for x in re.findall(r"\[S(\d+)\]", read_text(p))]
    ok = bool(ids) and all(b > a for a, b in zip(ids, ids[1:])) and len(set(ids)) == len(ids)
    out.append(result("script.shot-refs", ok, f"镜号 {ids}" if ids else "未找到 [Sxx] 镜号标记"))
    out.append(approval_result(ep, "script", "script.approved"))
    return out


def board_motion(rows: list[dict]) -> dict:
    n = len(rows)
    sid = lambda i: rows[i].get("shot_id") or "?"
    motions = [(r.get("motion") or "").strip() for r in rows]
    fx = [(r.get("fx") or "").strip() for r in rows]
    trans = [(r.get("transition") or "").strip() for r in rows]
    gaps = [sid(i) for i in range(n)
            if not motions[i] or not fx[i] or (i > 0 and not trans[i])]
    still = [sid(i) for i in range(n) if motions[i] in MOTION_STILL]
    still_ok = len(still) <= max(1, n // 4)
    streak = []
    run = 1
    for i in range(1, n):
        prev = ((rows[i - 1].get("camera") or "").strip(), motions[i - 1])
        cur = ((rows[i].get("camera") or "").strip(), motions[i])
        run = run + 1 if cur == prev else 1
        if run >= 3:
            streak.append(sid(i))
    distinct_trans = {t for t in trans[1:] if t}
    variety_ok = n < 5 or len(distinct_trans) >= 2
    ok = not gaps and still_ok and not streak and variety_ok
    if ok:
        detail = f"{n} 镜动效字段齐全；固定机位 {len(still)} 个；转场 {len(distinct_trans)} 种"
    else:
        parts = []
        if gaps:
            parts.append(f"缺 motion/fx/transition：{gaps}")
        if not still_ok:
            parts.append(f"固定机位过多（≤{max(1, n // 4)}）：{still}")
        if streak:
            parts.append(f"同机位同动效连用 3 镜：{streak}")
        if not variety_ok:
            parts.append(f"转场仅 {sorted(distinct_trans) or '0'} 种；≥5 镜需 ≥2 种")
        detail = "；".join(parts)
    return result("board.motion", ok, detail)


def board_action(rows: list[dict]) -> dict:
    """主体动作应可执行、可验证；旧表缺列时沿用镜头语言列的门槛。"""
    if not rows or "action" not in rows[0]:
        return result("board.action", None, "未启用 action 列（旧表），跳过主体动作检查")
    missing = [r.get("shot_id") or "?" for r in rows if not (r.get("action") or "").strip()]
    if missing:
        return result("board.action", False, f"主体动作未填：{', '.join(missing)}")
    return result("board.action", True, f"{len(rows)} 镜均写明主体动作，交由 owner 审核动作与结果是否可见")


def _seconds(value: str | None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def board_timeline(rows: list[dict]) -> dict:
    """start_s 是衔接参考点；叠化可相交，有意留白或跨镜覆盖由 notes 说明。"""
    if not rows or "start_s" not in rows[0]:
        return result("board.timeline", None, "未启用 start_s 列（旧表），跳过时间衔接检查")
    starts = [_seconds(r.get("start_s")) for r in rows]
    durs = [_seconds(r.get("dur_s")) for r in rows]
    bad = [r.get("shot_id") or "?" for r, start, dur in zip(rows, starts, durs)
           if start is None or start < 0 or dur is None or not 0 < dur <= 6]
    if bad:
        return result("board.timeline", False, f"起始/时长为空、负数或时长不在 1–6s：{bad}")
    problems = []
    epsilon = 0.001
    if starts[0] > epsilon and not (rows[0].get("notes") or "").strip():
        problems.append(f"{rows[0].get('shot_id') or '?'} 起点为 {starts[0]:g}s（片头留白请在 notes 说明）")
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        prev_id, cur_id = prev.get("shot_id") or "?", cur.get("shot_id") or "?"
        start, prev_start, prev_dur, dur = starts[i], starts[i - 1], durs[i - 1], durs[i]
        if start < prev_start:
            problems.append(f"{cur_id} 起点早于前一镜")
        elif start > prev_start + prev_dur + epsilon:
            gap = start - prev_start - prev_dur
            if not (prev.get("notes") or "").strip():
                problems.append(f"{cur_id} 与前镜间断 {gap:g}s（有意留白请在 notes 说明）")
        elif start + dur < prev_start + prev_dur - epsilon:
            if not (cur.get("notes") or "").strip():
                problems.append(f"{cur_id} 比前镜提前结束，存在未说明的尾段空档")
        elif start < prev_start + prev_dur - epsilon:
            transition = (cur.get("transition") or "").strip()
            if not any(word in transition for word in ("叠化", "淡", "溶解", "混合")):
                problems.append(f"{cur_id} 与前镜交叠 {prev_start + prev_dur - start:g}s，混合转场需在 notes 写明时长")
            elif not (cur.get("notes") or "").strip():
                problems.append(f"{cur_id} 交叠 {prev_start + prev_dur - start:g}s，需在 notes 写明混合时长")
    if problems:
        return result("board.timeline", False, "；".join(problems[:4]))
    end = max(start + dur for start, dur in zip(starts, durs))
    detail = f"起始点顺序合理，衔接无意外空档，时间线跨度 {end:g}s"
    if any(start < prev_start + prev_dur - epsilon for prev_start, prev_dur, start in
           zip(starts, durs, starts[1:])):
        detail += "（含叠化/有意重叠）"
    return result("board.timeline", True, detail)


LANG_COLUMNS = ("angle", "lens", "composition", "lighting", "pov")


def board_language(rows: list[dict]) -> dict:
    """镜头语言列（angle/lens/composition/lighting/pov）启用后检查完整性与变化。"""
    header = set(rows[0].keys()) if rows else set()
    present = [c for c in LANG_COLUMNS if c in header]
    if not present:
        return result("board.language", None,
                      "未启用镜头语言列（angle/lens/composition/lighting/pov），跳过")
    required = present + (["shot_type"] if "shot_type" in header else [])
    missing = [f"{r.get('shot_id') or '?'}:{c}" for r in rows for c in required
               if not (r.get(c) or "").strip()]
    if missing:
        return result("board.language", False, f"镜头语言列未填：{', '.join(missing[:4])}")
    sizes = [(r.get("shot_type") or "").strip() for r in rows]
    angles = [(r.get("angle") or "").strip() for r in rows]
    problems = []
    if len(rows) >= 4 and len(set(sizes)) < 3:
        problems.append(f"景别仅 {len(set(sizes))} 种（≥4 镜至少 3 种）")
    if len(rows) >= 3 and len(set(angles)) < 2:
        problems.append(f"机位角度仅 {len(set(angles))} 种（≥3 镜至少 2 种）")
    for i in range(2, len(rows)):
        if sizes[i] == sizes[i - 1] == sizes[i - 2]:
            problems.append(f"{rows[i].get('shot_id')} 连续 3 镜同景别")
            break
    return result("board.language", not problems,
                  "景别/角度有变化" if not problems else "；".join(problems))


def checks_board(ep: EP) -> list[dict]:
    rows = read_storyboard(ep)
    if rows is None:
        return [result("board.csv-exists", False, "缺少 storyboard.csv"),
                result("board.header", False, "缺少 storyboard.csv"),
                result("board.shot-duration", False, "缺少 storyboard.csv"),
                result("board.duration-match", False, "缺少 storyboard.csv"),
                result("board.motion", False, "缺少 storyboard.csv"),
                result("board.action", False, "缺少 storyboard.csv"),
                result("board.timeline", False, "缺少 storyboard.csv"),
                result("board.language", False, "缺少 storyboard.csv")]
    out = [result("board.csv-exists", True, "storyboard.csv 存在")]
    header = list(rows[0].keys()) if rows else []
    missing = [c for c in SB_HEADER if c not in header]
    out.append(result("board.header", not missing, "表头完整" if not missing else f"缺列：{missing}"))
    durs = []
    for r in rows:
        try:
            durs.append(float(r.get("dur_s") or 0))
        except ValueError:
            durs.append(0.0)
    bad = [r.get("shot_id") for r, d in zip(rows, durs) if not (0 < d <= 6)]
    out.append(result("board.shot-duration", not bad, "全部 ≤6s" if not bad else f"超限/非法：{bad}"))
    out.append(board_motion(rows))
    out.append(board_action(rows))
    out.append(board_timeline(rows))
    out.append(board_language(rows))
    est = script_estimate(ep)
    total = round(sum(durs), 1)
    if est:
        ok = abs(total - est) <= max(est * 0.3, 3)
        out.append(result("board.duration-match", ok, f"分镜 {total}s / 剧本估算 {est}s"))
    else:
        out.append(result("board.duration-match", None, "剧本估算缺失，跳过"))
    return out


def checks_assets(ep: EP) -> list[dict]:
    source = ep.data.get("asset_source", "footage" if ep.pipeline_id == "montage" else "cards")
    out: list[dict] = []
    if source == "footage":
        files = footage_media(ep)
        out.append(result("assets.footage-dir", bool(files),
                          f"footage/ 素材 {len(files)} 个" if files else "footage/ 无素材（run fetch 或手工放入）"))
    else:
        required = ep.data.get("required_assets") or []
        missing = []
        for kind in required:
            d = ep.assets / ASSET_DIRS.get(kind, kind + "s")
            if not d.is_dir() or not list(d.glob("*.md")):
                missing.append(kind)
        out.append(result("assets.cards", not missing,
                          f"资产类型齐备：{required}" if not missing else f"缺资产类型：{missing}"))

        rows = read_storyboard(ep) or []
        bad = []
        for r in rows:
            for kind, field in (("characters", "character"), ("scenes", "scene"), ("props", "prop")):
                for aid in re.split(r"[;+]", (r.get(field) or "").strip()):
                    aid = aid.strip()
                    if aid and not (ep.assets / kind / f"{aid}.md").exists():
                        bad.append(aid)
        if rows:
            out.append(result("assets.refs", not bad,
                              "分镜引用的资产卡齐全" if not bad else f"缺资产卡：{sorted(set(bad))}"))
        else:
            out.append(result("assets.refs", None, "无分镜表，跳过引用检查"))

    return out


def _audio_voice_lock(ep: EP, voice_ids: list[str]) -> dict:
    if not voice_ids:
        return result("audio.voice-lock", None, "未引用声线卡，跳过锁定检查")
    params, problems = {}, []
    no_params = []
    for vid in voice_ids:
        path = ep.assets / "voices" / f"{vid}.md"
        if not path.is_file():
            continue
        cp = voice_card_params(path)
        if cp is None:
            no_params.append(vid)
            continue
        params[vid] = cp
        tool = str(cp.get("tool") or "").strip().lower()
        if not tool:
            problems.append(f"{vid} 缺 tool")
        if not cp.get("language"):
            problems.append(f"{vid} 缺 language")
        if tool in ("voicebox", "openai", "openai-compatible") and not cp.get("profile_id"):
            problems.append(f"{vid} 缺 profile_id")
    if not params:
        if problems:
            return result("audio.voice-lock", False, "；".join(problems))
        return result("audio.voice-lock", None, "声线卡无机器参数块（建议按模板补 JSON 参数块）")
    if no_params:
        problems.append(f"部分声线卡缺机器参数块：{no_params}")
    tools = {str(cp.get("tool") or "").strip().lower() for cp in params.values()}
    tools.discard("")
    if len(tools) > 1:
        problems.append(f"同集用了多个 TTS 工具：{sorted(tools)}")
    lock = ((ep.data.get("locks") or {}).get("toolchain") or {}).get("tts") or {}
    locked = str(lock.get("provider") or "").strip().lower()
    if locked and locked not in tools:
        problems.append(f"锁定工具 {locked} 与声线卡 {sorted(tools)} 不一致")
    return result("audio.voice-lock", not problems,
                  f"声线参数锁定：{', '.join(sorted(params))}" if not problems else "；".join(problems))


def _audio_voice_sample(ep: EP, voice_ids: list[str]) -> dict:
    """参考样本体检：存在、3–30s、噪声底不高于 -42 dB（有 BGM 会克隆出杂音）。"""
    checked, problems = [], []
    for vid in voice_ids:
        path = ep.assets / "voices" / f"{vid}.md"
        cp = voice_card_params(path) if path.is_file() else None
        if not cp or not cp.get("sample"):
            continue
        sample = Path(str(cp["sample"]))
        if not sample.is_absolute():
            sample = ROOT / sample
        if not sample.is_file():
            problems.append(f"{vid} 样本缺失：{cp['sample']}")
            continue
        dur = cp.get("sample_dur_s")
        try:
            dur = float(dur) if dur not in (None, "") else None
        except (TypeError, ValueError):
            dur = None
        if dur is None:
            dur = probe_audio(sample)
        if dur is not None and not (3.0 <= dur <= 30.0):
            problems.append(f"{vid} 样本 {dur:.1f}s（允许 3–30s，建议 5–15s）")
        nf = cp.get("sample_noise_floor_db")
        try:
            nf = float(nf) if nf not in (None, "") else None
        except (TypeError, ValueError):
            nf = None
        if nf is None:
            nf = _audio_stats(sample).get("noise_floor_db")
        if nf is not None and nf > -42.0:
            problems.append(f"{vid} 样本背景声偏大（噪声底 {nf:.1f} dB > -42；用 run voice --separate/--clean 重做）")
        checked.append(vid)
    if not checked and not problems:
        return result("audio.voice-sample", None, "声线卡未记录参考样本（旧卡 SKIP）")
    return result("audio.voice-sample", not problems,
                  f"样本可用：{', '.join(checked)}" if not problems else "；".join(problems))


def _audio_text_hash(ep: EP, rows: list[dict]) -> dict:
    """audio.csv 文本与已生成音频是否一致；防止改词后继续用旧音频。"""
    segs = ((ep.data.get("locks") or {}).get("tts") or {}).get("segments") or {}
    if not segs:
        return result("audio.text-hash", None, "无文本 hash 记录（旧集）；run tts 后自动记录")
    bad, missing = [], []
    for r in rows:
        seg = (r.get("seg_id") or "").strip()
        text = (r.get("text") or "").strip()
        if not seg or not text:
            continue
        prev = segs.get(seg) or {}
        if not prev.get("text_sha"):
            missing.append(seg)
        elif prev["text_sha"] != _text_sha(text):
            bad.append(seg)
    if bad:
        return result("audio.text-hash", False, f"台词已改动但音频未重生成：{bad}（run tts）")
    if missing:
        return result("audio.text-hash", None, f"部分段缺文本 hash：{missing}（run tts 后补齐）")
    return result("audio.text-hash", True, "台词文本与音频一致（sha256）")


def checks_audio(ep: EP) -> list[dict]:
    rows = read_audio(ep)
    if rows is None:
        return [result("audio.csv-exists", False, "缺少 audio.csv"),
                result("audio.header", False, "缺少 audio.csv"),
                result("audio.files", False, "缺少 audio.csv"),
                result("audio.coverage", False, "缺少 audio.csv"),
                result("audio.voice-cards", False, "缺少 audio.csv"),
                result("audio.voice-lock", False, "缺少 audio.csv")]
    mode = ep.data.get("audio_mode", "voiceover")
    out = [result("audio.csv-exists", True, "audio.csv 存在")]
    header = list(rows[0].keys()) if rows else []
    missing = [c for c in AUDIO_HEADER if c not in header]
    out.append(result("audio.header", not missing, "表头完整" if not missing else f"缺列：{missing}"))
    if mode == "native-av":
        out.append(result("audio.files", None, "原生音画同步：无独立音频，声音随 shots 生成"))
        out.append(result("audio.native-av", None, "须在 edit 验收成片音轨与口型"))
    else:
        missing_real, mocks, tiny = [], [], []
        for r in rows:
            seg = r.get("seg_id")
            rel = (r.get("file") or "").strip()
            f = ep.dir / rel if rel else None
            if f and f.is_file() and f.stat().st_size >= 2048:
                continue
            if _mock_audio_path(ep, rel):
                mocks.append(seg)
            elif f and f.is_file():
                tiny.append(seg)
            else:
                missing_real.append(seg)
        problems = []
        if missing_real:
            problems.append(f"缺音频文件：{missing_real}")
        if tiny:
            problems.append(f"空壳/损坏（<2KB）：{tiny}")
        if problems:
            out.append(result("audio.files", False, "；".join(problems)))
        elif mocks:
            out.append(result("audio.files", None, f"演练占位（.mock.）{len(mocks)} 段；发布前须替换为真实音频"))
        else:
            out.append(result("audio.files", True, "音频文件齐全"))
        exe = find_tool("ffprobe")
        if exe:
            bad_dur = []
            for r in rows:
                rel = (r.get("file") or "").strip()
                f = ep.dir / rel if rel else None
                try:
                    claimed = float(r.get("dur_s") or 0)
                except ValueError:
                    claimed = 0.0
                if not f or not f.is_file() or not claimed or _mock_audio_path(ep, rel):
                    continue
                actual = probe_audio(f, exe)
                if actual and abs(actual - claimed) > max(claimed * 0.2, 0.5):
                    bad_dur.append(f"{r.get('seg_id')} {claimed:g}s≠{actual:.1f}s")
            out.append(result("audio.durations", not bad_dur,
                              "实测时长与 audio.csv 一致（±20%）" if not bad_dur else f"时长不符：{bad_dur}"))
        else:
            out.append(result("audio.durations", None, "ffprobe 不可用，跳过时长核对"))
    shot_ids = [str(int(m)) for ln in script_lines(ep) for m in re.findall(r"\[S(\d+)\]", ln)]
    if shot_ids:
        covered = {str(int(x)) for x in re.findall(r"\d+", " ".join((r.get("shot_id") or "") for r in rows))}
        miss = [s for s in shot_ids if s not in covered]
        out.append(result("audio.coverage", not miss, "台词段全部有音频" if not miss else f"缺台词段音频：{miss}"))
    else:
        out.append(result("audio.coverage", None, "剧本无 [Sxx] 台词段，跳过"))
    voice_ids = sorted({(r.get("voice_id") or "").strip() for r in rows if (r.get("voice_id") or "").strip()})
    no_card = [v for v in voice_ids if not (ep.assets / "voices" / f"{v}.md").exists()]
    out.append(result("audio.voice-cards", not no_card, "声线卡齐全" if not no_card else f"缺声线卡：{no_card}"))
    out.append(_audio_voice_lock(ep, voice_ids))
    out.append(_audio_voice_sample(ep, voice_ids))
    out.append(_audio_text_hash(ep, rows))
    return out


def checks_music(ep: EP) -> list[dict]:
    found = []
    for sub in ("music", "audio"):
        d = ep.dir / sub
        if d.is_dir():
            found += [p for p in d.iterdir() if p.suffix.lower() in AUDIO_EXT]
    out = [result("music.track", bool(found), "配乐已就位" if found else "music/ 或 audio/ 下无音轨")]
    track = found[0] if found else None
    info = probe_audio(track) if track else None
    target = float(ep.data.get("target_duration_s") or 0)
    if info and target:
        out.append(result("music.duration", info >= target * 0.8, f"音轨 {info:.0f}s / 目标 {target:.0f}s"))
    else:
        out.append(result("music.duration", None, "ffprobe 不可用或无目标时长，跳过"))
    return out


def _loudness_result(export: Path) -> dict:
    ffm = find_tool("ffmpeg")
    if not ffm:
        return result("edit.loudness", None, "ffmpeg 不可用，跳过响度检查")
    loud = measure_loudness(ffm, export)
    if not loud:
        return result("edit.loudness", None,
                      "当前 ffmpeg 无 loudnorm（精简版），跳过响度检查；建议用完整 ffmpeg 复核")
    i, tp = loud
    return result("edit.loudness", -16 <= i <= -12 and tp <= -1.0,
                  f"{i:.1f} LUFS / 峰值 {tp:.1f} dBTP（目标 -14±2，峰值≤-1）")


def checks_edit(ep: EP) -> list[dict]:
    out = []
    has_project = any(p.suffix.lower() in PROJECT_EXT for p in (ep.dir / "edit").rglob("*") if p.is_file())
    export = find_export(ep)
    out.append(result("edit.project", has_project or export is not None,
                      "工程已存档" if has_project else ("已导出成片" if export else "edit/ 无工程且 export/ 无成片")))
    if export is None:
        out.append(result("edit.export-params", False, "export/ 无成片，先导出"))
        return out
    if ".mock." in export.name:
        out.append(result("edit.export-params", None, "演练占位文件，跳过参数校验"))
        out.append(result("edit.audio-stream", None, "演练占位文件，跳过音轨检查"))
        return out
    aud = has_audio_stream(export)
    out.append(result("edit.audio-stream", aud,
                      "成片含音轨" if aud else ("成片无音轨，检查导出设置" if aud is False else "ffprobe 不可用，跳过音轨检查")))
    info = probe(export)
    if info is None:
        out.append(result("edit.export-params", None, "ffprobe 不可用，跳过参数检查"))
        out.append(_loudness_result(export))
        return out
    try:
        st = info["streams"][0]
        w, h = int(st["width"]), int(st["height"])
        num, den = st.get("r_frame_rate", "0/1").split("/")
        fps = float(num) / float(den) if float(den) else 0
        dur = float(info.get("format", {}).get("duration", 0))
    except Exception:
        out.append(result("edit.export-params", False, "ffprobe 解析失败"))
        return out
    target = float(ep.data.get("target_duration_s") or 0)
    spec = ep.data.get("output") or {}
    tw = int(spec.get("width") or 1080)
    th = int(spec.get("height") or 1920)
    tf = int(spec.get("fps") or 30)
    ok = (w == tw and h == th and abs(fps - tf) <= 0.5
          and (not target or abs(dur - target) <= target * 0.15))
    out.append(result("edit.export-params", ok,
                      f"{w}x{h} {fps:.0f}fps {dur:.1f}s（目标 {tw}x{th} {tf}fps {target or '?'}s，±15%）"))
    out.append(_loudness_result(export))
    return out


def checks_review(ep: EP) -> list[dict]:
    p = ep.dir / "review.md"
    if not p.exists():
        return [result("review.pass", False, "缺少 review.md")]
    t = read_text(p)
    conclusions = {value.lower() for value in re.findall(r"(?mi)^\s*结论[：:]\s*(pass|fail)\b", t)}
    passed = "pass" in conclusions
    failed = "fail" in conclusions
    cycle = ep.data.get("review_cycle") or {}
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    stale_report = bool(cycle.get("returned_digest") == digest)
    previous_export = cycle.get("returned_export")
    current_export = find_export(ep)
    current_stamp = ({
        "name": current_export.name, "size": current_export.stat().st_size,
        "mtime_ns": current_export.stat().st_mtime_ns,
    } if current_export and ".mock." not in current_export.name else None)
    export_updated = not previous_export or bool(current_stamp and current_stamp != previous_export)
    currentness = not stale_report and export_updated
    return [
        result("review.cold-start", _cold_start_responses(t) >= 3,
               f"有背景外观众复述记录 {_cold_start_responses(t)}/3" if _cold_start_responses(t) >= 3
               else f"冷启动测试记录不足 3 人：有实质复述的独立记录 {_cold_start_responses(t)}/3"),
        result("review.current", currentness,
               "返修后的成片和审片记录均已更新" if currentness else
               "退回剪辑后旧审片仍有效：导出新版本并重新观看，更新 review.md"),
        result("review.pass", passed and not failed and currentness,
               "结论 pass" if passed and not failed and currentness else "结论未通过、未填写或报告对应旧成片"),
    ]


def _cold_start_responses(text: str) -> int:
    section = _section_text(text, "冷启动测试")
    answers = set()
    for line in section.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] in {"观众", "---", "---:"}:
            continue
        if not cells[0] or re.fullmatch(r":?-{3,}:?", cells[0]):
            continue
        answer, card = cells[1].strip(), cells[2].strip()
        if answer and card and not any(token in answer + card for token in ("待填", "待测", "填写其实际复述")):
            answers.add(cells[0])
    return len(answers)


def checks_publish(ep: EP) -> list[dict]:
    out = []
    pub = ep.data.get("publish") or {}
    topics = pub.get("topics") or []
    cover = pub.get("cover")
    cover_ok = bool(cover) and ((ep.dir / cover).exists() or (ROOT / cover).exists())
    ok = bool(pub.get("title")) and len(topics) >= 2 and cover_ok
    det = []
    if not pub.get("title"):
        det.append("缺 title")
    if len(topics) < 2:
        det.append(f"话题 {len(topics)}<2")
    if not cover_ok:
        det.append("cover 文件不存在")
    out.append(result("publish.fields", ok, "发布字段齐全" if ok else "；".join(det)))
    export = find_export(ep)
    export_ok = (export is not None and ".mock." not in export.name
                 and export.stat().st_size > 100_000)
    out.append(result("publish.export", export_ok,
                      "成片就位（非占位、>100KB）" if export_ok else "export/ 无有效成片（占位或缺失）"))
    mocks = sorted({p.name for p in ep.dir.rglob("*") if p.is_file() and ".mock." in p.name})
    out.append(result("publish.mock-assets", not mocks,
                      "无演练占位文件" if not mocks else f"存在演练占位，替换后删除：{mocks[:5]}"))
    return out


CHECKS = {
    "brief": checks_brief, "script": checks_script, "board": checks_board,
    "assets": checks_assets, "audio": checks_audio, "music": checks_music,
    "model": checks_model, "rig": checks_rig, "layout": checks_layout,
    "animate": checks_animate, "light": checks_light, "render": checks_render,
    "shots": checks_shots, "edit": checks_edit, "review": checks_review,
    "publish": checks_publish, "archive": lambda ep: [],
}


EXTRA_CHECKS = {"board.lipsync-framing": extra_lipsync_framing,
                "shots.precheck": extra_shots_precheck,
                "shots.acceptance": extra_shots_acceptance}
