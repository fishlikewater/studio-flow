#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""studio-flow：AI 视频制作管线执行器。

一条管线 = 工序序列 + 必签核项 + 专属检查；本文件只实现工序，管线在 studio/pipelines/*.json 声明。
事实源：series/<系列>/episodes/<集>/episode.json（含定集时的管线快照）。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "studio" / "templates"
PIPELINES = ROOT / "studio" / "pipelines"
ASSETS = ROOT / "assets"

STAGES = ["brief", "script", "board", "assets", "audio", "music", "shots", "edit", "review", "publish", "archive"]
STAGE_NAMES = {
    "brief": "选题", "script": "剧本", "board": "分镜", "assets": "资产",
    "audio": "配音", "music": "配乐", "shots": "生成", "edit": "剪辑",
    "review": "审片", "publish": "发布", "archive": "归档",
}
ASSET_DIRS = {"character": "characters", "scene": "scenes", "prop": "props", "voice": "voices", "style": "styles"}

PLAN_CAPS = {
    "portrait": ["image", "video", "render"],
    "drama": ["image", "video", "lipsync", "render"],
    "talking": ["image", "video", "lipsync", "render"],
    "graphic": ["render"],
    "montage": ["render"],
    "mv": ["image", "video", "render"],
    "localize": ["render"],
}
CAP_TO_PROVIDER = {"image": "image-gen", "video": "image2video", "lipsync": "lipsync"}

GUIDES = {
    "brief": ("01-brief.md", "一页选题卡：钩子、受众、信息点、事实出处"),
    "script": ("02-script.md", "台词定稿，每句一镜 [Sxx]"),
    "board": ("03-board.md", "storyboard.csv 镜头表，单镜 ≤6 秒"),
    "assets": ("04-assets.md", "人物/场景/道具/声线卡 + 参考图"),
    "audio": ("05-audio.md", "audio.csv + 全部台词音频"),
    "music": ("06-music.md", "完整音轨 + 节拍标记"),
    "shots": ("07-shots.md", "每镜 prompt + 参考图 + take 记录"),
    "edit": ("08-edit.md", "剪辑工程 + 成片"),
    "review": ("09-review.md", "review.md 审片结论"),
    "publish": ("10-publish.md", "发布物料 + 数据回填"),
}
ACTION = {
    "brief": ["拆 3 条对标，找钩子与痛点", "写 3 秒钩子句", "定单集一个信息点并核事实"],
    "script": ["钩子句 → 主体 → 金句", "一句一镜，标 [Sxx]", "按 3.2 字/秒控时长"],
    "board": ["一句一镜，单镜 1–6 秒", "台词镜近景，运镜只写微动", "填资产 ID，然后 run scaffold"],
    "assets": ["先定妆三视图并锁定版本", "服化细节文字化（防漂关键）", "场景空镜 + 道具特写 + 声线试音"],
    "audio": ["声线参数定死，全集不换", "逐句合成并试听", "写 audio.csv 并核对专名读法"],
    "music": ["定风格，一次生成 3–5 版", "裁到目标时长", "标副歌/重拍节点"],
    "shots": ["pick 锁定供应商", "用微动提示词逐镜生成", "抽卡记废片、抽检一致性、spend 记账"],
    "edit": ["台词与画面逐句对齐", "字幕校对 + 统一调色", "RIFE 插帧、响度 -14、导出 60fps"],
    "review": ["找 3 人做冷启动测试", "复检崩坏镜头与合规四项", "写结论 pass 或 fail"],
    "publish": ["封面/标题/话题/合集", "勾选 AIGC 标识并截图", "24 小时后回填数据"],
}
SB_HEADER = ["shot_id", "dur_s", "character", "scene", "prop", "shot_type", "camera", "motion", "line", "audio_ref", "ref_images"]
AUDIO_HEADER = ["seg_id", "shot_id", "speaker", "voice_id", "text", "file", "dur_s"]
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".flac", ".aac"}
PROJECT_EXT = {".draft", ".drp", ".prproj", ".kdenlive", ".osp"}


def setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def count_cjk(s: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", s))


def load_pipeline(pid: str) -> dict:
    p = PIPELINES / f"{pid}.json"
    if not p.exists():
        ids = sorted(x.stem for x in PIPELINES.glob("*.json"))
        sys.exit(f"[FAIL] 未知管线 {pid}；可选：{ids}")
    return json.loads(read_text(p))


class EP:
    def __init__(self, d: Path):
        self.dir = d
        self.file = d / "episode.json"
        self.data = json.loads(read_text(self.file))

    def save(self) -> None:
        self.file.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @property
    def status(self) -> str:
        return self.data.get("status", "brief")

    @property
    def stages(self) -> list[str]:
        return self.data.get("stages") or ["brief", "script", "board", "assets", "audio", "shots", "edit", "review", "publish", "archive"]

    @property
    def attest_required(self) -> dict:
        return self.data.get("attest_required") or {}

    @property
    def extra_checks(self) -> dict:
        return self.data.get("extra_checks") or {}

    @property
    def pipeline_id(self) -> str:
        return self.data.get("pipeline", "portrait")


def resolve_ep(arg: str) -> EP:
    raw = Path(arg)
    cand = raw if raw.is_absolute() else ROOT / raw
    if (cand / "episode.json").exists():
        return EP(cand)
    matches = list((ROOT / "series").glob(f"*/episodes/{arg}"))
    if matches and (matches[0] / "episode.json").exists():
        return EP(matches[0])
    sys.exit(f"[FAIL] 找不到集：{arg}")


def result(cid: str, ok: bool | None, msg: str) -> dict:
    status = "SKIP" if ok is None else ("PASS" if ok else "FAIL")
    return {"id": cid, "status": status, "message": msg}


def _ratio_label(w: int, h: int) -> str:
    from math import gcd
    g = gcd(w, h) or 1
    return f"{w // g}:{h // g}"


