"""把已验证的创作方法按当前稿件和已选模型变成可执行的写作任务。"""
from __future__ import annotations

import re

from .core import EP, plan_caps, read_storyboard, read_text
from .learning import learning_markdown, series_learning_markdown
from .toolchain import load_providers, weighted


def _sections(text: str) -> list[tuple[str, str]]:
    return [(m.group(1).strip(), m.group(2).strip()) for m in
            re.finditer(r"(?ms)^##[ \t]+([^\n]+)\n(.*?)(?=^##[ \t]+|\Z)", text)]


def _section(text: str, prefix: str) -> str:
    return next((body for title, body in _sections(text) if title.startswith(prefix)), "")


def _substantive(segment: str) -> bool:
    """留下用户写的正文；模板括号提示、复选框与 [Sxx] 占位不算已填写。"""
    for line in segment.splitlines():
        s = line.strip()
        if not s or (s.startswith("（") and s.endswith("）")) or re.match(r"^[-*]?\s*\[[ xX]?\]", s):
            continue
        if re.match(r"^\[Sxx\]", s) and ("钩子句" in s or "……" in s):
            continue
        return True
    return False


def _draft_issues(ep: EP, filename: str, fields: tuple[str, ...]) -> list[str]:
    path = ep.dir / filename
    if not path.is_file():
        return [f"缺少 {filename}"]
    text = read_text(path)
    return [f"「{field}」还没有实质草稿" for field in fields if not _substantive(_section(text, field))]


def _provider_context(ep: EP) -> dict | None:
    cfg = load_providers()
    providers = [p for p in cfg.get("providers", []) if not p.get("test_only")]
    tool_plan = ep.data.get("tool_plan") or {}
    plan = tool_plan.get("video") or {}
    if plan.get("route") == "programmatic":
        return {"programmatic": True, "source": "本集程序化视频计划"}
    if not plan and "video" not in plan_caps(ep):
        return {"programmatic": True, "source": "本集管线不使用 AI 视频模型"}
    if not plan and (tool_plan.get("render") or {}).get("route") == "programmatic":
        return {"programmatic": True, "source": "本集程序化渲染计划"}
    lock = (((ep.data.get("locks") or {}).get("toolchain") or {}).get("image2video") or {})
    provider_id, source = None, ""
    if plan.get("route") in ("api", "local"):
        provider_id = plan.get("provider") or plan.get("tool")
        source = "本集已确认工具计划" if (ep.data.get("tool_plan") or {}).get("confirmed") else "本集工具计划草稿"
    if not provider_id and lock.get("provider"):
        provider_id = lock.get("provider")
        source = "本集已锁定调用"
    provider = next((p for p in providers if p["id"] == provider_id), None)
    if not provider:
        scores = sorted(((weighted(p, (cfg.get("policy") or {}).get("weights", {})), p)
                         for p in providers if "image2video" in (p.get("capabilities") or [])),
                        key=lambda item: -item[0])
        if not scores:
            return None
        provider = scores[0][1]
        source = "全局初始评分候选（尚未锁定）"
    wanted = plan.get("model") if provider.get("id") == provider_id else None
    if not wanted and provider.get("id") == lock.get("provider"):
        wanted = lock.get("model")
    profiles = provider.get("video_profiles") or {}
    configured_model = (provider.get("models") or {}).get("image2video")
    model = wanted or configured_model or next(iter(profiles), None)
    profile = lock.get("profile") if provider.get("id") == lock.get("provider") and lock.get("model") == model else None
    profile = profile or profiles.get(model) or {}
    return {"provider": provider, "model": model, "profile": profile, "source": source}


def _input_label(profile: dict) -> str:
    kind = profile.get("input")
    if kind == "reference_image":
        return "多张全模态参考图（reference_image）"
    if kind == "first_frame_image":
        return "单张首帧图（first_frame_image）"
    return "按具体版本核对参考输入字段"


