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
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "studio" / "templates"
PIPELINES = ROOT / "studio" / "pipelines"
ASSETS = ROOT / "assets"

STAGES = ["brief", "script", "board", "assets", "audio", "music",
          "model", "rig", "layout", "animate", "light", "render",
          "shots", "edit", "review", "publish", "archive"]
STAGE_NAMES = {
    "brief": "选题", "script": "剧本", "board": "分镜", "assets": "资产",
    "audio": "配音", "music": "配乐", "model": "建模", "rig": "绑定",
    "layout": "布局", "animate": "动画", "light": "灯光", "render": "渲染",
    "shots": "生成", "edit": "剪辑",
    "review": "审片", "publish": "发布", "archive": "归档",
}
ASSET_DIRS = {"character": "characters", "scene": "scenes", "prop": "props", "voice": "voices", "style": "styles"}
# 逐镜出画面的工序（AI 生成的 shots 与全 3D 线的五道工序共用 shots/Sxx/ 目录）
SHOT_STAGES = {"shots", "layout", "animate", "light", "render"}

PLAN_CAPS = {
    "portrait": ["image", "video", "render"],
    "drama": ["image", "video", "lipsync", "render"],
    "talking": ["image", "video", "lipsync", "render"],
    "graphic": ["render"],
    "montage": ["render"],
    "mv": ["image", "video", "music-gen", "render"],
    "localize": ["render"],
    "anime": ["3d", "render"],
}
CAP_TO_PROVIDER = {"image": "image-gen", "video": "image2video", "lipsync": "lipsync"}
LOCAL_CAPS = {"tts", "music-gen", "3d"}
# “run pipelines” 的展示顺序；未列出的管线按 id 排在后面
PIPELINE_ORDER = ["portrait", "drama", "talking", "graphic", "montage", "mv", "localize", "anime"]
TTS_MODES = {"voiceover", "tts-lipsync"}
VOICEBOX_DEFAULT = "http://127.0.0.1:17493"
VOICEBOX_ENV = "VOICEBOX_BASE_URL"
TTS_BASE_ENV = "STUDIO_FLOW_TTS_BASE_URL"
VOICEBOX_ENGINES = {"qwen", "qwen_custom_voice", "qwen_voice_design", "luxtts",
                    "chatterbox", "chatterbox_turbo", "tada", "kokoro", "omnivoice"}
VOICEBOX_ENGINE_ALIASES = {"qwen3-tts": "qwen", "qwen-tts": "qwen", "qwen3tts": "qwen"}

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
    "review": ["找 3 人做冷启动测试", "复检崩坏镜头与验收记录", "写结论 pass 或 fail"],
    "publish": ["封面/标题/话题/合集", "发布并截图留档", "24 小时后回填数据"],
}
SB_HEADER = ["shot_id", "dur_s", "character", "scene", "prop", "shot_type", "camera", "motion", "fx", "transition", "line", "audio_ref", "ref_images"]
MOTION_STILL = {"", "固定", "无", "static"}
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


def plan_caps(ep: "EP") -> list[str]:
    """计划需要确认的能力；tts 仅在声音模式确实走 TTS 时要求。"""
    caps = list(PLAN_CAPS.get(ep.pipeline_id, []))
    mode = ep.data.get("audio_mode") or "voiceover"
    if mode in TTS_MODES and "audio" in ep.stages and "tts" not in caps:
        caps.insert(caps.index("render") if "render" in caps else len(caps), "tts")
    return caps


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


