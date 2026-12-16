"""本地媒体探测、音频分析与演练占位。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from pathlib import Path

from .core import EP, ROOT, read_text


VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".flac", ".aac"}
PROJECT_EXT = {".draft", ".drp", ".prproj", ".kdenlive", ".osp"}


FOOTAGE_EXT = {".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".webp"}


def footage_media(ep: EP) -> list[Path]:
    d = ep.dir / "footage"
    if not d.is_dir():
        return []
    return sorted(p for p in d.rglob("*")
                  if p.is_file() and p.suffix.lower() in FOOTAGE_EXT)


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