def _profile_lines(context: dict | None, native_av: bool = False) -> list[str]:
    if not context:
        return ["- 尚无可用视频模型档案，先 `plan` 再运行 `pick`。"]
    if context.get("programmatic"):
        return ["- 本集走程序化渲染。镜头运动和画面动作写进 `## 动效设计` 与时间线，重点设计每层怎么动、何时动、怎样过渡；AI 视频模型的参考图和运镜语法不适用。"]
    p, profile = context["provider"], context["profile"]
    model = context["model"] or (p.get("models") or {}).get("image2video") or "未标版本"
    lines = [f"- {context['source']}：{p.get('name')} · `{model}`。这里只给创作适配建议，生成前以实际接口和迁移账为准。"]
    if not profile:
        lines.append(f"- 当前注册表尚未核验这个版本的输入字段、参考上限和原生音频，按供应商文档确认后再定镜头形态：{p.get('notes', '')}。")
        return lines
    images = profile.get("max_images")
    duration = profile.get("duration_options_s") or profile.get("duration_range_s")
    native_audio = profile.get("native_audio")
    audio = "支持原生音频" if native_audio is True else (
        "此版本不支持原生音频，需先配音/独立音轨" if native_audio is False else "原生音频能力待核实")
    negative_support = profile.get("negative_prompt")
    negative = "有独立负向字段" if negative_support is True else (
        "此版本无独立负向字段，正文写目标画面" if negative_support is False else "独立负向字段能力待核实")
    lines.append(f"- 按接口准备输入：{_input_label(profile)}，数量上限 {images if images is not None else '待核实'}，时长设置 {duration or '待核实'}，{audio}。")
    if profile.get("max_reference_videos") is not None or profile.get("max_reference_audios") is not None:
        videos = profile.get("max_reference_videos", "待核实")
        audios = profile.get("max_reference_audios", "待核实")
        lines.append(f"- 同接口还可接收参考视频最多 {videos} 个、参考音频最多 {audios} 段。"
                     + ("音频需与图片或视频搭配，不能单独输入。" if profile.get("audio_requires_visual_reference") else ""))
    if images == 1:
        lines.append("- 这一版首帧负责身份、站位、光线和服装，先把它们做进一张干净的构图。单条正文只写首帧之后的连续变化和一次主要运镜。")
    elif isinstance(images, int):
        lines.append(f"- 接口最多收 {images} 张，不等于建议塞满。先给身份近景、全身/服装、场景和必要的道具分配用途，再按镜头需要选图，通常 3–5 张足够，优先级用图号表达。")
    if profile.get("camera_commands"):
        commands = "；".join(f"{name} `{value}`" for name, value in profile["camera_commands"].items())
        lines.append(f"- 这一版支持明确运镜标记，项目语义映射为 {commands}。每条最多给一个主要动作，精确控制时按官方说明决定是否关闭 prompt_optimizer。")
    else:
        lines.append("- 用可见的景别、机位、主体和运镜结果写正文，例如“中近景保持人物在画面中央，摄影机慢慢靠近到肩部”。不沿用其他模型专属的括号或符号写法。")
    lines.extend([
        f"- 约束策略：{negative}。质量目标写成神态、材质、光线、边缘和动作落点，分辨率、帧率放调用参数。",
        f"- 创作提示：{profile.get('prompt', '')}",
        f"- 档案核验日 {profile.get('verified', '未注明')}，官方依据：{profile.get('source', '未附')}。注册表分数是初始经验值，以本集试片、废片率和实际账单修正。",
    ])
    pricing = profile.get("pricing") or {}
    if pricing:
        rates = pricing.get("rates") or {}
        values = "、".join(f"{resolution} {rate:g}" for resolution, rate in rates.items()) if rates else "未列费率"
        pricing_note = f"；{pricing['assumption']}" if pricing.get("assumption") else ""
        lines.append(f"- 预算口径：{pricing.get('unit', '以供应商实际价格为准')}，{values}{pricing_note}。价格核验日 {profile.get('verified', '未注明')}；全模态输入、输出时长与分辨率会改变实际账单，生成后按返回用量和账单记入 `spend`。来源：{pricing.get('source', profile.get('source', '未附'))}。")
    if native_av and native_audio is not True:
        lines.append("- 注意：本集 `audio_mode=native-av`，当前档案未登记原生音频。保持本集模式不变，回到 `plan` 改选有音画同步能力且经核验的模型，再生成。")
    return lines