FOOTAGE_EXT = {".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".webp"}
USER_AGENT = "studio-flow/1.2 (+https://github.com/fishlikewater/studio-flow)"


def footage_media(ep: EP) -> list[Path]:
    d = ep.dir / "footage"
    if not d.is_dir():
        return []
    return sorted(p for p in d.rglob("*")
                  if p.is_file() and p.suffix.lower() in FOOTAGE_EXT)


def _stock_get(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _search_pexels(cap: str, query: str, count: int, key: str) -> list[dict]:
    q = urllib.parse.quote(query)
    out: list[dict] = []
    if cap == "stock-video":
        data = _stock_get(
            f"https://api.pexels.com/videos/search?query={q}&per_page={count}&orientation=portrait",
            {"Authorization": key})
        for v in data.get("videos") or []:
            files = v.get("video_files") or []
            if not files:
                continue
            f = sorted(files, key=lambda x: (x.get("height") or 0, x.get("width") or 0))[-1]
            out.append({
                "provider": "pexels", "kind": "video", "id": str(v.get("id")),
                "title": (v.get("user") or {}).get("name") or f"pexels-{v.get('id')}",
                "width": f.get("width"), "height": f.get("height"),
                "duration": v.get("duration"),
                "author": (v.get("user") or {}).get("name") or "",
                "license": "Pexels License", "license_url": "https://www.pexels.com/license/",
                "page_url": v.get("url") or "",
                "download_url": f.get("link"), "ext": ".mp4",
            })
    else:
        data = _stock_get(
            f"https://api.pexels.com/v1/search?query={q}&per_page={count}&orientation=portrait",
            {"Authorization": key})
        for p in data.get("photos") or []:
            src = p.get("src") or {}
            out.append({
                "provider": "pexels", "kind": "image", "id": str(p.get("id")),
                "title": (p.get("alt") or f"pexels-{p.get('id')}")[:60],
                "width": p.get("width"), "height": p.get("height"), "duration": None,
                "author": p.get("photographer") or "",
                "license": "Pexels License", "license_url": "https://www.pexels.com/license/",
                "page_url": p.get("url") or "",
                "download_url": src.get("original") or src.get("large2x"), "ext": ".jpg",
            })
    return out


def _search_pixabay(cap: str, query: str, count: int, key: str) -> list[dict]:
    q = urllib.parse.quote(query)
    out: list[dict] = []
    if cap == "stock-video":
        data = _stock_get(
            f"https://pixabay.com/api/videos/?key={key}&q={q}&per_page={count}&safesearch=true")
        for h in data.get("hits") or []:
            v = (h.get("videos") or {}).get("large") or (h.get("videos") or {}).get("medium") or {}
            if not v.get("url"):
                continue
            out.append({
                "provider": "pixabay", "kind": "video", "id": str(h.get("id")),
                "title": (h.get("tags") or f"pixabay-{h.get('id')}")[:60],
                "width": v.get("width"), "height": v.get("height"),
                "duration": h.get("duration"),
                "author": h.get("user") or "",
                "license": "Pixabay License", "license_url": "https://pixabay.com/service/license-summary/",
                "page_url": h.get("pageURL") or "",
                "download_url": v.get("url"), "ext": ".mp4",
            })
    else:
        data = _stock_get(
            f"https://pixabay.com/api/?key={key}&q={q}&per_page={count}&image_type=photo&safesearch=true")
        for h in data.get("hits") or []:
            out.append({
                "provider": "pixabay", "kind": "image", "id": str(h.get("id")),
                "title": (h.get("tags") or f"pixabay-{h.get('id')}")[:60],
                "width": h.get("imageWidth"), "height": h.get("imageHeight"), "duration": None,
                "author": h.get("user") or "",
                "license": "Pixabay License", "license_url": "https://pixabay.com/service/license-summary/",
                "page_url": h.get("pageURL") or "",
                "download_url": h.get("largeImageURL") or h.get("webformatURL"), "ext": ".jpg",
            })
    return out


def _search_openverse(cap: str, query: str, count: int) -> list[dict]:
    if cap != "stock-image":
        sys.exit("[FAIL] Openverse 只有图片；视频请用 --provider pexels 或 pixabay")
    q = urllib.parse.quote(query)
    data = _stock_get(
        f"https://api.openverse.org/v1/images/?q={q}&page_size={count}&license_type=commercial")
    out = []
    for r in data.get("results") or []:
        lic = " ".join(x for x in ("CC", (r.get("license") or "").upper(),
                                   r.get("license_version") or "") if x).strip()
        ext = Path(urllib.parse.urlparse(r.get("url") or "").path).suffix or ".jpg"
        out.append({
            "provider": "openverse", "kind": "image", "id": str(r.get("id")),
            "title": (r.get("title") or "")[:60],
            "width": r.get("width"), "height": r.get("height"), "duration": None,
            "author": r.get("creator") or "",
            "license": lic.strip(), "license_url": r.get("license_url") or "",
            "page_url": r.get("foreign_landing_url") or "",
            "download_url": r.get("url"), "ext": ext,
        })
    return out


STOCK_SEARCH = {"pexels": _search_pexels, "pixabay": _search_pixabay, "openverse": _search_openverse}
STOCK_KEYS = {"pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY", "openverse": None}


def default_stock_provider() -> str:
    if os.environ.get("PEXELS_API_KEY", "").strip():
        return "pexels"
    if os.environ.get("PIXABAY_API_KEY", "").strip():
        return "pixabay"
    sys.exit("[FAIL] 未配置素材库密钥：设置 PEXELS_API_KEY 或 PIXABAY_API_KEY（Openverse 无密钥，仅图片，用 --provider openverse）")


def stock_search(provider: str, cap: str, query: str, count: int) -> list[dict]:
    fn = STOCK_SEARCH.get(provider)
    if not fn:
        sys.exit(f"[FAIL] 不支持的供应商 {provider}；可选：{', '.join(STOCK_SEARCH)}"
                 "（OpenMontage 请先用它下载到 footage/）")
    env_name = STOCK_KEYS.get(provider)
    key = os.environ.get(env_name, "").strip() if env_name else ""
    if env_name and not key:
        sys.exit(f"[FAIL] 缺少 {env_name}：{provider} 检索需要密钥（只走环境变量，不写入仓库）")
    return fn(cap, query, count, key) if provider != "openverse" else fn(cap, query, count)


def _download(url: str, dest: Path) -> tuple[str, int]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as f:
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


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
                body = read_text(pm)
                # 全 3D 管线：布局之后的动画/灯光/渲染参数仍会继续填写，不计入镜头确认摘要
                marker = re.search(r"<!--\s*布局锁定.*?-->", body, re.S)
                plan = body[:marker.start()] if marker else body.split("## take 记录")[0]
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


def voice_card_params(path: Path) -> dict | None:
    """声线卡里的 JSON 参数块（tool/profile_id/engine/model/language/seed）。"""
    if not path.is_file():
        return None
    m = re.search(r"```json\s*(.*?)```", read_text(path), re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(1).strip())
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _http_json(url: str, payload: dict | None = None, timeout: float = 180.0) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw.decode("utf-8")) if raw else {}


def _http_bytes(url: str, timeout: float = 120.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def _http_multipart(url: str, fields: dict, file_path: Path, timeout: float = 180.0) -> dict:
    """stdlib multipart 上传（Voicebox 样本/转写接口用）。"""
    boundary = f"----studioflow{uuid.uuid4().hex}"
    body = bytearray()
    for k, v in fields.items():
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8")
        body += str(v).encode("utf-8") + b"\r\n"
    body += f"--{boundary}\r\n".encode()
    body += (f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'
             "Content-Type: audio/wav\r\n\r\n").encode("utf-8")
    body += file_path.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=bytes(body),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw.decode("utf-8")) if raw else {}


def _mock_audio_path(ep: EP, file_rel: str) -> Path | None:
    if not (file_rel or "").strip():
        return None
    p = ep.dir / file_rel
    for suffix in (p.suffix, ".wav"):
        cand = p.with_name(p.stem + ".mock" + suffix)
        if cand.is_file():
            return cand
    return None


def _write_silent_wav(path: Path, seconds: float = 0.1, rate: int = 48000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))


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
    pid = ep.pipeline_id
    files = footage_media(ep)
    out: list[dict] = []
    if pid == "montage":
        out.append(result("assets.footage-dir", bool(files),
                          f"footage/ 素材 {len(files)} 个" if files else "footage/ 无素材（run fetch 或手工放入）"))
    else:
        required = ep.data.get("required_assets") or []
        missing = []
        for kind in required:
            d = ASSETS / ASSET_DIRS.get(kind, kind + "s")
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
                    if aid and not (ASSETS / kind / f"{aid}.md").exists():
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
        path = ASSETS / "voices" / f"{vid}.md"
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


def _audio_voice_sample(voice_ids: list[str]) -> dict:
    """参考样本体检：存在、3–30s、噪声底不高于 -42 dB（有 BGM 会克隆出杂音）。"""
    checked, problems = [], []
    for vid in voice_ids:
        path = ASSETS / "voices" / f"{vid}.md"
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
    if not checked:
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
    no_card = [v for v in voice_ids if not (ASSETS / "voices" / f"{v}.md").exists()]
    out.append(result("audio.voice-cards", not no_card, "声线卡齐全" if not no_card else f"缺声线卡：{no_card}"))
    out.append(_audio_voice_lock(ep, voice_ids))
    out.append(_audio_voice_sample(voice_ids))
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
        if path.suffix.lower() == ".wav":
            try:
                with wave.open(str(path), "rb") as w:
                    return w.getnframes() / float(w.getframerate() or 1) or None
            except Exception:
                return None
        return None
    cmd = [exe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)]
    try:
        info = json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout or "{}")
        return float(info.get("format", {}).get("duration", 0)) or None
    except Exception:
        return None