def _parse_size(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{3,4})[x×](\d{3,4})", (text or "").strip().lower())
    if not m:
        sys.exit("[FAIL] --size 格式应为 宽x高，如 1080x1920 或 1920x1080")
    w, h = int(m.group(1)), int(m.group(2))
    if w % 2 or h % 2:
        sys.exit("[FAIL] 宽高必须为偶数（视频编码要求）")
    return w, h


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
        found = False
        for sid in expected_shots(ep):
            pm = ep.dir / "shots" / sid / "prompt.md"
            h.update(sid.encode("utf-8"))
            if pm.exists():
                plan = read_text(pm).split("## take 记录")[0]
                h.update(plan.encode("utf-8"))
                found = True
        return h.hexdigest() if found else None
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


def find_tool(name: str) -> str | None:
    """PATH 优先，其次项目 render/ 下 Remotion 自带二进制。"""
    exe = shutil.which(name)
    if exe:
        return exe
    render = ROOT / "render"
    if render.is_dir():
        for p in render.glob(f"**/node_modules/@remotion/compositor-*/{name}.exe"):
            return str(p)
    return None


def measure_loudness(ffmpeg: str, path: Path) -> tuple[float, float] | None:
    cmd = [ffmpeg, "-hide_banner", "-i", str(path),
           "-af", "loudnorm=print_format=json", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180,
                           encoding="utf-8", errors="replace")
    except Exception:
        return None
    m1 = re.search(r'"input_i"\s*:\s*"?(-?[\d.]+)', r.stderr or "")
    m2 = re.search(r'"input_tp"\s*:\s*"?(-?[\d.]+)', r.stderr or "")
    if not (m1 and m2):
        return None
    try:
        return float(m1.group(1)), float(m2.group(1))
    except ValueError:
        return None


def script_lines(ep: EP) -> list[str]:
    p = ep.dir / "script.md"
    if not p.exists():
        return []
    return [ln for ln in read_text(p).splitlines() if re.search(r"\[S\d+\]", ln)]


def script_estimate(ep: EP) -> float | None:
    lines = script_lines(ep)
    if not lines:
        return None
    spoken = re.sub(r"[（(][^）)]*[）)]", "", re.sub(r"\[S\d+\]", "", "\n".join(lines)))
    n = count_cjk(spoken)
    return round(n / 3.2, 1) if n else None


def read_storyboard(ep: EP) -> list[dict] | None:
    p = ep.dir / "storyboard.csv"
    if not p.exists():
        return None
    with p.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def read_audio(ep: EP) -> list[dict] | None:
    p = ep.dir / "audio.csv"
    if not p.exists():
        return None
    with p.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ---------- 工序检查 ----------

def checks_brief(ep: EP) -> list[dict]:
    out = []
    p = ep.dir / "brief.md"
    out.append(result("brief.exists", p.exists(), "brief.md 存在" if p.exists() else "缺少 brief.md"))
    if p.exists():
        t = read_text(p)
        hook = re.search(r"##\s*钩子\s*\n+([^\n#].+)", t)
        goal = re.search(r"##\s*目标\s*\n+([^\n#].+)", t)
        out.append(result("brief.sections", bool(hook and goal), "钩子/目标已填写" if hook and goal else "钩子或目标为空"))
        body = re.sub(r"[#|\-\s]", "", t)
        out.append(result("brief.size", 100 <= len(body) <= 800, f"正文 {len(body)} 字（100–800）"))
    else:
        out.append(result("brief.sections", False, "brief.md 缺失"))
        out.append(result("brief.size", False, "brief.md 缺失"))
    plan = ep.data.get("tool_plan") or {}
    need = PLAN_CAPS.get(ep.pipeline_id, [])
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


def checks_board(ep: EP) -> list[dict]:
    rows = read_storyboard(ep)
    if rows is None:
        return [result("board.csv-exists", False, "缺少 storyboard.csv"),
                result("board.header", False, "缺少 storyboard.csv"),
                result("board.shot-duration", False, "缺少 storyboard.csv"),
                result("board.duration-match", False, "缺少 storyboard.csv")]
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
    est = script_estimate(ep)
    total = round(sum(durs), 1)
    if est:
        ok = abs(total - est) <= max(est * 0.3, 3)
        out.append(result("board.duration-match", ok, f"分镜 {total}s / 剧本估算 {est}s"))
    else:
        out.append(result("board.duration-match", None, "剧本估算缺失，跳过"))
    return out


def checks_assets(ep: EP) -> list[dict]:
    pid = ep.pipeline_id
    if pid == "montage":
        d = ep.dir / "footage"
        files = [p for p in d.rglob("*") if p.is_file()] if d.is_dir() else []
        out = [result("assets.footage-dir", bool(files), f"footage/ 素材 {len(files)} 个" if files else "footage/ 无素材")]
        src = d / "sources.md"
        t = read_text(src) if src.exists() else ""
        ok = bool(t) and any(k in t for k in ("来源", "许可", "license", "License"))
        out.append(result("assets.footage-sources", ok, "来源/许可已记录" if ok else "缺 footage/sources.md 或未写来源/许可"))
        return out

    required = ep.data.get("required_assets") or []
    missing = []
    for kind in required:
        d = ASSETS / ASSET_DIRS.get(kind, kind + "s")
        if not d.is_dir() or not list(d.glob("*.md")):
            missing.append(kind)
    out = [result("assets.cards", not missing,
                  f"资产类型齐备：{required}" if not missing else f"缺资产类型：{missing}")]

    rows = read_storyboard(ep) or []
    bad = []
    for r in rows:
        for kind, field in (("characters", "character"), ("scenes", "scene"), ("props", "prop")):
            for aid in re.split(r"[;+]", (r.get(field) or "").strip()):
                aid = aid.strip()
                if aid and not (ASSETS / kind / f"{aid}.md").exists():
                    bad.append(aid)
    if rows:
        out.append(result("assets.refs", not bad,
                          "分镜引用的资产卡齐全" if not bad else f"缺资产卡：{sorted(set(bad))}"))
    else:
        out.append(result("assets.refs", None, "无分镜表，跳过引用检查"))
    return out