def _header(title: str, essence: str) -> list[str]:
    return [f"# {title}", "", essence, ""]


def guide_brief(ep: EP) -> str:
    lines = _header("创作编导单 · brief", "先定这集为什么值得看，再选择一种能把它拍出来的方案。模板帮你记字段，下面的判断由你和 owner 完成。")
    issues = _draft_issues(ep, "brief.md", ("钩子", "目标", "差异点"))
    lines += ["## 当前稿件", "", *[f"- {item}" for item in issues], ""] if issues else ["## 当前稿件", "", "- 钩子、目标、差异点已有草稿。先检查它们是否互相支撑，不用急着润色形容词。", ""]
    lines += [
        "## 发散：给出真正不同的三个方向", "",
        "读 `bible.md` 的系列定位、目标受众和红线，把本集限制压成三组创作张力，例如“观众先看见异常，后明白原因”“用一件小道具承担情绪反转”“从旁观者视角重新看熟悉场景”。每组张力就是一个候选方案，不在原句上换近义词充当第二个选项。", "",
        "每个方向写到能判断拍法，至少包含：", "",
        "- 钩子的第一眼画面和最后一句悬念，二者要指向同一件事。",
        "- 核心信息、目标受众看完的情绪落点，以及本集只回答的那个问题。",
        "- 一个贯穿的主体视觉母题，如反复出现的指尖、光影或道具关系。它后面要能落到动作、镜头和声音，不写只有空镜才成立的氛围词。",
        "- 与同赛道常见做法的差异点，以及为这个方向付出的成本或风险。", "",
        "先写满三个方向，再按受众、素材可得性、审核边界、制作预算收缩到一个主案和一个备选。`brief.md` 只写主案，另两个保留在给 owner 的方案对照里。", "",
        "## 收敛：主案要能指导下游", "",
        "1. 把目标写成观众能复述的变化或能说清的信息，如“看完能说出绒花为何濒危”。“画面唯美、情绪拉满”无法验收。",
        "2. 钩子句先出声念，3 秒内讲完。每个候选都问：观众此刻不知道什么，为什么愿意多等一句？",
        "3. 创作方案五项逐条写具体。视觉风格写材质、色彩和构图取向；场景与画面写主要镜头怎么证明信息；声音方案写音色、语速和情绪变化；叙事结构写每个阶段发生的新变化；输出规格与 `episode.json.output` 一致。",
        "4. 有事实、技艺、历史或真实人物，补可核查出处；不补真实细节就改成虚构或省去该断言。",
        "5. 再给 owner 看 2–3 个有区别的完整选项，呈现三个方向的钩子、画面、声音、结构和成本。owner 明确选定后才写成稿并执行 `approve brief`。", "",
        "## 模型与制作取向", "",
        *_profile_lines(_provider_context(ep), ep.data.get("audio_mode") == "native-av"), "",
        "需要单镜头复杂肢体动作时，优先想用剪辑、构图和声音完成，不把一条 6 秒镜头押在高风险的大动作上。风格与画面方案按选中的模型执行能力来定，不只为炫技加镜头。", "",
        "## 完成前自查", "",
        "- 三个方向是否在钩子角度、情绪落点或视觉母题上确有区别？",
        "- 主案的一句话目标能否直接指导剧本取舍？",
        "- 视觉母题、叙事结构和声音有没有互相呼应？",
        "- 输出规格、声线工具、预算与红线是否和真实计划一致？", "",
        "门禁只检查草稿和确认记录，不判断哪个创意更好。owner 确认后再 `approve brief`，不要替 owner 选择。",
        "", series_learning_markdown(ep),
    ]
    return "\n".join(lines) + "\n"


