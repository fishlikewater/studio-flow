#!/usr/bin/env python3
"""studio-flow 命令行入口。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 用文件路径加载入口时，Python 不会自动加入同级包所在目录。
tools_dir = str(Path(__file__).resolve().parent)
if tools_dir not in sys.path:
    sys.path.insert(0, tools_dir)

from studio_flow.core import (
    ASSETS, AUDIO_HEADER, EP, ROOT, SB_HEADER, expected_shots, plan_caps, read_audio,
    read_storyboard, resolve_ep,
)
from studio_flow.pipelines import cmd_pipelines, load_pipeline
from studio_flow.media import _write_silent_wav, voice_card_params
from studio_flow.approval import APPROVAL_SECTIONS, approval_digest, approval_result, cmd_approve
from studio_flow.checks_shots import cmd_precheck, extra_shots_acceptance, extra_shots_precheck
from studio_flow.checks import (
    CHECKS, EXTRA_CHECKS, board_action, board_language, board_motion, board_timeline, checks_audio,
)
from studio_flow.workflow import (
    GUIDES, cmd_advance, cmd_attest, cmd_check, cmd_guide, cmd_next, cmd_return, run_checks,
)
from studio_flow.episodes import (
    cmd_migrate, cmd_mock, cmd_new, cmd_output, cmd_scaffold, cmd_status,
)
from studio_flow.toolchain import (
    cmd_calls, cmd_env, cmd_pick, cmd_plan, cmd_providers, cmd_spend, probe_entry, probe_http,
)
from studio_flow.stock import cmd_fetch
from studio_flow.voice import TTS_BASE_ENV, VOICEBOX_ENV, cmd_tts, cmd_voice
from studio_flow.install import cmd_init, cmd_install, cmd_sync, cmd_upgrade, cmd_version


def setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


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
    n.add_argument("--duration", type=int, help="目标时长（秒），缺省用管线默认值")
    n.add_argument("--size", default=None, help="分辨率，如 1080x1920（默认竖屏）")
    n.add_argument("--fps", type=int, help="帧率（默认 30）")
    n.set_defaults(func=cmd_new)

    oc = sub.add_parser("output", help="设定/调整输出规格（分辨率/帧率，brief 确认随之失效）")
    oc.add_argument("episode")
    oc.add_argument("--size", default=None, help="如 1080x1920 / 1920x1080 / 1080x1440")
    oc.add_argument("--fps", type=int)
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

    ret = sub.add_parser("return", help="审片失败后退回 edit 并标记旧报告过期")
    ret.add_argument("episode")
    ret.add_argument("stage", choices=["edit"])
    ret.add_argument("--note", required=True, help="返修依据与要达到的效果")
    ret.set_defaults(func=cmd_return)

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
    try:
        args.func(args)
    except OSError as exc:
        sys.exit(f"[FAIL] {exc}")


if __name__ == "__main__":
    main()