def checks_audio(ep: EP) -> list[dict]:
    rows = read_audio(ep)
    if rows is None:
        return [result("audio.csv-exists", False, "缺少 audio.csv"),
                result("audio.header", False, "缺少 audio.csv"),
                result("audio.files", False, "缺少 audio.csv"),
                result("audio.coverage", False, "缺少 audio.csv"),
                result("audio.voice-cards", False, "缺少 audio.csv")]
    mode = ep.data.get("audio_mode", "voiceover")
    out = [result("audio.csv-exists", True, "audio.csv 存在")]
    header = list(rows[0].keys()) if rows else []
    missing = [c for c in AUDIO_HEADER if c not in header]
    out.append(result("audio.header", not missing, "表头完整" if not missing else f"缺列：{missing}"))
    if mode == "native-av":
        out.append(result("audio.files", None, "原生音画同步：无独立音频，声音随 shots 生成"))
        out.append(result("audio.native-av", None, "须在 edit 验收成片音轨与口型"))
    else:
        no_file = [r.get("seg_id") for r in rows if not (ep.dir / (r.get("file") or "")).is_file()]
        tiny = [r.get("seg_id") for r in rows
                if (ep.dir / (r.get("file") or "")).is_file()
                and (ep.dir / (r.get("file") or "")).stat().st_size < 2048]
        problems = []
        if no_file:
            problems.append(f"缺音频文件：{no_file}")
        if tiny:
            problems.append(f"空壳/损坏（<2KB）：{tiny}")
        out.append(result("audio.files", not problems, "音频文件齐全" if not problems else "；".join(problems)))
        exe = find_tool("ffprobe")
        if exe:
            bad_dur = []
            for r in rows:
                f = ep.dir / (r.get("file") or "")
                try:
                    claimed = float(r.get("dur_s") or 0)
                except ValueError:
                    claimed = 0.0
                if not f.is_file() or not claimed:
                    continue
                actual = probe_audio(f, exe)
                if actual and abs(actual - claimed) > max(claimed * 0.3, 0.5):
                    bad_dur.append(f"{r.get('seg_id')} {claimed:g}s≠{actual:.1f}s")
            out.append(result("audio.durations", not bad_dur,
                              "实测时长与 audio.csv 一致（±30%）" if not bad_dur else f"时长不符：{bad_dur}"))
        else:
            out.append(result("audio.durations", None, "ffprobe 不可用，跳过时长核对"))
    shot_ids = [str(int(m)) for ln in script_lines(ep) for m in re.findall(r"\[S(\d+)\]", ln)]
    if shot_ids:
        covered = {str(int(x)) for x in re.findall(r"\d+", " ".join((r.get("shot_id") or "") for r in rows))}
        miss = [s for s in shot_ids if s not in covered]
        out.append(result("audio.coverage", not miss, "台词段全部有音频" if not miss else f"缺台词段音频：{miss}"))
    else:
        out.append(result("audio.coverage", None, "剧本无 [Sxx] 台词段，跳过"))
    no_card = sorted({r.get("voice_id") for r in rows
                      if (r.get("voice_id") or "").strip()
                      and not (ASSETS / "voices" / f"{r['voice_id'].strip()}.md").exists()})
    out.append(result("audio.voice-cards", not no_card, "声线卡齐全" if not no_card else f"缺声线卡：{no_card}"))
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


def expected_shots(ep: EP) -> list[str]:
    rows = read_storyboard(ep) or []
    ids = [r.get("shot_id", "").strip() for r in rows if r.get("shot_id", "").strip()]
    if not ids:
        ids = [r.get("shot_id", "").strip() for r in (read_audio(ep) or []) if r.get("shot_id", "").strip()]
    seen, out = set(), []
    for s in ids:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def checks_shots(ep: EP) -> list[dict]:
    out = []
    expect = expected_shots(ep)
    have = {p.name for p in shot_dirs(ep)}
    missing = [s for s in expect if s not in have]
    out.append(result("shots.dirs", bool(expect) and not missing,
                      f"{len(have)} 个镜头目录" if not missing else f"缺目录：{missing}"))
    if not expect:
        out.append(result("shots.dirs", False, "无分镜表也无音频清单，无法确定镜头"))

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
    if ep.data.get("audio_mode") == "native-av":
        no_audio = [s for s in expect
                    if "## 声音" not in read_text(ep.dir / "shots" / s / "prompt.md")]
        out.append(result("shots.audio-brief", not no_audio,
                          "声音简报齐全（音色/台词/语言）" if not no_audio else f"缺声音简报：{no_audio}"))
    if ep.data.get("provider_policy", "api") == "api":
        plan = ep.data.get("tool_plan") or {}
        route = (plan.get("video") or plan.get("render") or {}).get("route")
        caps = ("render", "programmatic") if route == "programmatic" else ("image-gen", "image2video", "lipsync")
        label = "程序化渲染台账" if route == "programmatic" else "生成调用台账"
        calls = [c for c in (ep.data.get("tool_calls") or []) if c.get("capability") in caps]
        out.append(result("shots.calls", bool(calls),
                          f"{label} {len(calls)} 条" if calls else f"无{label}（用 run spend 记账）"))
    out.append(approval_result(ep, "shots", "shots.approved"))
    return out


def probe(path: Path, exe: str | None = None) -> dict | None:
    exe = exe or find_tool("ffprobe")
    if not exe:
        return None
    cmd = [exe, "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height,r_frame_rate",
           "-show_entries", "format=duration", "-of", "json", str(path)]
    try:
        return json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout or "{}")
    except Exception:
        return None


def probe_audio(path: Path, exe: str | None = None) -> float | None:
    exe = exe or find_tool("ffprobe")
    if not exe:
        return None
    cmd = [exe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)]
    try:
        info = json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout or "{}")
        return float(info.get("format", {}).get("duration", 0)) or None
    except Exception:
        return None


def find_export(ep: EP) -> Path | None:
    d = ep.dir / "export"
    files = sorted([p for p in d.glob("*") if p.suffix.lower() in VIDEO_EXT]) if d.is_dir() else []
    return files[-1] if files else None


def has_audio_stream(path: Path) -> bool | None:
    exe = find_tool("ffprobe")
    if not exe:
        return None
    cmd = [exe, "-v", "error", "-select_streams", "a",
           "-show_entries", "stream=codec_type", "-of", "json", str(path)]
    try:
        info = json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout or "{}")
        return bool(info.get("streams"))
    except Exception:
        return None