def guide_script(ep: EP) -> str:
    lines = _header("创作编导单 · script", "把已确认的创作方案写成一连串让人继续看的变化。每一句台词或旁白都应当能在镜头里发生。")
    issues = [f"缺少 script.md"] if not (ep.dir / "script.md").is_file() else _draft_issues(ep, "script.md", ("台词",))
    lines += ["## 当前稿件", "", *[f"- {item}" for item in issues], ""] if issues else ["## 当前稿件", "", "- 台词已有草稿。下一步逐句检查信息、情绪和可拍性，别把草稿原样当作完成。", ""]
    lines += [
        "## 先写变化，再修句子", "",
        "1. 从 `brief.md` 抄出目标、受众、差异点和主视觉母题。每写一段先问它是否推进钩子、升级冲突或兑现信息，没有推进的漂亮句子删掉。",
        "2. 短剧先写可拍的事件链：谁想要什么，什么阻止他，哪一个动作或真相改变了局势。把目标、弱点、对手、触发事件和反转写进 `script.md` 的故事骨架，再写台词。口播、纪录片式旁白则把信息排成“悬念或反常识 → 具体证据/过程 → 反转或感受 → 可复述的落点”。",
        "3. 台词一次只做一件事，可以推进信息、暴露性格或改变关系。书面长句拆成能自然换气的短句，删掉“本技艺具有悠久历史”这类解释性套话。称呼、年代、身份要符合人物，不知道的地方不要替人物硬编知识。",
        "4. 一句台词或一个空镜变化对应一个 `[Sxx]`。把台词念出来，标记停顿、重音和情绪转折。`[Sxx]` 后面的时长先按实际念速估，后面由配音实测与分镜校时，不用凑字数。",
        "5. 保持目标时长落在 75%–125%。先按“开场钩子、主体推进、转折/落点、收尾”分配时间，再删次要信息，不靠加速念词塞内容。", "",
        "## 审稿时找出最容易废片的句子", "",
        "- 没有可见结果的抽象判断，能否换成一个人物动作、道具变化或具体对照？",
        "- 一个镜头里塞进两个转折、三个人同时争论或复杂走位，能否拆成两句？画面允许复杂微动作时再保留，台词节奏优先于减少镜数。",
        "- 对白前后缺少回应，悬念没有回收，或一句话换给任何角色都能说，回去改人物动机和措辞。",
        "- `native-av` 要特别照顾逐字口型节奏，少生僻绕口令和突然大段独白；配音驱动路线在分镜和生成前给足时间，不让长句挤进过短镜头。", "",
        "把逐句台词与故事骨架原样给 owner，确认后再 `approve script`。若改动否定了 brief 已确认的创作方向，退回 owner 重新确认，不能靠改台词绕过方案确认。",
        "", series_learning_markdown(ep),
    ]
    return "\n".join(lines) + "\n"


