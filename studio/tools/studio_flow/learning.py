"""读取镜头卡里的真实 take 记录，汇总失败模式并给出可追溯的下一轮建议。"""
from __future__ import annotations

import re
from collections import Counter

from .core import EP, expected_shots, read_text
from .checks_shots import _prompt_section


FAILURE_PATTERNS = (
    ("身份漂移", ("五官", "人脸", "脸", "身份", "长相", "发型", "人物一致性")),
    ("动作未完成", ("动作", "没动", "不走", "不动", "没走", "未走", "没做", "没向前", "没有向前", "没移动",
                  "没有完成", "未能完成", "未执行", "未移动", "未按提示", "未按脚本", "没按提示", "姿态", "表演")),
    ("形变穿模", ("穿模", "穿帮", "变形", "扭曲", "多余", "手指", "悬浮", "崩手", "崩坏")),
    ("镜头失控", ("镜头", "运镜", "抖动", "推拉", "变焦", "闪烁", "机位")),
    ("口型声音", ("口型", "配音", "声音", "音频", "错位", "吞字")),
    ("构图光影", ("构图", "光影", "过曝", "色调", "景深", "光线", "布局")),
)


def _plain(cell: str) -> str:
    return cell.replace("`", "").replace("**", "").strip()


def parse_take_rows(section: str) -> list[dict]:
    rows = []
    for line in section.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [_plain(c) for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not re.match(r"take-\d+", cells[0], re.I):
            continue
        result, reason = cells[1], cells[2]
        if not result and not reason:
            continue
        if re.match(r"^(?:待生成|待尝试|待填|pending|todo)", result, re.I):
            continue
        if not re.search(r"(?:未通过|不通过|不采用|未采用|未成功|无法采用|失败|废弃|废片|报废|重抽|拒绝|崩|reject|fail|discard|bad)", result,
                         re.I) and re.search(r"(?<!未)(?<!不)(?:通过|采用|可用|保留|成功)|(?:\bpass|\bok\b|\baccepted\b|\bselected\b)", result, re.I):
            outcome = "accepted"
        else:
            outcome = "rejected"
        rows.append({"take": cells[0], "result": result, "reason": reason, "outcome": outcome})
    return rows


def take_records(ep: EP) -> dict[str, list[dict]]:
    out = {}
    for sid in expected_shots(ep):
        prompt = ep.dir / "shots" / sid / "prompt.md"
        if prompt.is_file():
            out[sid] = parse_take_rows(_prompt_section(read_text(prompt), "take 记录"))
    return out


def classify_reason(reason: str) -> list[str]:
    found = [name for name, words in FAILURE_PATTERNS if any(word in reason for word in words)]
    return found or ["其他/待细化"]


def learning_report(ep: EP) -> dict:
    records = take_records(ep)
    accepted = sum(row["outcome"] == "accepted" for rows in records.values() for row in rows)
    rejected = sum(row["outcome"] == "rejected" for rows in records.values() for row in rows)
    failures = Counter()
    examples = {}
    shot_failures = {}
    for sid, rows in records.items():
        bad_rows = [row for row in rows if row["outcome"] == "rejected"]
        if bad_rows:
            shot_failures[sid] = len(bad_rows)
        for row in bad_rows:
            for category in classify_reason(row["reason"]):
                failures[category] += 1
                examples.setdefault(category, f"{sid} {row['take']}：{row['reason'] or row['result']}")
    return {"records": records, "recorded": accepted + rejected, "accepted": accepted, "rejected": rejected,
            "failures": failures, "examples": examples, "shot_failures": shot_failures}


def _episode_learning(ep: EP) -> dict:
    report = learning_report(ep)
    locks = (ep.data.get("locks") or {}).get("toolchain") or {}
    model = locks.get("image2video") or {}
    return {**report, "episode": ep.data.get("id", ep.dir.name),
            "provider": model.get("provider", "未记供应商"),
            "model": model.get("model", "未记模型"),
            "credits": float((ep.data.get("metrics") or {}).get("credits") or 0)}


def series_learning_report(ep: EP) -> dict:
    episodes_dir = ep.dir.parent
    episodes = []
    for folder in sorted(episodes_dir.iterdir()) if episodes_dir.is_dir() else []:
        metadata = folder / "episode.json"
        if folder == ep.dir or not metadata.is_file():
            continue
        try:
            episodes.append(_episode_learning(EP(folder, assets=ep.assets)))
        except (OSError, ValueError, SystemExit):
            continue
    episodes = [entry for entry in episodes if entry["recorded"]]
    categories = Counter()
    examples = {}
    models = {}
    for entry in episodes:
        categories.update(entry["failures"])
        for category, example in entry["examples"].items():
            examples.setdefault(category, f"{entry['episode']} · {example}")
        key = (entry["provider"], entry["model"])
        bucket = models.setdefault(key, {"episodes": 0, "accepted": 0, "rejected": 0, "credits": 0})
        bucket["episodes"] += 1
        bucket["accepted"] += entry["accepted"]
        bucket["rejected"] += entry["rejected"]
        bucket["credits"] += entry["credits"]
    return {"episodes": episodes, "failures": categories, "examples": examples, "models": models}


def series_learning_markdown(ep: EP) -> str:
    report = series_learning_report(ep)
    if not report["episodes"]:
        return "## 系列历史复盘\n\n- 尚无其他集的实际 take 记录。本集试片后，把可复用经验记在镜头卡和 review.md，后续会按实际废片类型总结。\n"
    total = sum(entry["recorded"] for entry in report["episodes"])
    accepted = sum(entry["accepted"] for entry in report["episodes"])
    credits = sum(entry["credits"] for entry in report["episodes"])
    lines = ["## 系列历史复盘", "",
             f"- 基于 {len(report['episodes'])} 集已记录的 {total} 条 take，采用 {accepted} 条，累计记账 {credits:g} credits。不同题材、镜头和生成模型不可直接横向比较，这些数据仅用于指出反复出现的风险。", ""]
    if report["failures"]:
        lines += ["| 反复出现的失败 | 次数 | 代表记录 |", "|---|---|---|"]
        for category, count in report["failures"].most_common(4):
            lines.append(f"| {category} | {count} | {report['examples'].get(category, '')} |")
        lines += ["", "本集排镜先规避最高频的风险，并留出 1 个关键试片验证新写法。历史问题只作为检查点，不能据此把本集创作方向自动改成另一种风格。", ""]
    if report["models"]:
        lines += ["| 已记录的模型 | 实际采用/废片 | 账面 credits |", "|---|---|---|"]
        for (provider, model), data in report["models"].items():
            lines.append(f"| {provider} · {model}（{data['episodes']} 集） | {data['accepted']}/{data['accepted'] + data['rejected']} | {data['credits']:g} |")
        lines += ["", "样本不足或实际调用参数未记全时，不用这些统计宣称模型质量排名；沿用本集已确认计划，并把试片结果补进 take 表。", ""]
    return "\n".join(lines)


def _advice(category: str, report: dict) -> str:
    example = report["examples"].get(category, "")
    if category == "身份漂移":
        return "先检查身份近景是否清晰充足、全身图和场景图是否抢了脸的特征，再让小脸或高难角度让步。优先局部修复或换更可控的机位，不靠加长外貌形容词。"
    if category == "动作未完成":
        return "把结果拆成一个明确起点、一个主体动作和一个可见落点，主体表演和镜头运动分开。复杂动作用剪辑或更易控制的构图完成，别在同镜叠多个动作。"
    if category == "形变穿模":
        return "避开高遮挡的手部、快速转体和多人肢体交叉。先减少动作或改景别、构图，再试一次；模型持续画不好就局部修复或换表现方式，不无限重抽。"
    if category == "镜头失控":
        return "先删掉同时出现的多种运镜和冲突描述，只留一种主要运动和目标观感。核对所用模型的具体语法、参考图角色和可关闭的自动优化选项。"
    if category == "口型声音":
        return "核对音画输入和声音来源。长句先拆短并按实测时值给镜头余量，台词镜保留清晰正脸；持续性错位查工具/采样链，不用加提示词词藻掩盖。"
    if category == "构图光影":
        return "先固定机位、主体位置、光向和首帧，再逐项改正文。连续几镜偏色时统一到系列基准，单张参考图的问题回到资产层排查。"
    return "废片原因写清具体看到的缺陷和时间点，如“2 秒手指多一根”或“人物未起步”，下一轮只改对应变量，重抽结果继续记录。"


def learning_markdown(ep: EP) -> str:
    report = learning_report(ep)
    lines = ["## 制作数据与下一轮建议", ""]
    if not report["recorded"]:
        lines += [
            "- 还没有可统计的 take 结果。建议先选 1–2 个最关键、最难的镜头各做一轮低档试片，把结果和废片原因写进各镜 `## take 记录`。",
            "- 试片通过后再批量生成。这个阶段比成片完成后才知道哪些动作难做更省钱。", "",
        ]
        return "\n".join(lines)
    share = round(report["rejected"] * 100 / report["recorded"])
    lines += [f"- 已记 {report['recorded']} 条实际 take，采用 {report['accepted']} 条，废片 {report['rejected']} 条，当前废片率约 {share}%。样本只来自已记录镜头，不当作全流程稳定成功率。", ""]
    worst = sorted(report["shot_failures"].items(), key=lambda item: -item[1])[:3]
    if worst:
        lines.append("重抽集中在 " + "、".join(f"{sid}（{count} 次废片）" for sid, count in worst) + "。先修这些风险最高的动作和构图，别只增加总抽卡次数。")
        lines.append("")
    if report["failures"]:
        lines += ["| 失败类型 | 次数 | 例子 |", "|---|---|---|"]
        for category, count in report["failures"].most_common():
            safe_example = report["examples"].get(category, "").replace("|", "／")
            lines.append(f"| {category} | {count} | {safe_example} |")
        lines += ["", "### 优先动作", ""]
        for category, _ in report["failures"].most_common():
            lines.append(f"- **{category}**：{_advice(category, report)}")
        lines.append("")
    return "\n".join(lines)