def _loudness_result(export: Path) -> dict:
    ffm = find_tool("ffmpeg")
    if not ffm:
        return result("edit.loudness", None, "ffmpeg 不可用，跳过响度检查")
    loud = measure_loudness(ffm, export)
    if not loud:
        return result("edit.loudness", None,
                      "当前 ffmpeg 无 loudnorm（精简版），跳过响度检查；建议用完整 ffmpeg 复核")
    i, tp = loud
    return result("edit.loudness", -20 <= i <= -9 and tp <= -0.5,
                  f"{i:.1f} LUFS / 峰值 {tp:.1f} dBTP（目标 -14±4，峰值≤-0.5）")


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
    passed = re.search(r"结论[：:]\s*pass", t, re.I) is not None
    failed = re.search(r"结论[：:]\s*fail", t, re.I) is not None
    return [result("review.pass", passed and not failed, "结论 pass" if passed and not failed else "结论未通过或未填写")]


def checks_publish(ep: EP) -> list[dict]:
    out = []
    pub = ep.data.get("publish") or {}
    topics = pub.get("topics") or []
    cover = pub.get("cover")
    cover_ok = bool(cover) and ((ep.dir / cover).exists() or (ROOT / cover).exists())
    ok = bool(pub.get("title")) and len(topics) >= 2 and pub.get("aigc") is True and cover_ok
    det = []
    if not pub.get("title"):
        det.append("缺 title")
    if len(topics) < 2:
        det.append(f"话题 {len(topics)}<2")
    if pub.get("aigc") is not True:
        det.append("aigc 未置 true")
    if not cover_ok:
        det.append("cover 文件不存在")
    out.append(result("publish.fields", ok, "发布字段齐全" if ok else "；".join(det)))
    out.append(result("publish.music", bool(pub.get("music")), "音乐来源已记录" if pub.get("music") else "缺音乐来源"))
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
    "shots": checks_shots, "edit": checks_edit, "review": checks_review,
    "publish": checks_publish, "archive": lambda ep: [],
}


def extra_lipsync_framing(ep: EP) -> dict:
    rows = read_storyboard(ep)
    if not rows:
        return result("board.lipsync-framing", None, "无分镜表，跳过")
    bad = [r.get("shot_id") for r in rows
           if (r.get("line") or "").strip() and ("远" in (r.get("shot_type") or "") or "全" in (r.get("shot_type") or ""))]
    return result("board.lipsync-framing", not bad, "台词镜头均为近/中景" if not bad else f"台词镜头用了远景/全景：{bad}")


EXTRA_CHECKS = {"board.lipsync-framing": extra_lipsync_framing}


def run_checks(ep: EP) -> list[dict]:
    results = CHECKS.get(ep.status, lambda e: [])(ep)
    for name in ep.extra_checks.get(ep.status, []):
        fn = EXTRA_CHECKS.get(name)
        results.append(fn(ep) if fn else result(name, None, "未注册的专属检查，跳过"))
    budget = (ep.data.get("budget") or {}).get("credits")
    if budget is not None:
        used = float((ep.data.get("metrics") or {}).get("credits") or 0)
        results.append(result("budget.within", used <= float(budget), f"已用 {used:g} / 上限 {budget} credits"))
    return results


def attest_state(ep: EP) -> list[tuple[str, bool]]:
    got = ep.data.get("attestations", {})
    return [(cid, cid in got) for cid in ep.attest_required.get(ep.status, [])]


def next_action(ep: EP, results: list[dict], missing: list[str]) -> dict:
    fails = [r["id"] for r in results if r["status"] == "FAIL"]
    if ep.status == "archive":
        return {"id": "new_episode",
                "command": './studio/run new --series <系列> --id <集ID> --title "<标题>" --pipeline <管线>'}
    if fails:
        return {"id": "fix_checks", "command": f"./studio/run check {ep.dir}", "blockers": fails}
    if missing:
        return {"id": "attest",
                "command": f'./studio/run attest {ep.dir} {missing[0]} --note "<签核依据>"',
                "blockers": missing}
    return {"id": "advance", "command": f"./studio/run advance {ep.dir}"}


def print_report(ep: EP, results: list[dict]) -> None:
    stage = ep.status
    idx = ep.stages.index(stage) + 1 if stage in ep.stages else 0
    print(f"集：{ep.data.get('id')}  《{ep.data.get('title')}》")
    print(f"管线：{ep.pipeline_id}  声音：{ep.data.get('audio_mode', 'voiceover')}  阶段：{stage}（{STAGE_NAMES.get(stage, stage)}）  {idx}/{len(ep.stages)}")
    if stage in GUIDES:
        print(f"本步产出：{GUIDES[stage][1]}")
        print("怎么做：" + "｜".join(f"{i}) {s}" for i, s in enumerate(ACTION.get(stage, []), 1)))
        print(f"创作引导：./studio/run guide {ep.dir}")
    print("-" * 60)
    for r in results:
        print(f"[{r['status']:4}] {r['id']:26} {r['message']}")
    atts = attest_state(ep)
    if atts:
        print("-" * 60)
        for cid, ok in atts:
            print(f"[{'PASS' if ok else 'MISS'}] {cid}（人工签核）")
    fails = [r for r in results if r["status"] == "FAIL"]
    missing = [c for c, ok in atts if not ok]
    action = next_action(ep, results, missing)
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


