"""配音服务适配、逐句合成与声线样本处理。"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .core import (
    ROOT, TTS_MODES, _text_sha, read_audio, read_text, resolve_ep, today, write_audio_rows,
)
from .media import _audio_stats, find_tool, probe_audio, voice_card_params
from .toolchain import capability_entries, probe_http


VOICEBOX_DEFAULT = "http://127.0.0.1:17493"
VOICEBOX_ENV = "VOICEBOX_BASE_URL"
TTS_BASE_ENV = "STUDIO_FLOW_TTS_BASE_URL"
VOICEBOX_ENGINES = {"qwen", "qwen_custom_voice", "qwen_voice_design", "luxtts",
                    "chatterbox", "chatterbox_turbo", "tada", "kokoro", "omnivoice"}
VOICEBOX_ENGINE_ALIASES = {"qwen3-tts": "qwen", "qwen-tts": "qwen", "qwen3tts": "qwen"}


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
        card = ep.assets / "voices" / f"{vid}.md" if vid else None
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
    card = ep.assets / "voices" / f"{vid}.md"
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
    dst = ep.assets / "voices" / "samples" / f"{vid}.wav"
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