def _audio_stats(path: Path) -> dict:
    """用 ffmpeg astats 取峰值/RMS/噪声底（dB）；ffmpeg 不可用时返回空字典。"""
    exe = find_tool("ffmpeg")
    if not exe or not path.is_file():
        return {}
    try:
        r = subprocess.run([exe, "-hide_banner", "-i", str(path), "-af", "astats", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=60,
                           encoding="utf-8", errors="replace")
    except Exception:
        return {}
    out = {}
    for key, label in (("peak_db", "Peak level dB"), ("rms_db", "RMS level dB"),
                       ("noise_floor_db", "Noise floor dB")):
        vals = re.findall(rf"{label}:\s*(-?\d+(?:\.\d+)?)", r.stderr)
        if vals:
            out[key] = float(vals[-1])
    return out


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
    passed = re.search(r"结论[：:]\s*pass", t, re.I) is not None
    failed = re.search(r"结论[：:]\s*fail", t, re.I) is not None
    return [result("review.pass", passed and not failed, "结论 pass" if passed and not failed else "结论未通过或未填写")]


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
            card = ASSETS / kind / f"{aid}.md"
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
        card = ASSETS / "props" / f"{aid}.md"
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
        card = ASSETS / "characters" / f"{aid}.md"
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


CHECKS = {
    "brief": checks_brief, "script": checks_script, "board": checks_board,
    "assets": checks_assets, "audio": checks_audio, "music": checks_music,
    "model": checks_model, "rig": checks_rig, "layout": checks_layout,
    "animate": checks_animate, "light": checks_light, "render": checks_render,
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
        refs = re.findall(r"refs/([\w\-.]+\.(?:png|jpg|jpeg|webp))", ref_sec)
        if not refs:
            problems.append(f"{s}(未引用参考图)")
        elif "控制" not in ref_sec and "用途" not in ref_sec:
            problems.append(f"{s}(参考图未写用途)")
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
                card = ASSETS / kind / f"{aid}.md"
                if not card.exists():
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


EXTRA_CHECKS = {"board.lipsync-framing": extra_lipsync_framing,
                "shots.precheck": extra_shots_precheck,
                "shots.acceptance": extra_shots_acceptance}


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
    fps = args.fps or pipe.get("default_fps") or 30
    if not (24 <= fps <= 120):
        sys.exit("[FAIL] --fps 支持 24–120")
    modes = pipe.get("audio_modes", {})
    mode = args.audio_mode or modes.get("default")
    allowed = modes.get("allowed", [])
    if mode and allowed and mode not in allowed:
        sys.exit(f"[FAIL] 管线 {pipe['id']} 不支持声音模式 {mode}；可选：{allowed}")
    dirs = ["audio", "edit", "export", *[d for d in (pipe.get("dirs") or []) if d]]
    if SHOT_STAGES & set(pipe["stages"]):
        dirs.append("shots")
    if pipe["id"] == "mv":
        dirs.append("music")
    if pipe["id"] == "montage":
        dirs.append("footage")
    if pipe["id"] == "localize":
        dirs.append("source")
    for sub in dict.fromkeys(dirs):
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
        "schema": 2,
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
        "publish": {"title": None, "topics": [], "cover": None},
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


def _pipeline_rows() -> list[dict]:
    rows = []
    for f in PIPELINES.glob("*.json"):
        try:
            pipe = json.loads(read_text(f))
        except (json.JSONDecodeError, OSError):
            continue
        if pipe.get("id") and pipe.get("stages"):
            rows.append(pipe)
    rank = {pid: i for i, pid in enumerate(PIPELINE_ORDER)}
    rows.sort(key=lambda p: (rank.get(p.get("id"), len(rank)), str(p.get("id"))))
    return rows


def cmd_pipelines(args) -> None:
    rows = _pipeline_rows()
    if args.json:
        out = []
        for p in rows:
            stages = p.get("stages") or []
            out.append({
                "id": p.get("id"),
                "name": p.get("name"),
                "description": p.get("description", ""),
                "stages": stages,
                "stages_cn": [STAGE_NAMES.get(s, s) for s in stages],
                "default_duration_s": p.get("default_duration_s"),
                "default_fps": p.get("default_fps", 30),
                "audio_modes": p.get("audio_modes") or {},
            })
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    if not rows:
        print("暂无管线（studio/pipelines/*.json 为空）。")
        return
    print(f"管线（{len(rows)} 条，studio/pipelines/）")
    for p in rows:
        stages = " → ".join(STAGE_NAMES.get(s, s) for s in (p.get("stages") or []))
        print(f"\n{p.get('id'):10} {p.get('name', '')}")
        print(f"  工序：{stages}")
        if p.get("description"):
            print(f"  说明：{p['description']}")
    print('\n建集：./studio/run new --pipeline <id> --series <系列> --id <集ID> --title "<标题>"')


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


def cmd_precheck(args) -> None:
    ep = resolve_ep(args.episode)
    r = extra_shots_precheck(ep)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"[{r['status']}] {r['id']}  {r['message']}")
    sys.exit(1 if r["status"] == "FAIL" else 0)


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
    if not (SHOT_STAGES & set(ep.stages)):
        sys.exit(f"[FAIL] 管线 {ep.pipeline_id} 不含逐镜制作工序，无需 scaffold")
    pipe = load_pipeline(ep.pipeline_id)
    template = pipe.get("shot_template") or "shot-prompt.md"
    ids = expected_shots(ep)
    made = 0
    for sid in ids:
        d = ep.dir / "shots" / sid
        (d / "refs").mkdir(parents=True, exist_ok=True)
        (d / "takes").mkdir(parents=True, exist_ok=True)
        pm = d / "prompt.md"
        if not pm.exists():
            t = read_text(TEMPLATES / template)
            t = t.replace("{{SHOT_ID}}", sid)
            t = t.replace("{{IMAGE_MODEL}}", str(ep.data.get("locks", {}).get("image_model") or "待填"))
            t = t.replace("{{VIDEO_MODEL}}", str(ep.data.get("locks", {}).get("video_model") or "待填"))
            engine = ((ep.data.get("locks") or {}).get("toolchain") or {}).get("3d") or {}
            t = t.replace("{{ENGINE}}", str(engine.get("tool") or "Blender 待填"))
            pm.write_text(t, encoding="utf-8")
            made += 1
    print(f"[OK] 已补建 {made} 个镜头骨架（共 {len(ids)} 镜，模板 {template}）")


def cmd_env(args) -> None:
    caps = load_capabilities()
    keys = [args.capability] if args.capability else list(caps)
    unknown = [k for k in keys if k not in caps]
    if unknown:
        sys.exit(f"[FAIL] 未知能力：{unknown}；可选：{sorted(caps)}")
    rows = []
    for key in keys:
        cap = caps[key]
        entries = capability_entries(key)
        probed = [(e, probe_entry(e, cap)) for e in entries]
        cap_state = probe_entry({"probe": cap.get("probe")}, cap) if cap.get("probe") else None
        states = [s for _, s in probed] + ([cap_state] if cap_state is not None else [])
        ok = True if any(s is True for s in states) else (False if any(s is False for s in states) else None)
        available = [e for e, state in probed if state]
        rec = (available or entries or [None])[0]
        rows.append({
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
        })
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
        print(f"  {cap:10} 当前：{cur:20} 候选：{cands}")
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
    if args.capability in LOCAL_CAPS:
        cap = load_capabilities().get(args.capability) or {}
        entries = capability_entries(args.capability)
        if not entries:
            sys.exit(f"[FAIL] capabilities.json 没有 {args.capability} 候选")
        probed = [(e, probe_entry(e, cap)) for e in entries]
        available = [e for e, ok in probed if ok]
        best = (available or entries)[0]
        if args.json:
            print(json.dumps([{"id": e["id"], "tool": e.get("tool"), "route": e.get("route", "local"),
                               "available": ok} for e, ok in probed], ensure_ascii=False, indent=2))
            return
        print(f"能力：{args.capability}（本地/开源候选，按 auto_order + 探活）")
        for i, (e, ok) in enumerate(probed, 1):
            state = "OK" if ok else ("MISS" if ok is False else "N/A")
            print(f"{i}. [{state}] {e['id']:14} {e.get('tool', ''):20} {e.get('interface', '')}")
        print(f"\n推荐：{best['id']}（{best.get('tool')}）")
        if args.episode:
            ep = resolve_ep(args.episode)
            ep.data.setdefault("locks", {}).setdefault("toolchain", {})[args.capability] = {
                "provider": best["id"], "tool": best.get("tool"),
                "model": best.get("model"),
                "available": bool(available), "picked": today(),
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


def cmd_fetch(args) -> None:
    ep = resolve_ep(args.episode)
    cap = args.capability
    query = (args.query or "").strip()
    if not query:
        sys.exit("[FAIL] --query 必填：主体 + 场景 + 画面特征，如「老宅 门槛 特写」")
    count = max(1, min(20, int(args.max or 8)))
    provider = args.provider or default_stock_provider()
    try:
        cands = stock_search(provider, cap, query, count)
    except urllib.error.URLError as e:
        sys.exit(f"[FAIL] 检索失败（网络/密钥/配额）：{e}")
    if not cands:
        print(f"[SKIP] {provider} 未检索到「{query}」的结果")
        return

    print(f"检索 {provider}｜{'视频' if cap == 'stock-video' else '图片'}｜{query}｜{len(cands)} 条")
    for i, c in enumerate(cands, 1):
        spec = f"{c.get('width')}×{c.get('height')}"
        dur = f" {c['duration']}s" if c.get("duration") else ""
        print(f"[{i}] {spec}{dur}  {c['license']}  by {c['author'] or '?'}")
        print(f"    页面：{c['page_url']}")
        print(f"    文件：{c['download_url']}")

    if not args.pick:
        print("先给用户看清单；用户确认后执行：run fetch <ep> ... --pick 1,3")
        return

    picks = list(range(1, len(cands) + 1)) if args.pick.strip().lower() == "all" else [
        int(x) for x in re.split(r"[,，\s]+", args.pick.strip()) if x
    ]
    bad_picks = [i for i in picks if not (1 <= i <= len(cands))]
    if bad_picks:
        sys.exit(f"[FAIL] 序号越界：{bad_picks}（共 {len(cands)} 条）")

    downloaded = 0
    for i in picks:
        c = cands[i - 1]
        ext = c.get("ext") or ".mp4"
        name = f"{c['provider']}-{c['id']}{ext}"
        dest = ep.dir / "footage" / name
        if dest.exists():
            print(f"[SKIP] {name} 已存在")
            continue
        try:
            digest, size = _download(c["download_url"], dest)
        except urllib.error.URLError as e:
            print(f"[FAIL] 第 {i} 条下载失败：{e}")
            continue
        ep.data.setdefault("tool_calls", []).append({
            "at": today(), "capability": cap, "provider": c["provider"],
            "model": None, "credits": 0, "note": f"素材下载 {name}（{query}）",
        })
        downloaded += 1
        print(f"[OK] {name}  {size // 1024} KB  sha256:{digest[:12]}")
    if downloaded:
        ep.save()
    print("已下载到 footage/；素材原片不入库；分镜与剪辑引用相对路径。")


def _text_sha(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


def write_audio_rows(ep: EP, rows: list[dict]) -> None:
    with (ep.dir / "audio.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=AUDIO_HEADER, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in AUDIO_HEADER})


def _ensure_48k(src: Path, dst: Path) -> bool:
    ffm = find_tool("ffmpeg")
    if ffm:
        try:
            r = subprocess.run([ffm, "-y", "-loglevel", "error", "-i", str(src),
                                "-ar", "48000", "-c:a", "pcm_s16le", str(dst)],
                               capture_output=True, text=True, timeout=180,
                               encoding="utf-8", errors="replace")
            if r.returncode == 0 and dst.is_file():
                return True
        except Exception:
            pass
    if src != dst:
        shutil.copyfile(src, dst)
    return False


def _voicebox_status(base: str, gid: str, timeout: float = 10.0) -> dict | None:
    """读 /generate/{id}/status 的 SSE 首个事件；取不到返回 None。"""
    try:
        with urllib.request.urlopen(f"{base}/generate/{gid}/status", timeout=timeout) as r:
            for _ in range(8):
                line = r.readline().decode("utf-8", "replace").strip()
                if line.startswith("data:"):
                    return json.loads(line[5:].strip())
    except Exception:
        return None
    return None


def _voicebox_audio(base: str, resp: dict, dest: Path, timeout: float = 300.0) -> Path:
    """异步生成取音频：轮询 /audio/{id}，失败时用 /generate/{id}/status 判错。

    Voicebox 0.7.x 的 /generate 立即返回 status=generating；/history 不是稳定契约。
    """
    gid = resp.get("id") or resp.get("generation_id")
    status = str(resp.get("status") or "").lower()
    deadline = time.time() + timeout
    last_status = 0.0
    while True:
        ap = resp.get("audio_path")
        if ap and Path(str(ap)).is_file():
            shutil.copyfile(str(ap), str(dest))
            return dest
        if status in ("failed", "error", "cancelled"):
            raise RuntimeError(f"Voicebox 生成失败：{resp.get('error') or status}")
        if status in ("completed", "done", "success"):
            break
        if not gid:
            raise RuntimeError("响应里没有 generation id，无法取音频")
        if time.time() >= deadline:
            raise RuntimeError(f"Voicebox 生成超时（{timeout:.0f}s，status={status or 'unknown'}）")
        try:
            data = _http_bytes(f"{base}/audio/{gid}", timeout=60)
            if data:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                return dest
        except urllib.error.HTTPError as e:
            if e.code not in (404, 409, 425) and e.code < 500:
                raise
        except Exception:
            pass
        if time.time() - last_status >= 2:
            state = _voicebox_status(base, gid)
            if state:
                status = str(state.get("status") or "").lower()
                if status in ("failed", "error", "cancelled"):
                    raise RuntimeError(f"Voicebox 生成失败：{state.get('error') or status}")
            last_status = time.time()
        time.sleep(0.5)
    for _ in range(10):
        try:
            data = _http_bytes(f"{base}/audio/{gid}", timeout=60)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return dest
        except urllib.error.HTTPError as e:
            if e.code not in (404, 409, 425):
                raise
            time.sleep(0.5)
    raise RuntimeError("生成已完成但取不到音频（/audio/{id}）")


def tts_provider_entry(pid: str) -> dict | None:
    for entry in capability_entries("tts"):
        if entry.get("id") == pid:
            return entry
    return None


def voicebox_schema_enums(base: str) -> tuple[set[str] | None, set[str] | None]:
    """从运行中的 Voicebox 读 engine / model_size 枚举；失败返回 (None, None)。"""
    try:
        spec = _http_json(f"{base}/openapi.json", timeout=5)
        props = spec["components"]["schemas"]["GenerationRequest"]["properties"]
    except Exception:
        return None, None

    def values(field: str) -> set[str] | None:
        prop = props.get(field) or {}
        pat = prop.get("pattern")
        for alt in prop.get("anyOf") or []:
            pat = pat or alt.get("pattern")
        if not pat:
            return None
        body = str(pat).strip("^$")
        if body.startswith("(") and body.endswith(")"):
            body = body[1:-1]
        out = {re.sub(r"\\(.)", r"\1", x) for x in body.split("|") if x}
        return out or None

    return values("engine"), values("model_size")


def _http_post_bytes(url: str, payload: dict, timeout: float = 300.0) -> bytes:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _tts_base(args, entry: dict, style: str) -> str | None:
    """地址优先级：--base-url → 专用/通用环境变量 → 能力注册表 base_url → 内置默认。"""
    if args.base_url:
        return args.base_url.rstrip("/")
    envs = ([VOICEBOX_ENV] if style == "voicebox" else []) + [TTS_BASE_ENV]
    for name in envs:
        value = os.environ.get(name)
        if value:
            return value.rstrip("/")
    if entry.get("base_url"):
        return str(entry["base_url"]).rstrip("/")
    return VOICEBOX_DEFAULT if style == "voicebox" else None


def _tts_health(base: str, style: str) -> bool:
    return probe_http(f"{base}/health", 2.0) if style == "voicebox" else probe_http(f"{base}/v1/models", 3.0)


def cmd_tts(args) -> None:
    """按 audio.csv 逐句调用 TTS：Voicebox REST 或 OpenAI 兼容 /v1/audio/speech。"""
    ep = resolve_ep(args.episode)
    if ep.status != "audio":
        sys.exit(f"[FAIL] 当前工序是 {ep.status}；run tts 只在 audio 工序使用")
    mode = ep.data.get("audio_mode") or "voiceover"
    if mode not in TTS_MODES:
        sys.exit(f"[FAIL] audio_mode={mode} 不走 TTS（native-av / music / source-audio）")
    rows = read_audio(ep)
    if not rows:
        sys.exit("[FAIL] audio.csv 不存在或为空：先按 guide 填台词稿")
    locks = ep.data.setdefault("locks", {})
    chain = locks.setdefault("toolchain", {})
    planned = (ep.data.get("tool_plan") or {}).get("tts") or {}
    provider = args.provider or (chain.get("tts") or {}).get("provider") or planned.get("tool")
    style = args.api
    if not provider:
        provider = "openai-compatible" if style == "openai" else "voicebox"
    entry = tts_provider_entry(provider)
    if style == "auto":
        style = (entry or {}).get("api_style") or ("voicebox" if provider == "voicebox" else None)
    if style not in ("voicebox", "openai"):
        sys.exit(f"[FAIL] {provider or 'TTS 工具'} 没有内置适配器；"
                 f"可按 ./studio/run guide {ep.dir} 手工调用，"
                 "或用 --api openai --base-url <OpenAI 兼容地址>")
    base = _tts_base(args, entry or {}, style)
    if not base:
        sys.exit(f"[FAIL] OpenAI 兼容服务缺少地址：用 --base-url 或 {TTS_BASE_ENV}")
    if args.dry_run:
        print(f"[DRY] {style} {base}｜{len(rows)} 段；不会发起请求")
        return
    if not _tts_health(base, style):
        if style == "voicebox":
            sys.exit(f"[FAIL] Voicebox 不可达：{base}/health\n"
                     "先启动 Voicebox App（或 docker compose up）；安装与 API 见 studio/spec/audio-spec.md；"
                     f"也可用 {VOICEBOX_ENV} / {TTS_BASE_ENV} 或 --base-url 指定地址")
        sys.exit(f"[FAIL] OpenAI 兼容服务不可达：{base}/v1/models\n"
                 f"用 --base-url 或 {TTS_BASE_ENV} 指定地址")

    engine_choices, model_choices = voicebox_schema_enums(base) if style == "voicebox" else (None, None)
    allowed_engines = engine_choices or VOICEBOX_ENGINES
    allowed_models = model_choices or {"0.6B", "1.7B", "1B", "3B"}
    if style == "voicebox" and not model_choices:
        print("[WARN] 未取到 Voicebox 枚举（/openapi.json），模型/引擎交由服务端校验")
    if style == "openai" and (args.engine or args.seed is not None):
        print("[WARN] OpenAI 兼容路径不使用 --engine/--seed，已忽略")

    only = {x.strip() for x in re.split(r"[,，\s]+", args.only or "") if x.strip()}
    failures, generated, skipped = [], 0, 0
    adopted = False
    profiles: dict[str, str] = {}
    models: set[str] = set()
    languages: set[str] = set()
    engines: set[str] = set()
    seeds: set[int] = set()
    default_model = "0.6B" if style == "voicebox" else "tts-1"
    prev_tts = locks.get("tts") or {}
    segments = dict(prev_tts.get("segments") or {})
    try:
        csv_mtime = (ep.dir / "audio.csv").stat().st_mtime
    except OSError:
        csv_mtime = 0.0
    for r in rows:
        seg = (r.get("seg_id") or "").strip()
        text = (r.get("text") or "").strip()
        if only and seg not in only:
            continue
        if not text:
            failures.append(f"{seg}：text 为空")
            continue
        vid = (r.get("voice_id") or "").strip()
        card = ASSETS / "voices" / f"{vid}.md" if vid else None
        cp = voice_card_params(card) if card and card.is_file() else None
        tool = str((cp or {}).get("tool") or "").strip().lower()
        expected = ({"voicebox"} if style == "voicebox"
                    else {str(provider).lower(), "voicebox", "openai", "openai-compatible"})
        if tool and tool not in expected:
            failures.append(f"{seg}：声线卡工具 {tool} 与 {style} 调用不匹配")
            continue
        profile = args.profile or (cp or {}).get("profile_id")
        if not profile:
            failures.append(f"{seg}：声线卡缺 profile_id（或加 --profile）")
            continue
        profile = str(profile)
        lang = str(args.language or (cp or {}).get("language") or "zh").lower()
        model = str(args.model_size or (cp or {}).get("model") or default_model)
        engine = None
        instruct = None
        seed = None
        if style == "voicebox":
            model = model.upper()
            if model not in allowed_models:
                if model_choices:
                    failures.append(f"{seg}：model_size {model} 不支持；可用：{', '.join(sorted(allowed_models))}")
                    continue
            engine_raw = args.engine or (cp or {}).get("engine")
            if engine_raw:
                engine = VOICEBOX_ENGINE_ALIASES.get(str(engine_raw).lower(), str(engine_raw).lower())
                if engine not in allowed_engines:
                    if engine_choices:
                        failures.append(f"{seg}：engine {engine} 不支持；可用：{', '.join(sorted(allowed_engines))}")
                        continue
            instruct = (cp or {}).get("instruct")
            raw_seed = args.seed if args.seed is not None else (cp or {}).get("seed")
            if raw_seed not in ("", None):
                try:
                    seed = int(raw_seed)
                except (TypeError, ValueError):
                    failures.append(f"{seg}：seed {raw_seed!r} 不是整数")
                    continue
        profiles[vid or seg] = profile
        models.add(model)
        languages.add(lang)
        if engine:
            engines.add(engine)
        if seed is not None:
            seeds.add(seed)

        rel = (r.get("file") or "").strip() or f"audio/{seg}.wav"
        dest = ep.dir / rel
        if dest.suffix.lower() != ".wav":
            dest = dest.with_suffix(".wav")
        dest.parent.mkdir(parents=True, exist_ok=True)
        text_sha = _text_sha(text)
        prev = segments.get(seg) or {}
        same_text = prev.get("text_sha") == text_sha
        # 旧集没有 hash：以 audio.csv 的 mtime 兜底，改了台词（csv 更新）就重生成
        legacy_unchanged = (not prev.get("text_sha") and dest.is_file()
                            and dest.stat().st_mtime >= csv_mtime)
        if dest.is_file() and dest.stat().st_size >= 2048 and not args.force and (same_text or legacy_unchanged):
            if legacy_unchanged:
                entry = dict(prev) if prev else {"file": rel, "dur_s": r.get("dur_s", ""), "adopted": True}
                entry["text_sha"] = text_sha
                segments[seg] = entry
                adopted = True
            skipped += 1
            continue
        if prev.get("text_sha") and not same_text:
            print(f"[REGEN] {seg}：台词已改动，重新生成")

        raw = ep.dir / "audio" / f".{seg}.raw"
        try:
            if style == "voicebox":
                payload = {"profile_id": profile, "text": text, "language": lang, "model_size": model}
                if engine:
                    payload["engine"] = engine
                if instruct:
                    payload["instruct"] = instruct
                if seed is not None:
                    payload["seed"] = seed
                resp = _http_json(f"{base}/generate", payload, timeout=300)
                _voicebox_audio(base, resp, raw)
            else:
                payload = {"model": model, "voice": profile, "input": text, "response_format": "wav"}
                raw.write_bytes(_http_post_bytes(f"{base}/v1/audio/speech", payload))
            if not _ensure_48k(raw, dest):
                print(f"[WARN] {seg}：未转成 48kHz（ffmpeg 不可用或失败），剪辑时统一重采样")
            raw.unlink(missing_ok=True)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            failures.append(f"{seg}：HTTP {e.code} {detail}")
            continue
        except Exception as e:
            failures.append(f"{seg}：{e}")
            continue
        actual = probe_audio(dest)
        r["file"] = str(dest.relative_to(ep.dir)).replace("\\", "/")
        if actual:
            r["dur_s"] = f"{actual:.2f}".rstrip("0").rstrip(".")
        segments[seg] = {
            "text_sha": text_sha, "file": r["file"], "dur_s": r.get("dur_s", ""),
            "profile": profile, "model": model, "language": lang,
            "seed": seed if seed is not None else "", "generated_at": today(),
        }
        ep.data.setdefault("tool_calls", []).append({
            "at": today(), "capability": "tts", "provider": provider,
            "model": model, "credits": 0,
            "note": f"{seg} {len(text)}字 profile={profile} api={style}",
        })
        generated += 1
        print(f"[OK] {seg} -> {r['file']}" + (f"（{actual:.2f}s）" if actual else ""))

    if generated:
        write_audio_rows(ep, rows)
        primary = sorted(models)[0] if models else default_model
        record = {"tool": provider, "api": style, "model": primary, "sample_rate": 48000,
                  "engines": sorted(engines), "languages": sorted(languages),
                  "seeds": sorted(seeds), "profiles": profiles, "segments": segments}
        locks["tts"] = record
        chain_record = {k: v for k, v in record.items() if k != "segments"}
        chain["tts"] = {"provider": provider, **chain_record,
                        "tool": (entry or {}).get("tool") or provider, "picked": today()}
        ep.save()
    elif adopted:
        prev_tts["segments"] = segments
        locks["tts"] = prev_tts
        ep.save()
    print(f"完成：生成 {generated}｜跳过已存在 {skipped}｜失败 {len(failures)}")
    for f in failures:
        print(f"[FAIL] {f}")
    if failures:
        sys.exit(1)


def _posix(p: Path) -> str:
    return str(p).replace("\\", "/")


def _convert_sample(src: Path, dst: Path, clean: bool, rnnoise_model: str | None) -> bool:
    """统一为 48kHz 单声道 16-bit wav；clean 时做高通/FFT 降噪/响度标准化。"""
    ffm = find_tool("ffmpeg")
    if not ffm:
        if src.suffix.lower() == ".wav" and not clean and not rnnoise_model:
            if src != dst:
                shutil.copyfile(src, dst)
            return True
        return False
    filters = []
    cwd = None
    if clean:
        filters.append("highpass=f=70")
    if rnnoise_model:
        rp = Path(rnnoise_model).expanduser()
        if rp.is_file():
            cwd = str(rp.parent)
            filters.append(f"arnndn=m='{rp.name}':mix=0.85")
        else:
            filters.append(f"arnndn=m='{rnnoise_model}':mix=0.85")
    if clean:
        filters += ["afftdn=nf=-50", "lowpass=f=11000", "loudnorm=I=-20:TP=-2:LRA=11"]
    cmd = [ffm, "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "48000"]
    if filters:
        cmd += ["-af", ",".join(filters)]
    cmd += ["-c:a", "pcm_s16le", str(dst)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=cwd,
                           encoding="utf-8", errors="replace")
        return r.returncode == 0 and dst.is_file()
    except Exception:
        return False


def _prepare_sample(src: Path, separate: bool, clean: bool,
                    rnnoise_model: str | None) -> tuple[Path, Path]:
    """返回 (处理后的 wav, 临时目录)；调用方负责 rmtree 临时目录。"""
    work = Path(tempfile.mkdtemp(prefix="sf-voice-"))
    current = src
    if separate:
        if importlib.util.find_spec("demucs") is None:
            shutil.rmtree(work, ignore_errors=True)
            sys.exit("[FAIL] 未安装 demucs：python -m pip install --user demucs（或去掉 --separate）")
        ffm = find_tool("ffmpeg")
        if not ffm:
            shutil.rmtree(work, ignore_errors=True)
            sys.exit("[FAIL] --separate 需要 ffmpeg 先转 44.1kHz wav")
        raw = work / "input.wav"
        conv = subprocess.run([ffm, "-y", "-loglevel", "error", "-i", str(src),
                               "-ac", "2", "-ar", "44100", str(raw)],
                              capture_output=True, timeout=300)
        if conv.returncode != 0 or not raw.is_file():
            shutil.rmtree(work, ignore_errors=True)
            sys.exit("[FAIL] 样本转 44.1kHz wav 失败（--separate 前置步骤）")
        outdir = work / "demucs"
        r = subprocess.run([sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs",
                            "-o", str(outdir), str(raw)],
                           capture_output=True, text=True, timeout=1800,
                           encoding="utf-8", errors="replace")
        vocals = outdir / "htdemucs" / "input" / "vocals.wav"
        if r.returncode != 0 or not vocals.is_file():
            shutil.rmtree(work, ignore_errors=True)
            sys.exit(f"[FAIL] demucs 分离失败：{(r.stderr or '')[-400:]}")
        current = vocals
    prepared = work / "prepared.wav"
    if not _convert_sample(current, prepared, clean, rnnoise_model):
        shutil.rmtree(work, ignore_errors=True)
        sys.exit("[FAIL] 样本转码失败（需要 ffmpeg；非 wav 且 ffmpeg 缺失时无法处理）")
    return prepared, work


def cmd_voice(args) -> None:
    """从参考样本创建 Voicebox 克隆声线：清洗 → 转写 → 建档案 → 传样本 → 写声线卡。"""
    ep = resolve_ep(args.episode)
    allowed = ep.status == "assets" or ("assets" not in ep.stages and ep.status == "audio")
    if not allowed:
        sys.exit(f"[FAIL] 当前工序是 {ep.status}；run voice 在 assets 工序（无 assets 的管线可在 audio）创建声线卡")
    vid = (args.id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", vid):
        sys.exit("[FAIL] --id 只允许字母/数字/下划线/连字符，如 voice-narrator")
    src = Path(args.sample).expanduser()
    if not src.is_file():
        sys.exit(f"[FAIL] 样本不存在：{args.sample}")
    if not args.reference_text and not args.transcribe:
        sys.exit("[FAIL] 需要 --reference-text（样本逐字稿）或 --transcribe（调用 Voicebox Whisper）")
    card = ASSETS / "voices" / f"{vid}.md"
    if card.exists() and not args.force:
        sys.exit(f"[FAIL] 声线卡已存在：{_posix(card.relative_to(ROOT))}；要重做加 --force")

    lang = (args.language or "zh").lower()
    engine = VOICEBOX_ENGINE_ALIASES.get(str(args.engine or "qwen").lower(), str(args.engine or "qwen").lower())
    model = str(args.model_size or "0.6B").upper()
    entry = tts_provider_entry("voicebox") or {}
    base = _tts_base(args, entry, "voicebox")
    if not base:
        sys.exit(f"[FAIL] Voicebox 地址缺失：用 --base-url 或 {VOICEBOX_ENV}")

    if args.dry_run:
        print(f"[DRY] 将处理 {src} → assets/voices/samples/{vid}.wav"
              f"（separate={args.separate} clean={args.clean} rnnoise={bool(args.rnnoise_model)}）")
        print(f"[DRY] 将调用 {base} 建 profile、上传样本，并写声线卡 {_posix(card.relative_to(ROOT))}")
        return
    if not _tts_health(base, "voicebox"):
        sys.exit(f"[FAIL] Voicebox 不可达：{base}/health；先启动 Voicebox 或用 --base-url 指定地址")

    prepared, work = _prepare_sample(src, args.separate, args.clean, args.rnnoise_model)
    dst = ASSETS / "voices" / "samples" / f"{vid}.wav"
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(prepared, dst)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    dur = probe_audio(dst)
    stats = _audio_stats(dst)
    nf = stats.get("noise_floor_db")
    peak = stats.get("peak_db")
    if dur is not None and not (3.0 <= dur <= 30.0):
        sys.exit(f"[FAIL] 样本 {dur:.1f}s；允许 3–30s，建议 5–15s（先裁剪）")
    if dur is not None and not (5.0 <= dur <= 15.0):
        print(f"[WARN] 样本 {dur:.1f}s，建议 5–15s")
    if nf is not None and nf > -42.0:
        sys.exit(f"[FAIL] 样本背景声偏大（噪声底 {nf:.1f} dB > -42）；加 --separate/--clean 重做")
    if peak is not None and peak > -0.5:
        print(f"[WARN] 样本峰值 {peak:.1f} dB，可能削波")

    ref = ""
    if args.reference_text:
        ref = args.reference_text.strip()
        if ref.startswith("@"):
            ref = read_text(Path(ref[1:])).strip()
    if not ref:
        try:
            res = _http_multipart(f"{base}/transcribe",
                                  {"language": lang, "model": args.stt_model}, dst)
            ref = str(res.get("text") or "").strip()
        except Exception as e:
            sys.exit(f"[FAIL] 转写失败：{e}；可先用 --reference-text 提供逐字稿")
        if not ref:
            sys.exit("[FAIL] 转写结果为空；请用 --reference-text 提供逐字稿")

    try:
        prof = _http_json(f"{base}/profiles", {
            "name": args.name or vid, "language": lang, "voice_type": "cloned",
            "description": f"studio-flow {vid}",
        }, timeout=60)
        pid = str(prof.get("id") or "")
        if not pid:
            sys.exit(f"[FAIL] Voicebox 未返回 profile_id：{prof}")
        _http_multipart(f"{base}/profiles/{pid}/samples", {"reference_text": ref}, dst)
    except Exception as e:
        sys.exit(f"[FAIL] 建声线/传样本失败：{e}")

    sample_rel = _posix(dst.relative_to(ROOT))
    meta = {"tool": "voicebox", "profile_id": pid, "engine": engine, "model": model,
            "language": lang, "seed": args.seed, "sample": sample_rel,
            "sample_dur_s": round(dur, 2) if dur else None,
            "sample_noise_floor_db": round(nf, 1) if nf is not None else None,
            "reference_text": ref}
    if args.instruct:
        meta["instruct"] = args.instruct
    lines = [
        f"# 声线卡：{vid}", "",
        f"- 来源：{src.name}",
        "- 克隆工具：Voicebox",
        f"- 参数：engine={engine} / model={model} / language={lang} / seed={args.seed}",
        f"- 参考样本：{sample_rel}", "",
        "## 机器参数（`./studio/run tts` 与 `audio.voice-lock` 读取）", "",
        "```json", json.dumps(meta, ensure_ascii=False), "```", "",
        "- 同集所有声线卡 tool 必须一致；换工具或档案需重跑音频并重新签核。", "",
    ]
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text("\n".join(lines), encoding="utf-8")
    ep.data.setdefault("tool_calls", []).append({
        "at": today(), "capability": "tts", "provider": "voicebox", "model": model, "credits": 0,
        "note": f"voice-create {vid} profile={pid} sample={sample_rel}",
    })
    ep.save()
    print(f"[OK] 声线卡 {_posix(card.relative_to(ROOT))}｜profile={pid}")
    qc = sample_rel
    if dur is not None:
        qc += f"｜{dur:.2f}s"
    if nf is not None:
        qc += f"｜噪声底 {nf:.1f} dB"
    print(f"     样本 {qc}")
    print(f"     参考文本：{ref[:60]}{'…' if len(ref) > 60 else ''}")


def cmd_migrate(args) -> None:
    """把旧集 episode.json 补齐到当前 schema；不覆盖已有字段。"""
    ep = resolve_ep(args.episode)
    d = ep.data
    changed: list[str] = []

    def fill(key: str, value) -> None:
        if key not in d:
            d[key] = value
            changed.append(key)

    pipe_file = PIPELINES / f"{ep.pipeline_id}.json"
    pipe = json.loads(read_text(pipe_file)) if pipe_file.exists() else {}
    fill("schema", 2)
    fill("audio_mode", (pipe.get("audio_modes") or {}).get("default") or "voiceover")
    fill("required_assets", pipe.get("required_assets") or [])
    fill("attest_required", pipe.get("attest") or {})
    fill("extra_checks", pipe.get("extra_checks") or {})
    fill("provider_policy", "api")
    fill("budget", {"credits": None})
    fill("tool_calls", [])
    fill("tool_plan", {})
    fill("approvals", {})
    fill("output", {"width": 1080, "height": 1920, "fps": 30})
    locks = d.setdefault("locks", {})
    for key, value in {"image_model": None, "video_model": None, "tts": None, "lipsync": None,
                       "editor": None, "seed": None, "asset_versions": {}, "toolchain": {}}.items():
        if key not in locks:
            locks[key] = value
            changed.append(f"locks.{key}")
    metrics = d.setdefault("metrics", {})
    for key in ("takes_total", "credits", "minutes", "review_rejections"):
        if key not in metrics:
            metrics[key] = 0
            changed.append(f"metrics.{key}")
    pub = d.setdefault("publish", {})
    for key, value in {"title": None, "topics": [], "cover": None}.items():
        if key not in pub:
            pub[key] = value
            changed.append(f"publish.{key}")
    if args.dry_run:
        print(f"[DRY] {ep.data.get('id')} 需补齐：{changed or '无需变更'}")
        return
    if changed:
        ep.save()
    print(f"[OK] {ep.data.get('id')} 补齐 {len(changed)} 项：{changed or '无需变更'}")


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
            rel = (r.get("file") or "").strip()
            base = Path(rel) if rel else Path("audio") / f"{r.get('seg_id') or 'seg'}.wav"
            p = ep.dir / base.with_name(base.stem + ".mock.wav")
            if not p.exists():
                _write_silent_wav(p)
                made.append(str(p.relative_to(ep.dir)))
    elif stage == "shots":
        for sid in expected_shots(ep):
            make(ep.dir / "shots" / sid / "takes" / "take-01.mock.mp4")
    elif stage == "animate":
        for sid in expected_shots(ep):
            make(ep.dir / "shots" / sid / "takes" / f"{sid}-anim.mock.mp4")
    elif stage == "render":
        for sid in expected_shots(ep):
            make(ep.dir / "shots" / sid / "takes" / f"{sid}-final.mock.mp4")
    elif stage == "edit":
        make(ep.dir / "export" / f"{ep.data.get('id')}-final.mock.mp4")
    else:
        print(f"[SKIP] {stage} 是文本/资产工序，占位无意义；请填真实内容或换到 audio/animate/shots/render/edit 再演练")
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
    if stage == "audio":
        print("audio.csv 未改：audio.files 会把这些行的 .mock.wav 视为演练占位并跳过；真实合成后删除占位。")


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
    info = {
        "version": current,
        "python": sys.version.split()[0],
        "install": "npm" if _is_npm_install() else "source",
        "root": str(ROOT),
        "project": project,
    }
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
        return
    where = "npm 全局" if info["install"] == "npm" else "源码仓库"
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="studio/run", description="studio-flow AI 视频制作管线")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new", help="按管线新建一集")
    n.add_argument("--series", required=True)
    n.add_argument("--id", required=True)
    n.add_argument("--title", required=True)
    n.add_argument("--pipeline", default="portrait",
                   help="管线 id（用 ./studio/run pipelines 查看）：portrait/drama/talking/graphic/montage/mv/localize/anime")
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

    pis = sub.add_parser("pipelines", help="列出全部制作管线（工序、说明与默认规格）")
    pis.add_argument("--json", action="store_true")
    pis.set_defaults(func=cmd_pipelines)

    e = sub.add_parser("env", help="检测本机可用的制作能力（AI 调用前先跑）")
    e.add_argument("--json", action="store_true")
    e.add_argument("--capability", default=None, help="只检测指定能力，如 tts")
    e.set_defaults(func=cmd_env)

    pr = sub.add_parser("providers", help="列出第三方供应商与加权评分")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=cmd_providers)

    pk = sub.add_parser("pick", help="按能力选择工具：画面走 providers 评分，tts/music-gen 走 capabilities 探活")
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

    fe = sub.add_parser("fetch", help="检索免费素材库（Pexels/Pixabay/Openverse）并下载到 footage/")
    fe.add_argument("episode")
    fe.add_argument("--capability", choices=["stock-video", "stock-image"], default="stock-video")
    fe.add_argument("--query", required=True, help="主体 + 场景 + 画面特征，如「老宅 门槛 特写」")
    fe.add_argument("--max", type=int, default=8, help="返回候选数（1–20，默认 8）")
    fe.add_argument("--provider", choices=["pexels", "pixabay", "openverse"], default=None,
                    help="默认取已配置密钥的供应商；Openverse 无密钥仅图片")
    fe.add_argument("--pick", default=None, help="下载候选序号（如 1,3 或 all）；用户确认后再执行")
    fe.set_defaults(func=cmd_fetch)

    mk = sub.add_parser("mock", help="为当前工序补演练占位（无 API 验证流程）")
    mk.add_argument("episode")
    mk.set_defaults(func=cmd_mock)

    tt = sub.add_parser("tts", help="按 audio.csv 逐句调用 TTS（内置 Voicebox REST 适配器）")
    tt.add_argument("episode")
    tt.add_argument("--provider", default=None, help="如 voicebox / openai-compatible；缺省读 locks/plan/自动探活")
    tt.add_argument("--api", choices=["auto", "voicebox", "openai"], default="auto",
                    help="调用协议；auto 按能力注册表 api_style")
    tt.add_argument("--base-url", default=None,
                    help=f"服务地址（默认 ${VOICEBOX_ENV} / ${TTS_BASE_ENV} 或能力注册表 base_url）")
    tt.add_argument("--profile", default=None, help="覆盖声线卡的 profile_id（OpenAI 兼容路径即 voice 名）")
    tt.add_argument("--engine", default=None,
                    help="Voicebox 引擎：qwen / qwen_custom_voice / qwen_voice_design / luxtts / "
                         "chatterbox / chatterbox_turbo / tada / kokoro / omnivoice")
    tt.add_argument("--model-size", default=None,
                    help="Voicebox 模型（0.6B/1.7B/1B/3B）或 OpenAI 兼容服务的 model id")
    tt.add_argument("--language", default=None, help="如 zh/en/ja/ko；缺省读声线卡")
    tt.add_argument("--seed", type=int, default=None)
    tt.add_argument("--only", default=None, help="只生成指定段，如 A01,A03")
    tt.add_argument("--force", action="store_true", help="覆盖已存在的音频")
    tt.add_argument("--dry-run", action="store_true")
    tt.set_defaults(func=cmd_tts)

    vo = sub.add_parser("voice", help="从参考样本创建 Voicebox 克隆声线并写声线卡（assets 工序）")
    vo.add_argument("episode")
    vo.add_argument("--id", required=True, help="声线 id，如 voice-narrator")
    vo.add_argument("--name", default=None, help="Voicebox 里的显示名，默认同 --id")
    vo.add_argument("--sample", required=True, help="参考音频（建议 5–15s 干净人声）")
    vo.add_argument("--reference-text", default=None,
                    help="样本逐字稿；以 @ 开头按 UTF-8 文本文件读取")
    vo.add_argument("--transcribe", action="store_true", help="用 Voicebox Whisper 自动转写样本")
    vo.add_argument("--stt-model", default="small", help="转写模型 base/small/medium/large/turbo")
    vo.add_argument("--language", default="zh")
    vo.add_argument("--engine", default="qwen")
    vo.add_argument("--model-size", default="0.6B")
    vo.add_argument("--seed", type=int, default=42)
    vo.add_argument("--instruct", default=None)
    vo.add_argument("--separate", action="store_true", help="用 demucs 分离人声（去除 BGM）")
    vo.add_argument("--clean", action="store_true", help="高通 + FFT 降噪 + 响度标准化")
    vo.add_argument("--rnnoise-model", default=None, help="RNNoise .rnnn 模型路径（配合 --clean）")
    vo.add_argument("--base-url", default=None, help=f"Voicebox 地址（默认 ${VOICEBOX_ENV} 或注册表）")
    vo.add_argument("--force", action="store_true", help="覆盖已有声线卡并新建 profile")
    vo.add_argument("--dry-run", action="store_true")
    vo.set_defaults(func=cmd_voice)

    mg = sub.add_parser("migrate", help="把旧集 episode.json 补齐到当前 schema（不覆盖已有字段）")
    mg.add_argument("episode")
    mg.add_argument("--dry-run", action="store_true")
    mg.set_defaults(func=cmd_migrate)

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

    syn = sub.add_parser("sync", help="同步已安装项目的框架文件（保留 series/、assets/）")
    syn.add_argument("target", nargs="?", default=".", help="项目目录（默认当前目录）")
    syn.add_argument("--host", default=None, help="覆盖安装记录中的宿主（默认沿用 install.json）")
    syn.add_argument("--dry-run", action="store_true")
    syn.set_defaults(func=cmd_sync)

    for name, fn in (("next", cmd_next), ("check", cmd_check)):
        sp = sub.add_parser(name, help="查看/运行当前工序门禁")
        sp.add_argument("episode")
        sp.add_argument("--json", action="store_true")
        if name == "next":
            sp.add_argument("--brief", action="store_true", help="单行输出，供 hook 注入")
        sp.set_defaults(func=fn)

    pc = sub.add_parser("precheck", help="生成前一致性检查（模型/风格/参考/资产锚点）")
    pc.add_argument("episode")
    pc.add_argument("--json", action="store_true")
    pc.set_defaults(func=cmd_precheck)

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
    ap.add_argument("--terminal", action="store_true", help="本人在终端确认时标记（默认按对话确认记录）")
    ap.set_defaults(func=cmd_approve)

    ad = sub.add_parser("advance", help="通过门禁后推进工序")
    ad.add_argument("episode")
    ad.set_defaults(func=cmd_advance)

    sc = sub.add_parser("scaffold", help="按分镜表补建镜头目录与 prompt.md")
    sc.add_argument("episode")
    sc.set_defaults(func=cmd_scaffold)

    ver = sub.add_parser("version", help="查看当前版本、Python 与项目框架版本")
    ver.add_argument("--path", default=".", help="要检查的项目目录（默认当前目录）")
    ver.add_argument("--json", action="store_true")
    ver.set_defaults(func=cmd_version)

    up = sub.add_parser("upgrade", help="检查并升级 npm 全局包到最新版")
    up.add_argument("--check", action="store_true", help="只检查版本，不执行升级")
    up.add_argument("--json", action="store_true")
    up.set_defaults(func=cmd_upgrade)
    return p


def main() -> None:
    setup_stdout()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