def cmd_new(args) -> None:
    pipe = load_pipeline(args.pipeline)
    series_dir = ROOT / "series" / args.series
    ep_dir = series_dir / "episodes" / args.id
    if ep_dir.exists():
        sys.exit(f"[FAIL] 已存在：{ep_dir}")
    duration = args.duration or pipe.get("default_duration_s", 40)
    width, height = _parse_size(args.size) if args.size else (1080, 1920)
    fps = args.fps or 30
    if not (24 <= fps <= 120):
        sys.exit("[FAIL] --fps 支持 24–120")
    modes = pipe.get("audio_modes", {})
    mode = args.audio_mode or modes.get("default")
    allowed = modes.get("allowed", [])
    if mode and allowed and mode not in allowed:
        sys.exit(f"[FAIL] 管线 {pipe['id']} 不支持声音模式 {mode}；可选：{allowed}")
    dirs = ["audio", "edit", "export"]
    if "shots" in pipe["stages"]:
        dirs.append("shots")
    if pipe["id"] == "mv":
        dirs.append("music")
    if pipe["id"] == "montage":
        dirs.append("footage")
    if pipe["id"] == "localize":
        dirs.append("source")
    for sub in dirs:
        (ep_dir / sub).mkdir(parents=True, exist_ok=True)
    repl = {"{{TITLE}}": args.title, "{{ID}}": args.id, "{{SERIES}}": args.series, "{{DURATION}}": str(duration)}
    names = ["brief.md", "script.md", "review.md"]
    if "board" in pipe["stages"]:
        shutil.copyfile(TEMPLATES / "storyboard.csv", ep_dir / "storyboard.csv")
    if "audio" in pipe["stages"]:
        shutil.copyfile(TEMPLATES / "audio.csv", ep_dir / "audio.csv")
    for name in names:
        t = read_text(TEMPLATES / name)
        for k, v in repl.items():
            t = t.replace(k, v)
        (ep_dir / name).write_text(t, encoding="utf-8")
    bible = series_dir / "bible.md"
    if not bible.exists():
        t = read_text(TEMPLATES / "bible.md")
        for k, v in repl.items():
            t = t.replace(k, v)
        bible.write_text(t, encoding="utf-8")
    stages = list(pipe["stages"])
    if "archive" not in stages:
        stages.append("archive")
    data = {
        "id": args.id, "series": args.series, "title": args.title,
        "pipeline": pipe["id"], "status": stages[0], "stages": stages,
        "attest_required": pipe.get("attest", {}),
        "extra_checks": pipe.get("extra_checks", {}),
        "required_assets": pipe.get("required_assets", []),
        "audio_mode": mode,
        "provider_policy": "api",
        "budget": {"credits": None},
        "tool_calls": [],
        "target_duration_s": duration, "created": today(),
        "output": {"width": width, "height": height, "fps": fps},
        "history": [{"stage": stages[0], "entered": today()}],
        "locks": {"image_model": None, "video_model": None, "tts": None, "lipsync": None,
                  "editor": None, "seed": None, "asset_versions": {}, "toolchain": {}},
        "attestations": {}, "approvals": {},
        "publish": {"title": None, "topics": [], "aigc": False, "cover": None, "music": None},
        "metrics": {"takes_total": 0, "credits": 0, "minutes": 0, "review_rejections": 0,
                    "views_24h": None, "retention_3s": None, "retention_5s": None, "like_rate": None},
    }
    (ep_dir / "episode.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] 已创建（管线 {pipe['id']}｜{pipe['name']}）：{ep_dir}")
    print(f"工序：{' → '.join(stages)}")
    print(f"下一步：编辑 brief.md，然后 ./studio/run check {ep_dir}")


def cmd_output(args) -> None:
    """设定/调整输出规格（分辨率/帧率）；brief 确认随之失效。"""
    ep = resolve_ep(args.episode)
    if ep.status == "archive":
        sys.exit("[FAIL] 已归档，不能改输出规格")
    spec = dict(ep.data.get("output") or {"width": 1080, "height": 1920, "fps": 30})
    if args.size:
        w, h = _parse_size(args.size)
        spec["width"], spec["height"] = w, h
    if args.fps:
        if not (24 <= args.fps <= 120):
            sys.exit("[FAIL] --fps 支持 24–120")
        spec["fps"] = args.fps
    ep.data["output"] = spec
    ep.save()
    print(f"[OK] 输出规格：{spec['width']}×{spec['height']}（{_ratio_label(spec['width'], spec['height'])}）"
          f"{spec['fps']}fps，时长 {ep.data.get('target_duration_s', '?')}s")
    if (ep.data.get("approvals") or {}).get("brief"):
        print("提示：规格计入 brief 确认摘要，已确认的 brief 将失效，需用户重新 approve brief")


def cmd_status(args) -> None:
    rows = []
    for f in sorted((ROOT / "series").glob("*/episodes/*/episode.json")):
        d = json.loads(read_text(f))
        rows.append({"id": d.get("id"), "series": d.get("series"), "pipeline": d.get("pipeline"),
                     "title": d.get("title"), "status": d.get("status")})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    if not rows:
        print("暂无集。用 ./studio/run new --pipeline <管线> 创建。")
        return
    print(f"{'集ID':14} {'系列':10} {'管线':10} {'阶段':8} 标题")
    for r in rows:
        print(f"{r['id']:14} {str(r['series']):10} {str(r['pipeline']):10} {str(r['status']):8} {r['title']}")


def cmd_next(args) -> None:
    ep = resolve_ep(args.episode)
    results = run_checks(ep)
    atts = attest_state(ep)
    missing = [c for c, ok in atts if not ok]
    action = next_action(ep, results, missing)
    guide = str(ROOT / "studio" / "guides" / GUIDES[ep.status][0]) if ep.status in GUIDES else None
    if args.brief:
        print(f"{ep.data.get('id')}｜{ep.status}｜{action['command']}")
        return
    if args.json:
        print(json.dumps({"id": ep.data.get("id"), "pipeline": ep.pipeline_id, "status": ep.status,
                          "checks": results, "attest": atts, "action": action, "guide": guide},
                         ensure_ascii=False, indent=2))
        return
    print_report(ep, results)


def cmd_check(args) -> None:
    ep = resolve_ep(args.episode)
    results = run_checks(ep)
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print_report(ep, results)
    sys.exit(1 if any(r["status"] == "FAIL" for r in results) else 0)


def interactive_terminal() -> bool:
    """仅当输入输出都是真实终端时为真；AI/脚本管道执行一律拦截。"""
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except Exception:
        return False