def guide_board(ep: EP) -> str:
    lines = _header("创作编导单 · board", "先把一镜要发生的变化写成可以拍的动作，再选择模型表达。先声音后画面，是时间与口型约束，不是把镜头切成机械的固定秒数。")
    lines += [
        "## 读约束并定工具", "",
        "1. 读 `brief.md`、已确认台词、`bible.md` 与已有资产，确定本集的视觉母题和不能改的事实。运行 `./studio/run plan <ep>` 查看计划。API 计划按已确认的供应商运行 `./studio/run pick <ep> --capability image2video` 锁定；程序化路线执行已确认的本地/渲染计划，不运行第三方供应商选择。换计划必须重新确认。",
        "## 模型档案的创作含义", "",
        *_profile_lines(_provider_context(ep), ep.data.get("audio_mode") == "native-av"), "",
        "## 模型先验与关键帧", "",
        "- 如果反复抽样都把罕见的接触动作拉回常见姿势，视为动作表达风险，不再重复加粗同一句提示词。先用一张清楚的起始姿态图锁住人物、道具和受力关系，再拆成准备、接触、结果镜头，或改用更容易验收的景别。",
        "- 关键动作不靠特效遮住失败帧。需要速度感时先验证动作首尾状态和剪辑点，再用真实可见的运动模糊或转场强化；每个 take 仍须检查动作是否发生。",
        "- 提示词优先写相对位置和因果关系，例如月光落地、人物走入光带、鞋底切断反光。熟悉的风格概念可压缩色彩与氛围描述，但它若误带题材元素，就改回具体可见关系。", "",
        "## 从创作母题到镜头清单", "",
        "1. **先选镜头存在的理由。** 每镜在剧情或信息上只承担一个主要任务，如揭示异常、证明技艺、放大眼神或留下悬念。写下任务再选景别。特写留给关键情绪或细节，中景建立关系，全景只承担空间与孤独感等必须的作用。不要按景别轮盘平均分配。",
        "2. **用视觉母题设计重复和变奏。** 比如同一朵花先沾水、再被手指塑形、最后在掌心成形。相邻镜延续一个稳定元素，让主体位置、光线或道具关系发生有意义的变化。转场从相邻镜的形状、动作、方向或声音关系里产生，别为了种类数随便加特效。",
        "3. **让演员做事，不让他们摆形容词。** `action` 写谁具体做什么、物件如何回应、结果停在哪。用眼神移动、手指收紧、向前迈半步、门缓缓打开这类可拍细节代替“悲伤、高级、震撼”。动作后的停顿和呼吸也属于结果。",
        "4. **分开主体表演和摄影机。** `camera` 和 `motion` 写镜头相对主体的运动；`action` 写人物或道具相对环境的运动。先问观众此刻该看脸、看手还是看人物与环境的关系，再决定要不要推、拉、移。不用相机运动代替剧情行动。",
        "5. **给一分钟以上的复杂戏排节拍。** 对话戏先定谁占画面主导，再看是否需要正反打和过肩。动作戏把一件事拆成可读的准备、发力、结果，危险的大动作优先跨镜完成。相邻镜保持动作方向和视线匹配，停顿用来让观众消化信息。", "",
        "## 写进镜头卡的创作合同", "",
        "下面的表就是导演与生成工具之间的交接，不必把字段名写进提交给模型的正文。", "",
        "| 字段 | 创作决定 | 自查 |",
        "|---|---|---|",
        "| `action` 与结束状态 | 谁做哪件可见的事，结束后手、道具、表情在哪里 | 能否抽首尾帧验证动作真的发生 |",
        "| `camera` `motion` | 镜头类型、方向、幅度、何时移动、何时停 | 它与主体表演能否同时被看懂 |",
        "| `shot_type` `angle` `lens` `composition` | 情绪、距离、视角和画面重心 | 这一选择是否表达剧情关系，而不是为变化而变化 |",
        "| `lighting` `pov` | 光从哪来、照亮或遮住什么，观众站在哪 | 相邻镜的方向、亮度和关系是否连贯 |",
        "| `fx` `transition` | 哪一层持续运动，与上一镜的形状、动作或声音怎样衔接 | 去掉装饰转场后是否仍然连贯 |",
        "| `start_s` `dur_s` `notes` | 剪辑衔接点、真实表演节拍、留白或叠化说明 | 有无无理由空档、切在半句话上或挤进太多动作 |", "",
        "镜头表写完后运行 `./studio/run check <ep>` 修复字段与时间线问题，再运行 `./studio/run scaffold <ep>`。脚手架会摘录每镜的时长、动作、机位、运镜、动效和转场；已存在的镜头稿不会覆盖。",
        "## 把一镜提升到可出片", "",
        "- 先用一句能说清的话概括本镜：主体＋可见动作＋结果。若一句话讲不完，先拆镜，不靠往生成提示词里继续堆词。",
        "- 对危险动作做减法：复杂肢体对抗、快速转身和多人同时运动优先用景别变化、反应镜头、声音与转场跨镜完成。让高风险细节留在更可控的特写或非生成路线。",
        "- 长句先按音频实测时长拆开，镜头留有余量。先做 1–2 个关键镜的低档试片，确认这个模型能否把动作做出来，再批量写同模式镜头，避免整集一起返工。",
        "- `board.action`、`board.timeline`、`board.motion` 和 `board.language` 只拦空字段、硬性冲突与单一化，不能替 owner 判断创意。出片前在 `shots` 工序写完整镜头稿并请 owner 确认。", "",
        *_board_probe_focus(ep), "",
    ]
    return "\n".join(lines) + "\n"


