"""项目路径、单集状态与剧本、分镜、音频清单读写。"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = ROOT / "studio" / "templates"
PIPELINES = ROOT / "studio" / "pipelines"
ASSETS = ROOT / "assets"
ASSET_DIRS = {"character": "characters", "scene": "scenes", "prop": "props", "voice": "voices", "style": "styles"}
# 旧集没有 plan_caps，保持建集时执行器的默认值，避免随当前配置漂移。
LEGACY_PLAN_CAPS = {
    "portrait": ["image", "video", "render"],
    "drama": ["image", "video", "lipsync", "render"],
    "talking": ["image", "video", "lipsync", "render"],
    "graphic": ["render"],
    "montage": ["render"],
    "mv": ["image", "video", "music-gen", "render"],
    "localize": ["render"],
    "anime": ["3d", "render"],
}
TTS_MODES = {"voiceover", "tts-lipsync"}
SB_HEADER = ["shot_id", "dur_s", "character", "scene", "prop", "shot_type", "camera", "motion", "fx", "transition", "line", "audio_ref", "ref_images"]
AUDIO_HEADER = ["seg_id", "shot_id", "speaker", "voice_id", "text", "file", "dur_s"]


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def count_cjk(s: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", s))


def plan_caps(ep: "EP") -> list[str]:
    """计划需要确认的能力；tts 仅在声音模式确实走 TTS 时要求。"""
    caps = list(ep.data.get("plan_caps", LEGACY_PLAN_CAPS.get(ep.pipeline_id, [])))
    mode = ep.data.get("audio_mode") or "voiceover"
    if mode in TTS_MODES and "audio" in ep.stages and "tts" not in caps:
        caps.insert(caps.index("render") if "render" in caps else len(caps), "tts")
    return caps


class EP:
    def __init__(self, d: Path, *, assets: Path = ASSETS):
        self.assets = assets
        self.dir = d
        self.file = d / "episode.json"
        self._original = self.file.read_bytes()
        try:
            self.data = json.loads(self._original)
        except ValueError as exc:
            sys.exit(f"[FAIL] 无法读取 {self.file}：{exc}")
        if not isinstance(self.data, dict):
            sys.exit(f"[FAIL] {self.file} 应为 JSON 对象")

    def require_active(self) -> None:
        if self.status == "archive":
            sys.exit("[FAIL] 已归档，不能修改；新需求请新建集")

    def save(self) -> None:
        # 同目录暂存，写入或并发检查失败时保留上一版完整快照。
        content = (json.dumps(self.data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        pending = self.file.with_suffix(".json.tmp")
        try:
            stream = pending.open("xb")
        except FileExistsError:
            sys.exit(f"[FAIL] 发现待写入文件 {pending}，请检查是否有并发操作或中断的写入")
        try:
            with stream:
                if self.file.read_bytes() != self._original:
                    sys.exit("[FAIL] episode.json 已由其他操作更新，请重新读取后重试")
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            pending.replace(self.file)
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
        self._original = content

    @property
    def status(self) -> str:
        return self.data.get("status", "brief")

    @property
    def stages(self) -> list[str]:
        return self.data.get("stages") or []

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
    matches = sorted(p / arg for p in (ROOT / "series").glob("*/episodes")
                     if raw.name == arg and (p / arg / "episode.json").is_file())
    if len(matches) > 1:
        paths = "、".join(str(p.relative_to(ROOT)) for p in matches)
        sys.exit(f"[FAIL] 多个系列包含 {arg}，请指定集目录：{paths}")
    if matches:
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
    if w <= 0 or h <= 0 or w % 2 or h % 2:
        sys.exit("[FAIL] 宽高必须为偶数（视频编码要求）")
    return w, h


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


def _read_csv(path: Path) -> list[dict] | None:
    if not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def read_storyboard(ep: EP) -> list[dict] | None:
    return _read_csv(ep.dir / "storyboard.csv")


def read_audio(ep: EP) -> list[dict] | None:
    return _read_csv(ep.dir / "audio.csv")


def shot_rows(ep: EP) -> dict[str, dict]:
    """按分镜顺序取每镜的设计。只有音频清单时仅取镜号，一镜可含多段音频。"""
    rows = {}
    for row in read_storyboard(ep) or []:
        sid = (row.get("shot_id") or "").strip()
        if sid:
            rows.setdefault(sid, row)
    if not rows:
        for row in read_audio(ep) or []:
            sid = (row.get("shot_id") or "").strip()
            if sid:
                rows.setdefault(sid, {})
    return rows


def expected_shots(ep: EP) -> list[str]:
    return list(shot_rows(ep))


def _text_sha(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


def write_audio_rows(ep: EP, rows: list[dict]) -> None:
    with (ep.dir / "audio.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=AUDIO_HEADER, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in AUDIO_HEADER})