def cmd_attest(args) -> None:
    ep = resolve_ep(args.episode)
    by = (args.by or "ai").strip()
    allowed = ep.attest_required.get(ep.status, [])
    if args.check_id not in allowed:
        sys.exit(f"[FAIL] 当前工序（{ep.status}）不接受签核 {args.check_id}；应签：{allowed or '无'}")
    if not args.note.strip():
        sys.exit("[FAIL] --note 必填：写明签核依据")
    ep.data.setdefault("attestations", {})[args.check_id] = {"by": by, "at": today(), "note": args.note.strip()}
    ep.save()
    print(f"[OK] 已签核 {args.check_id}（{by}，{today()}）")


def cmd_approve(args) -> None:
    """记录用户对创作方案的确认（AI 只能在用户明确确认后执行），锁定内容摘要。"""
    ep = resolve_ep(args.episode)
    sec = args.section
    if sec not in APPROVAL_SECTIONS:
        sys.exit(f"[FAIL] 未知确认项 {sec}；可选：{list(APPROVAL_SECTIONS)}")
    if not (args.note or "").strip():
        sys.exit("[FAIL] --note 必填：注明用户确认依据（如：用户于对话中回复“确认”）")
    digest = approval_digest(ep, sec)
    if digest is None:
        sys.exit(f"[FAIL] 未找到可确认的产物（{sec}）")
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
    code = f"{random.randint(1000, 9999)}"
    print(f"核对无误后输入确认码 {code} 表示本人确认并同意按此生产（终端执行时）；"
          f"对话中确认可由 AI 代执行并写明 --note。", flush=True)
    if interactive_terminal():
        try:
            ans = input().strip()
        except EOFError:
            sys.exit("[FAIL] 未收到确认输入，审批未记录")
        if ans != code:
            sys.exit("[FAIL] 确认码不匹配，审批未记录")
    ep.data.setdefault("approvals", {})[sec] = {
        "at": today(), "by": "owner", "via": "chat" if not interactive_terminal() else "terminal",
        "note": args.note.strip(), "digest": digest,
    }
    ep.save()
    print(f"[OK] 已确认 {label}（{today()}）；内容再改动将自动失效，需重新确认")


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
    results = run_checks(ep)
    fails = [r for r in results if r["status"] == "FAIL"]
    missing = [c for c, ok in attest_state(ep) if not ok]
    if fails or missing:
        print_report(ep, results)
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


def cmd_scaffold(args) -> None:
    ep = resolve_ep(args.episode)
    if "shots" not in ep.stages:
        sys.exit(f"[FAIL] 管线 {ep.pipeline_id} 不含生成工序，无需 scaffold")
    ids = expected_shots(ep)
    made = 0
    for sid in ids:
        d = ep.dir / "shots" / sid
        (d / "refs").mkdir(parents=True, exist_ok=True)
        (d / "takes").mkdir(parents=True, exist_ok=True)
        pm = d / "prompt.md"
        if not pm.exists():
            t = read_text(TEMPLATES / "shot-prompt.md")
            t = t.replace("{{SHOT_ID}}", sid)
            t = t.replace("{{IMAGE_MODEL}}", str(ep.data.get("locks", {}).get("image_model") or "待填"))
            t = t.replace("{{VIDEO_MODEL}}", str(ep.data.get("locks", {}).get("video_model") or "待填"))
            pm.write_text(t, encoding="utf-8")
            made += 1
    print(f"[OK] 已补建 {made} 个镜头骨架（共 {len(ids)} 镜）")


def cmd_env(args) -> None:
    caps = json.loads(read_text(ROOT / "studio" / "capabilities.json")).get("capabilities", {})
    rows = []
    for key, cap in caps.items():
        probe = (cap.get("probe") or {}).get("cmd")
        ok = None
        if probe:
            try:
                argv = shlex.split(probe)
                ok = subprocess.run(argv, capture_output=True, timeout=20).returncode == 0
            except Exception:
                ok = False
        rows.append({"capability": key, "ok": ok, "description": cap.get("description", ""),
                     "preferred": cap.get("preferred", {}), "hint": (cap.get("probe") or {}).get("hint")})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    ok_n = sum(1 for r in rows if r["ok"])
    print(f"Python {sys.version.split()[0]}｜能力可用 {ok_n}/{len(rows)}")
    print("-" * 64)
    for r in rows:
        state = "OK" if r["ok"] else ("MISS" if r["ok"] is False else "N/A ")
        p = r["preferred"]
        print(f"[{state}] {r['capability']:12} {r['description']}")
        print(f"       首选：{p.get('tool', '-')}（{p.get('interface', '-')}｜本机 {p.get('local', '-')}）")
        if r["ok"] is False and r["hint"]:
            print(f"       安装：{r['hint']}")
    provs = json.loads(read_text(ROOT / "studio" / "providers.json")).get("providers", [])
    print("-" * 64)
    print("第三方 API 密钥（只显示配置状态，不打印值）：")
    for p in provs:
        envname = (p.get("api") or {}).get("auth_env")
        if not envname:
            continue
        state = "OK" if os.environ.get(envname) else "MISS"
        print(f"[{state}] {p['id']:12} {envname}")


def load_providers() -> dict:
    return json.loads(read_text(ROOT / "studio" / "providers.json"))


def plan_candidates(cap: str) -> list[dict]:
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
            {"route": "programmatic", "tool": "remotion", "name": "Remotion", "note": "React 时间线；源码可得、商用需授权"},
            {"route": "programmatic", "tool": "hyperframes", "name": "HyperFrames", "note": "HTML 动画逐帧渲染 MP4"},
            {"route": "programmatic", "tool": "three", "name": "Three.js + 截帧", "note": "3D/视差/粒子"},
        ]
    return out