def _board_probe_focus(ep: EP) -> list[str]:
    """按本集分镜标出少量试片候选，结果只供导演复核，不作审美评分。"""
    rows = read_storyboard(ep) or []
    if not rows:
        return ["## 试片候选", "", "- 分镜表尚未填写。填写后优先试片道具交互、多人动作或连续多步动作镜头。"]

    candidates = []
    for row in rows:
        action = (row.get("action") or "").strip()
        if not action:
            continue
        risks = []
        if re.search(r"拿|握|抓|递|接|碰|踢|蹬|推|拉|穿|戴|绑|切|倒|打", action):
            risks.append("道具交互或接触动作")
        if re.search(r"转身|起身|迈步|走|跑|跳|跌|旋转", action):
            risks.append("明显身体位移")
        if len(re.findall(r"然后|随后|接着|同时|再", action)):
            risks.append("同镜含多个动作节拍")
        characters = [part for part in re.split(r"[;+、,\s]+", row.get("character") or "") if part]
        if len(characters) > 1:
            risks.append("多人同镜")
        try:
            duration = float(row.get("dur_s") or 0)
        except ValueError:
            duration = 0
        if duration > 4:
            risks.append(f"单镜 {duration:g} 秒")
        if risks:
            candidates.append((len(risks), row.get("shot_id") or "镜号待定", risks))

    if not candidates:
        first = next((row for row in rows if row.get("action")), None)
        if not first:
            return ["## 试片候选", "", "- 分镜动作尚未填写。先明确主体动作和结束状态，再选最重要的一镜试片。"]
        return ["## 试片候选", "", f"- {first.get('shot_id') or '镜号待定'}：当前动作里没有明显高风险标记。可先试片最重要的一镜，检查主体动作是否完整、结束状态能否看清。"]

    candidates.sort(key=lambda item: -item[0])
    lines = ["## 试片候选", "", "以下候选按分镜文本里的动作和时长标记，只用于安排试片，出片前由导演复核：", ""]
    for _, sid, risks in candidates[:2]:
        lines.append(f"- {sid}：" + "、".join(risks) + "。先用低档验证起始状态、一个主要动作和明确落点。")
    return lines


