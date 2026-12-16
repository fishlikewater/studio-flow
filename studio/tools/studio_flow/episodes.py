"""建集、查询、迁移、输出规格与镜头骨架。"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from .core import (
    LEGACY_PLAN_CAPS, PIPELINES, ROOT, TEMPLATES, _parse_size, _ratio_label, expected_shots, read_audio,
    read_text, resolve_ep, shot_rows, today,
)
from .pipelines import SHOT_STAGES, load_pipeline
from .media import _write_silent_wav


def _episode_defaults(pipe: dict) -> dict:
    """建集和迁移共享默认值，每次返回独立的可写结构。"""
    pid = pipe["id"]
    stages = list(pipe.get("stages", []))
    if stages and stages[-1] != "archive":
        stages.append("archive")
    return {
        "schema": 2,
        "stages": stages,
        "attest_required": pipe.get("attest", {}),
        "extra_checks": pipe.get("extra_checks", {}),
        "required_assets": pipe.get("required_assets", []),
        "shot_template": pipe.get("shot_template", "shot-3d.md" if "layout" in stages else "shot-prompt.md"),
        "asset_source": pipe.get("asset_source", "footage" if pid == "montage" else "cards"),
        "plan_caps": pipe.get("plan_caps", LEGACY_PLAN_CAPS.get(pid, [])),
        "audio_mode": pipe.get("audio_modes", {}).get("default", "voiceover"),
        "provider_policy": "api",
        "budget": {"credits": None},
        "tool_calls": [], "tool_plan": {},
        "output": {"width": 1080, "height": 1920, "fps": pipe.get("default_fps", 30)},
        "locks": {"image_model": None, "video_model": None, "tts": None, "lipsync": None,
                  "editor": None, "seed": None, "asset_versions": {}, "toolchain": {}},
        "attestations": {}, "approvals": {},
        "publish": {"title": None, "topics": [], "cover": None},
        "metrics": {"takes_total": 0, "credits": 0, "minutes": 0, "review_rejections": 0,
                    "views_24h": None, "retention_3s": None, "retention_5s": None, "like_rate": None},
    }


def _create_files(directory: Path, data: dict, extra_dirs: list[str], bible: Path) -> None:
    stages = data["stages"]
    dirs = {"audio", "edit", "export", *extra_dirs}
    if SHOT_STAGES.intersection(stages):
        dirs.add("shots")
    if "music" in stages:
        dirs.add("music")
    if data["asset_source"] == "footage":
        dirs.add("footage")
    for sub in dirs:
        (directory / sub).mkdir(parents=True, exist_ok=True)
    for stage, name in (("board", "storyboard.csv"), ("audio", "audio.csv")):
        if stage in stages:
            shutil.copyfile(TEMPLATES / name, directory / name)
    values = {"{{TITLE}}": data["title"], "{{ID}}": data["id"], "{{SERIES}}": data["series"],
              "{{DURATION}}": str(data["target_duration_s"])}
    for name in ("brief.md", "script.md", "review.md", "bible.md"):
        target = bible if name == "bible.md" else directory / name
        if target.exists():
            continue
        body = read_text(TEMPLATES / name)
        for key, value in values.items():
            body = body.replace(key, value)
        with target.open("x", encoding="utf-8") as stream:
            stream.write(body)
    (directory / "episode.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_new(args) -> None:
    pipe = load_pipeline(args.pipeline)
    for value in (args.series, args.id):
        if not value or value == ".." or Path(value).name != value:
            sys.exit(f"[FAIL] 系列名和集 ID 须为单个目录名：{value}")
    series_dir = ROOT / "series" / args.series
    ep_dir = series_dir / "episodes" / args.id
    if ep_dir.exists():
        sys.exit(f"[FAIL] 已存在：{ep_dir}")
    data = _episode_defaults(pipe)
    duration = args.duration if args.duration is not None else pipe.get("default_duration_s", 40)
    if duration <= 0:
        sys.exit("[FAIL] --duration 须为正整数")
    if args.size:
        data["output"]["width"], data["output"]["height"] = _parse_size(args.size)
    if args.fps is not None:
        if not 24 <= args.fps <= 120:
            sys.exit("[FAIL] --fps 支持 24–120")
        data["output"]["fps"] = args.fps
    allowed = pipe.get("audio_modes", {}).get("allowed", [])
    if args.audio_mode:
        if allowed and args.audio_mode not in allowed:
            sys.exit(f"[FAIL] 管线 {pipe['id']} 不支持声音模式 {args.audio_mode}；可选：{allowed}")
        data["audio_mode"] = args.audio_mode
    stages = data["stages"]
    data.update(id=args.id, series=args.series, title=args.title, pipeline=pipe["id"], status=stages[0],
                target_duration_s=duration, created=today(), history=[{"stage": stages[0], "entered": today()}])
    # 所有模板和元数据准备好后再把集目录交给 status 与后续命令。
    ep_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=series_dir, prefix=".sf-new-") as tmp:
        staged = Path(tmp) / args.id
        _create_files(staged, data, pipe.get("dirs", []), series_dir / "bible.md")
        staged.rename(ep_dir)
    print(f"[OK] 已创建（管线 {pipe['id']}｜{pipe['name']}）：{ep_dir}")
    print(f"工序：{' → '.join(stages)}")
    print(f"下一步：编辑 brief.md，然后 ./studio/run check {ep_dir}")


def cmd_output(args) -> None:
    """设定/调整输出规格（分辨率/帧率）；brief 确认随之失效。"""
    ep = resolve_ep(args.episode)
    ep.require_active()
    spec = dict(ep.data.get("output") or {"width": 1080, "height": 1920, "fps": 30})
    if args.size:
        w, h = _parse_size(args.size)
        spec["width"], spec["height"] = w, h
    if args.fps is not None:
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
        try:
            d = json.loads(read_text(f))
        except (OSError, ValueError) as exc:
            print(f"[FAIL] 无法读取 {f}：{exc}", file=sys.stderr)
            d = {}
        if not isinstance(d, dict) or not d.get("id"):
            d = {"id": f.parent.name, "series": f.parents[2].name, "status": "invalid"}
        rows.append({"id": d.get("id"), "series": d.get("series"), "pipeline": d.get("pipeline"),
                     "title": d.get("title"), "status": d.get("status")})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    elif not rows:
        print("暂无集。用 ./studio/run new --pipeline <管线> 创建。")
        return
    else:
        print(f"{'集ID':14} {'系列':10} {'管线':10} {'阶段':8} 标题")
        for r in rows:
            print(f"{r['id']:14} {str(r['series']):10} {str(r['pipeline']):10} {str(r['status']):8} {r['title']}")
    if any(row["status"] == "invalid" for row in rows):
        sys.exit(1)


def _board_notes(row: dict) -> str:
    if not row:
        return ""
    lines = ["## 分镜摘录（建镜时）"]
    for label, fields in (
        ("时长（秒）", ("dur_s",)),
        ("主体动作", ("action",)),
        ("机位与画面", ("shot_type", "angle", "lens", "composition", "lighting", "pov")),
        ("运镜", ("camera", "motion")),
        ("动效", ("fx",)),
        ("转场", ("transition",)),
    ):
        values = [" ".join((row.get(field) or "").split()) for field in fields]
        detail = "，".join(value for value in values if value)
        if detail:
            lines.append(f"- {label}：{detail}")
    return "\n".join(lines) + "\n\n" if len(lines) > 1 else ""


def cmd_scaffold(args) -> None:
    ep = resolve_ep(args.episode)
    ep.require_active()
    if not (SHOT_STAGES & set(ep.stages)):
        sys.exit(f"[FAIL] 管线 {ep.pipeline_id} 不含逐镜制作工序，无需 scaffold")
    template = ep.data.get("shot_template")
    if not template:
        # 老版自定义管线尚未快照模板名，优先找回原有配置。
        legacy = PIPELINES / f"{ep.pipeline_id}.json"
        if ep.pipeline_id not in LEGACY_PLAN_CAPS and legacy.is_file():
            template = load_pipeline(ep.pipeline_id).get("shot_template")
        template = template or ("shot-3d.md" if "layout" in ep.stages else "shot-prompt.md")
    source = TEMPLATES / template
    if not source.is_file():
        sys.exit(f"[FAIL] 缺少快照指定的模板：{source}")
    body = read_text(source)
    rows = shot_rows(ep)
    made = 0
    for sid, row in rows.items():
        d = ep.dir / "shots" / sid
        (d / "refs").mkdir(parents=True, exist_ok=True)
        (d / "takes").mkdir(parents=True, exist_ok=True)
        pm = d / "prompt.md"
        if not pm.exists():
            t = body.replace("{{SHOT_ID}}", sid)
            locks = ep.data.get("locks") or {}
            toolchain = locks.get("toolchain") or {}
            image_model = locks.get("image_model") or (toolchain.get("image") or {}).get("model") or "待填"
            video_model = locks.get("video_model") or (toolchain.get("image2video") or {}).get("model") or "待填"
            t = t.replace("{{IMAGE_MODEL}}", str(image_model))
            t = t.replace("{{VIDEO_MODEL}}", str(video_model))
            engine = toolchain.get("3d") or {}
            t = t.replace("{{ENGINE}}", str(engine.get("tool") or "Blender 待填"))
            t = t.replace("{{BOARD_NOTES}}", _board_notes(row))
            pm.write_text(t, encoding="utf-8")
            made += 1
    print(f"[OK] 已补建 {made} 个镜头骨架（共 {len(rows)} 镜，模板 {template}）")


def cmd_migrate(args) -> None:
    """把旧集 episode.json 补齐到当前 schema；不覆盖已有字段。"""
    ep = resolve_ep(args.episode)
    d = ep.data
    changed: list[str] = []

    pipe = {"id": ep.pipeline_id, "stages": d.get("stages", [])}
    pipe_file = PIPELINES / f"{ep.pipeline_id}.json"
    snapshot_fields = {"stages", "attest_required", "extra_checks", "required_assets", "audio_mode",
                       "shot_template", "asset_source", "plan_caps", "output"}
    if snapshot_fields.difference(d) and pipe_file.is_file():
        pipe = load_pipeline(ep.pipeline_id)
    elif not d.get("stages"):
        sys.exit(f"[FAIL] 缺少工序快照和管线 {ep.pipeline_id}，无法恢复工序")
    defaults = _episode_defaults(pipe)
    for key, value in defaults.items():
        if key not in d:
            d[key] = value
            changed.append(key)
        elif key in ("locks", "metrics", "publish"):
            for field, default in value.items():
                if field not in d[key]:
                    d[key][field] = default
                    changed.append(f"{key}.{field}")
    if args.dry_run:
        print(f"[DRY] {ep.data.get('id')} 需补齐：{changed or '无需变更'}")
        return
    if changed:
        ep.require_active()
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