def cmd_plan(args) -> None:
    ep = resolve_ep(args.episode)
    need = PLAN_CAPS.get(ep.pipeline_id, [])
    plan = ep.data.get("tool_plan") or {}
    changed = False
    for item in args.set or []:
        if "=" not in item:
            sys.exit("[FAIL] --set 格式：能力=路线:工具，如 video=api:kling")
        cap, val = item.split("=", 1)
        if cap not in need:
            sys.exit(f"[FAIL] 管线 {ep.pipeline_id} 不需要 {cap}；可设置：{need}")
        route, _, tool = val.partition(":")
        cands = plan_candidates(cap)
        found = next((c for c in cands if c["route"] == route and c["tool"] == tool), None)
        if not tool or not found:
            opts = ", ".join(f"{c['route']}:{c['tool']}" for c in cands)
            sys.exit(f"[FAIL] {cap} 不支持 {val}；可选：{opts}")
        plan[cap] = {"route": route, "tool": tool, "model": found.get("model"), "name": found.get("name")}
        changed = True
    if args.auto:
        for cap in need:
            cands = plan_candidates(cap)
            if cands:
                c = cands[0]
                plan.setdefault(cap, {"route": c["route"], "tool": c["tool"],
                                      "model": c.get("model"), "name": c.get("name")})
        changed = True
    if changed:
        plan["confirmed"] = False
        ep.data["tool_plan"] = plan
        ep.save()
    if args.json:
        print(json.dumps({"pipeline": ep.pipeline_id, "needed": need, "plan": plan,
                          "candidates": {c: plan_candidates(c) for c in need}},
                         ensure_ascii=False, indent=2))
        return
    print(f"工具计划（管线 {ep.pipeline_id}）")
    for cap in need:
        sel = plan.get(cap)
        cur = f"{sel['route']}:{sel['tool']}" if sel else "未选"
        cands = "，".join(f"{c['route']}:{c['tool']}" for c in plan_candidates(cap))
        print(f"  {cap:8} 当前：{cur:20} 候选：{cands}")
    if args.confirm:
        missing = [c for c in need if not (plan.get(c) or {}).get("tool")]
        if missing:
            sys.exit(f"[FAIL] 还有未选：{missing}")
        plan["confirmed"] = True
        plan["confirmed_at"] = today()
        ep.data["tool_plan"] = plan
        ep.save()
        print("[OK] 工具计划已确认；后续工序按此执行（改计划需重新确认）")
    else:
        print("提示：未确认前 brief 门禁不放行。选好后 ./studio/run plan <ep> --confirm")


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
    cfg = load_providers()
    weights = cfg.get("policy", {}).get("weights", {})
    cands = [p for p in cfg.get("providers", [])
             if args.capability in (p.get("capabilities") or []) and not p.get("test_only")]
    if not cands:
        sys.exit(f"[FAIL] 没有支持 {args.capability} 的供应商")
    ranked = sorted(((weighted(p, weights), p) for p in cands), key=lambda x: -x[0])
    if args.json:
        print(json.dumps([{"id": p["id"], "score": s} for s, p in ranked], ensure_ascii=False, indent=2))
        return
    print(f"能力：{args.capability}")
    for i, (s, p) in enumerate(ranked, 1):
        print(f"{i}. {p['id']:12} {s:<6} {p.get('notes', '')}")
    best_score, best = ranked[0]
    print(f"\n推荐：{best['id']}（{best.get('name')}）")
    if args.episode:
        ep = resolve_ep(args.episode)
        ep.data.setdefault("locks", {}).setdefault("toolchain", {})[args.capability] = {
            "provider": best["id"], "model": (best.get("models") or {}).get(args.capability),
            "score": best_score, "picked": today(),
        }
        ep.save()
        print(f"[OK] 已写入 {ep.data.get('id')} 的 locks.toolchain.{args.capability}")


def cmd_spend(args) -> None:
    ep = resolve_ep(args.episode)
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


def cmd_mock(args) -> None:
    ep = resolve_ep(args.episode)
    stage = ep.status
    made = []

    def make(p: Path) -> None:
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
            made.append(str(p.relative_to(ep.dir)))

    if stage == "audio":
        for r in read_audio(ep) or []:
            f = (r.get("file") or "").strip()
            if f:
                make(ep.dir / f)
    elif stage == "shots":
        for sid in expected_shots(ep):
            make(ep.dir / "shots" / sid / "takes" / "take-01.mock.mp4")
    elif stage == "edit":
        make(ep.dir / "export" / f"{ep.data.get('id')}-final.mock.mp4")
    else:
        print(f"[SKIP] {stage} 是文本/资产工序，占位无意义；请填真实内容或换到 audio/shots/edit 再演练")
        return
    if not made:
        print("[OK] 当前工序无需补占位")
        return
    ep.data.setdefault("tool_calls", []).append(
        {"at": today(), "capability": "mock", "provider": "mock", "credits": 0,
         "note": f"演练占位：{stage}"})
    ep.save()
    print(f"[OK] 已生成 {len(made)} 个演练占位文件")
    for m in made:
        print(f"  - {m}")
    print("提示：带 .mock. 的文件会触发 publish.mock-assets 拦截；替换真实素材并删除占位后可发布。")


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
    print(read_text(path))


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

本项目使用 studio-flow 管理 AI 视频制作；完整守则见 `studio/AGENTS.md`。

