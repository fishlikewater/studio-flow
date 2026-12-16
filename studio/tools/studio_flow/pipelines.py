"""管线定义、工序顺序和管线目录。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .checks import EXTRA_CHECKS
from .core import PIPELINES, TEMPLATES, read_text
from .toolchain import CAP_TO_PROVIDER, LOCAL_CAPS


STAGE_NAMES = {
    "brief": "选题", "script": "剧本", "board": "分镜", "assets": "资产",
    "audio": "配音", "music": "配乐", "model": "建模", "rig": "绑定",
    "layout": "布局", "animate": "动画", "light": "灯光", "render": "渲染",
    "shots": "生成", "edit": "剪辑",
    "review": "审片", "publish": "发布", "archive": "归档",
}


STAGES = list(STAGE_NAMES)
THREE_D_STAGES = {"model", "rig", "layout", "animate", "light", "render"}
SHOT_STAGES = {"shots", "layout", "animate", "light", "render"}


# “run pipelines” 的展示顺序；未列出的管线按 id 排在后面
PIPELINE_ORDER = ["portrait", "drama", "talking", "graphic", "montage", "mv", "localize", "anime"]


def stage_error(stages: list[str]) -> str | None:
    if not isinstance(stages, list) or not stages:
        return "stages 须为非空列表"
    for stage in stages:
        if stage not in STAGES:
            return f"未知工序 {stage}"
    if len(set(stages)) != len(stages):
        return "stages 含重复工序"
    if "shots" in stages and THREE_D_STAGES.intersection(stages):
        return "shots 与 3D 路线不能混用"
    if SHOT_STAGES.intersection(stages) and not {"audio", "music"}.intersection(stages):
        return "逐镜制作前须有 audio 或 music 工序"
    # MV 先定配乐再按节拍排分镜，其他工序仍按工序池顺序裁剪。
    order = STAGES
    if "music" in stages and "board" in stages and stages.index("music") < stages.index("board"):
        order = STAGES.copy()
        order.remove("music")
        order.insert(order.index("board"), "music")
    if stages != sorted(stages, key=order.index):
        return "工序顺序错误，audio/music 必须早于画面制作，请按工序池顺序排列"
    return None


def _strings(items) -> bool:
    return isinstance(items, list) and all(isinstance(x, str) and x.strip() for x in items)


def gate_error(stages: list[str], attest: dict, extras: dict) -> str | None:
    for key, groups in (("attest", attest), ("extra_checks", extras)):
        if not isinstance(groups, dict):
            return f"{key} 须按工序分组"
        for stage, ids in groups.items():
            if stage not in stages or not _strings(ids):
                return f"{key}.{stage} 须为管线内工序的 ID 列表"
    for stage, ids in extras.items():
        for cid in ids:
            if cid not in EXTRA_CHECKS or not cid.startswith(stage + "."):
                return f"{stage} 未注册专属检查 {cid}"
    return None


def _validate_pipeline(pid: str, pipe: dict) -> None:
    if not isinstance(pipe, dict) or pipe.get("id") != pid or not pipe.get("name"):
        raise ValueError("须填写 name，且 id 与文件名一致")
    stages = pipe.get("stages")
    error = stage_error(stages) or gate_error(stages, pipe.get("attest", {}), pipe.get("extra_checks", {}))
    if error:
        raise ValueError(error)
    if stages[0] != "brief":
        raise ValueError("管线须从 brief 开始")
    modes = pipe.get("audio_modes", {})
    if not isinstance(modes, dict) or not _strings(modes.get("allowed", [])):
        raise ValueError("audio_modes.allowed 须为声音模式列表")
    if modes.get("allowed") and modes.get("default") not in modes["allowed"]:
        raise ValueError("audio_modes.default 须包含在 allowed 中")
    for key in ("required_assets", "plan_caps", "dirs"):
        if not _strings(pipe.get(key, [])):
            raise ValueError(f"{key} 须为字符串列表")
    for directory in pipe.get("dirs", []):
        if Path(directory).anchor or ".." in Path(directory).parts:
            raise ValueError(f"dirs 须使用集内相对路径：{directory}")
    for cap in pipe.get("plan_caps", []):
        if cap not in CAP_TO_PROVIDER and cap not in LOCAL_CAPS and cap != "render":
            raise ValueError(f"未知工具能力 {cap}")
    if pipe.get("asset_source", "cards") not in ("cards", "footage"):
        raise ValueError("asset_source 可选 cards、footage")
    template = pipe.get("shot_template", "shot-3d.md" if "layout" in stages else "shot-prompt.md")
    if not isinstance(template, str) or Path(template).anchor or ".." in Path(template).parts:
        raise ValueError("shot_template 须为模板目录内的相对路径")
    if SHOT_STAGES.intersection(stages) and not (TEMPLATES / template).is_file():
        raise ValueError(f"缺少镜头模板 {template}")
    duration = pipe.get("default_duration_s", 40)
    if not isinstance(duration, int) or duration <= 0:
        raise ValueError("default_duration_s 须为正整数")
    fps = pipe.get("default_fps", 30)
    if not isinstance(fps, int) or not 24 <= fps <= 120:
        raise ValueError("default_fps 支持 24–120")


def load_pipeline(pid: str) -> dict:
    path = PIPELINES / f"{pid}.json"
    if path.parent != PIPELINES or not path.is_file():
        ids = sorted(x.stem for x in PIPELINES.glob("*.json"))
        sys.exit(f"[FAIL] 未知管线 {pid}；可选：{ids}")
    try:
        pipe = json.loads(read_text(path))
        _validate_pipeline(pid, pipe)
    except (ValueError, OSError) as exc:
        sys.exit(f"[FAIL] 管线 {path.name}：{exc}")
    return pipe


def _pipeline_rows() -> list[dict]:
    rank = {pid: i for i, pid in enumerate(PIPELINE_ORDER)}
    ids = sorted((p.stem for p in PIPELINES.glob("*.json")), key=lambda pid: (rank.get(pid, len(rank)), pid))
    return [load_pipeline(pid) for pid in ids]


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