def guide_shots(ep: EP) -> str:
    lines = _header("镜头作业单 · shots", "先试最难的镜头，再把验证过的做法铺开到其余镜头。模型、参考图用途和镜头正文一起决定成片质量。")
    lines += ["## 本集模型适配", "", *_profile_lines(_provider_context(ep), ep.data.get("audio_mode") == "native-av"), ""]
    lines += [
        "## 写完一镜的提示词", "",
        "1. 先写真实 ACTION 链：初始可见状态，主体的一个动作，道具或环境怎样回应，最后停在哪一帧。主体位移和摄影机运动分别写。动作之间用先、随后、最后组织，代词只指向清楚的对象。",
        "2. 用参考图编号和具体用途把脸、身形/服装、空间、道具连到主体。写清谁在谁旁边、谁挡住哪束光、道具被谁拿起。不要重复堆五官和服装细节，更不要用拼满小脸的九宫格证明身份。",
        "3. 写明能从成片看出的目标观感：眼神、手指怎样用力、织物怎样垂落、光落在哪、镜头稳定还是晃动。让每个形容词有可见依据。写完后删掉与这镜信息无关的质量词。",
        "4. 正文以希望出现的画面为主。只有锁定接口提供独立负向字段且实际调用时才填基线。目标分辨率和帧率写入输出/供应商参数，不靠正文写 8K、超清、大师之作。",
        "5. 把真正将提交的正文、参考图、模型版本、seed、参数与负向字段记进镜头卡。换了模型或关键参数就重新过 precheck。保存的文件存在和自动门禁通过只说明参数齐了，不等于脸稳、动作对或口型准。", "",
        "## 试片与多 take", "",
        "- 先做 1–2 个关键镜的低档试片，验证身份、动作和构图，再上正式档批量。低档只用于找风险，不能当作成片验收。",
        "- 每抽一次就记结果与具体废片原因。一轮只改一个主要原因，例如只把“人物向前走并回头”拆成起步和回眸两镜。同样的错误连续出现时改提示词、参考图、镜头设计或工具，不靠继续抽。",
        "- 镜头验收按 8 项逐一看。脸漂先查身份图与机位，动作缺失先查主体/镜头写混和动作幅度，手部崩坏先降低遮挡与复杂度。局部修复只修局部问题，主体动作和镜头都没做到时回退重做该镜。", "",
        learning_markdown(ep),
        series_learning_markdown(ep),
    ]
    return "\n".join(lines) + "\n"


def guide_review(ep: EP) -> str:
    lines = _header("审片单 · review", "用观众的复述、可定位的问题和实测数据决定通过或返修。审片只记录结论和返修依据，不改上游已确认产物。")
    lines += [
        "## 先看作品，再找原因", "",
        "1. 对照 `brief.md` 的目标、目标受众和主视觉母题，第一遍连续看完不暂停。记录哪个时间点想继续看，哪个时间点开始走神，开头 3 秒能否说出这是一个关于什么的故事。",
        "2. 第二遍逐镜检查身份、动作、物理、镜头稳定、口型、风格、时长和首尾衔接。问题写到镜号、时间点和实际观察，如“S03 1.2 秒拿花的手变成六指”，避免只写“画面崩坏、不够高级”。",
        "3. 第三遍检验表达。不知道背景的 3 位观众能否复述“这是谁、发生了什么、为什么特别”。人物关系或信息没看懂时，先分辨是台词信息少、台词被画面抢走、镜头太长、声音不清还是剪辑断了因果，再决定改哪层。", "",
        "## 返修要有落点", "",
        "- 字幕错字、卡点、响度、多余停顿优先退回 `edit` 修。需要重配台词或重生成镜头时，在 `review.md` 记录对应镜号、现象、期望结果和拟退回工序，由 owner 决定返工范围并按流程重新确认受影响内容。",
        "- 单点造型或口型瑕疵先评估局部修复或换镜。同类问题在多个镜头重复出现时，记录涉及的模型、参考图和失败类型，回到资产或镜头设计层修根因。",
        "- 已经达到目标且不影响信息表达的小瑕疵，写成可接受的已知取舍。若问题仍会误导观众或破坏核心动作，不把“整体还行”当通过。", "",
        "- 有音频/视频导出时，实测响度、真峰值和成片参数，与人工观感一起记录。最终只写一个明确结论：全过为 `结论：pass`，有阻塞问题为 `结论：fail` 并写返修单，经 owner 确认后由对应工序执行。", "",
        learning_markdown(ep),
        series_learning_markdown(ep),
        "3 位冷启动观众的记录写进 `review.md` 后再请 owner 验收或执行 `attest review.attest-cold-start`。自动检查只能确认结论字段，不能替代真实观看。",
    ]
    return "\n".join(lines) + "\n"


def render_guide(ep: EP, stage: str) -> str:
    if stage == "brief":
        return guide_brief(ep)
    if stage == "script":
        return guide_script(ep)
    if stage == "board":
        return guide_board(ep)
    if stage == "shots":
        return guide_shots(ep)
    if stage == "review":
        return guide_review(ep)
    return ""