- 进度唯一事实源：`series/**/episodes/*/episode.json`，禁止手改 `status`。
- 每道工序先 `./studio/run next <ep>` 看要点与下一步命令，再 `./studio/run guide <ep>` 看步骤。
- 红线：先声音后画面；生成类走第三方 API 并用 `spend` 记账；发布勾 AIGC；真人声音需书面授权。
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
    return json.loads(read_text(_plugins_root() / "manifest.json"))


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
        _copy_tree(ROOT / ".agents" / "skills", target / sr, dry, actions, f"{hid}: skills -> {sr}/")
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
            "- 红线：先声音后画面；生成类走 API 且 `spend` 记账；发布勾 AIGC；真人声音需授权。\n"
            "- 完整守则：`studio/AGENTS.md`。\n"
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
    meta = _plugin_meta()
    hosts = _load_hosts()
    chosen = _resolve_hosts(args.host, target)
    dry = args.dry_run
    if not dry:
        target.mkdir(parents=True, exist_ok=True)
    actions: list = []
    files: list = []

    if (target / "studio").exists() and not args.force:
        actions.append("SKIP  studio/（已存在；--force 覆盖框架文件，不动 series/assets）")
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
    snippet = "# studio-flow\n**/takes/*.mp4\n**/takes/*.mov\n**/export/*.mp4\n**/export/*.mov\n**/footage/*.mp4\n**/source/*.mp4\n"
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="studio/run", description="studio-flow AI 视频制作管线")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new", help="按管线新建一集")
    n.add_argument("--series", required=True)
    n.add_argument("--id", required=True)
    n.add_argument("--title", required=True)
    n.add_argument("--pipeline", default="portrait", help="portrait/drama/talking/montage/mv/localize")
    n.add_argument("--audio-mode", default=None, help="voiceover/native-av/tts-lipsync/music/source-audio")
    n.add_argument("--duration", type=int, default=0, help="目标时长（秒），缺省用管线默认值")
    n.add_argument("--size", default=None, help="分辨率，如 1080x1920（默认竖屏）")
    n.add_argument("--fps", type=int, default=0, help="帧率（默认 30）")
    n.set_defaults(func=cmd_new)

    oc = sub.add_parser("output", help="设定/调整输出规格（分辨率/帧率，brief 确认随之失效）")
    oc.add_argument("episode")
    oc.add_argument("--size", default=None, help="如 1080x1920 / 1920x1080 / 1080x1440")
    oc.add_argument("--fps", type=int, default=0)
    oc.set_defaults(func=cmd_output)

    s = sub.add_parser("status", help="全局看板")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    e = sub.add_parser("env", help="检测本机可用的制作能力（AI 调用前先跑）")
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=cmd_env)

    pr = sub.add_parser("providers", help="列出第三方供应商与加权评分")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=cmd_providers)

    pk = sub.add_parser("pick", help="按能力加权选择供应商，可写入集")
    pk.add_argument("episode", nargs="?")
    pk.add_argument("--capability", required=True)
    pk.add_argument("--json", action="store_true")
    pk.set_defaults(func=cmd_pick)

    pl = sub.add_parser("plan", help="计划阶段：推荐并确认本集工具计划")
    pl.add_argument("episode")
    pl.add_argument("--set", action="append", metavar="能力=路线:工具", help="如 video=api:kling 或 video=programmatic:remotion")
    pl.add_argument("--auto", action="store_true", help="按推荐一键选默认")
    pl.add_argument("--confirm", action="store_true")
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(func=cmd_plan)

    sp = sub.add_parser("spend", help="记录一次 API 调用与成本")
    sp.add_argument("episode")
    sp.add_argument("--capability", required=True)
    sp.add_argument("--provider", required=True)
    sp.add_argument("--credits", type=float, required=True)
    sp.add_argument("--model", default=None)
    sp.add_argument("--note", default="")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_spend)

    cl = sub.add_parser("calls", help="查看调用台账")
    cl.add_argument("episode")
    cl.add_argument("--json", action="store_true")
    cl.set_defaults(func=cmd_calls)

    mk = sub.add_parser("mock", help="为当前工序补演练占位（无 API 验证流程）")
    mk.add_argument("episode")
    mk.set_defaults(func=cmd_mock)

    g = sub.add_parser("guide", help="查看当前工序的创作引导")
    g.add_argument("episode", nargs="?")
    g.add_argument("--stage", default=None, choices=list(GUIDES.keys()))
    g.add_argument("--path", action="store_true", help="只输出文件路径")
    g.set_defaults(func=cmd_guide)

    ins = sub.add_parser("install", help="把 studio-flow 作为项目插件安装（按宿主精确投放）")
    ins.add_argument("--target", default=".", help="目标项目目录（默认当前目录）")
    ins.add_argument("--host", default="auto",
                     choices=["auto", "generic", "qoder", "claude-code", "codex", "kimi-code", "opencode", "zcode", "cursor", "all"],
                     help="宿主；auto 按目录检测")
    ins.add_argument("--with-example", action="store_true", help="复制示例系列")
    ins.add_argument("--dry-run", action="store_true")
    ins.add_argument("--force", action="store_true", help="覆盖已存在的框架文件（不动 series/assets）")
    ins.add_argument("--prune", action="store_true", help="清理上一次安装中当前宿主不再需要的文件")
    ins.set_defaults(func=cmd_install)

    ini = sub.add_parser("init", help="初始化项目（install 简写：默认当前目录、自动识别宿主）")
    ini.add_argument("target", nargs="?", default=".", help="目标项目目录（默认当前目录）")
    ini.add_argument("--host", default="auto",
                     choices=["auto", "generic", "qoder", "claude-code", "codex", "kimi-code", "opencode", "zcode", "cursor", "all"])
    ini.add_argument("--with-example", action="store_true")
    ini.add_argument("--dry-run", action="store_true")
    ini.add_argument("--force", action="store_true")
    ini.add_argument("--prune", action="store_true")
    ini.set_defaults(func=cmd_init)

    for name, fn in (("next", cmd_next), ("check", cmd_check)):
        sp = sub.add_parser(name, help="查看/运行当前工序门禁")
        sp.add_argument("episode")
        sp.add_argument("--json", action="store_true")
        if name == "next":
            sp.add_argument("--brief", action="store_true", help="单行输出，供 hook 注入")
        sp.set_defaults(func=fn)

    a = sub.add_parser("attest", help="记录签核（AI 自检 --by ai；owner 须在用户确认后记录）")
    a.add_argument("episode")
    a.add_argument("check_id")
    a.add_argument("--note", required=True)
    a.add_argument("--by", default="ai", help="ai（自检）或 owner（用户确认后记录）")
    a.set_defaults(func=cmd_attest)

    ap = sub.add_parser("approve", help="记录用户对创作方案的确认（用户确认后由 AI 执行，锁定摘要）")
    ap.add_argument("episode")
    ap.add_argument("section", choices=list(APPROVAL_SECTIONS))
    ap.add_argument("--note", required=True, help="用户确认依据，如：用户于对话中回复“确认”")
    ap.set_defaults(func=cmd_approve)

    ad = sub.add_parser("advance", help="通过门禁后推进工序")
    ad.add_argument("episode")
    ad.set_defaults(func=cmd_advance)

    sc = sub.add_parser("scaffold", help="按分镜表补建镜头目录与 prompt.md")
    sc.add_argument("episode")
    sc.set_defaults(func=cmd_scaffold)
    return p


def main() -> None:
    setup_stdout()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
