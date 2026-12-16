import csv
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SF = ROOT / "studio" / "tools" / "sf.py"

BRIEF_OK = """# 选题

## 钩子
老宅的门槛，为什么修到小腿高？

## 目标
看完能说出门槛的三个实用作用和一个文化含义，测试用样例文本。

## 差异点
从雨水被门槛挡住的特写切入，用同一场雨对照有无门槛的院落。

## 创作方案（用户确认后才可推进）
- 视觉风格：线描淡彩，纸米底与墨褐线，测试样例
- 场景与画面：程序化图形动画，单镜一句台词，测试样例
- 声音方案：云希 TTS，无 BGM，测试样例
- 叙事结构：钩子到成因再到金句，测试样例
- 输出规格：1080x1920 30fps 30 秒，测试样例
"""


def run(args, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, str(SF), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd or ROOT),
        env=env,
    )


def write_wav(path, seconds=6.0, rate=48000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))


class VoiceboxStub:
    """最小 Voicebox 桩：异步 /generate + SSE 状态 + /audio，另含 /profiles 与 /transcribe。"""

    def __init__(self):
        self.payloads = []
        self.speech_payloads = []
        self.profiles = []
        self.samples = []
        self.transcriptions = []
        self.gen_polls = 0
        self.audio_ready = False
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, obj):
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _sse(self, obj):
                body = f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/health":
                    self._json({"status": "ok"})
                elif self.path == "/v1/models":
                    self._json({"object": "list", "data": [{"id": "tts-1", "object": "model"}]})
                elif self.path == "/openapi.json":
                    self._json({"components": {"schemas": {"GenerationRequest": {"properties": {
                        "engine": {"pattern": "^(qwen|qwen_custom_voice|qwen_voice_design|luxtts|"
                                              "chatterbox|chatterbox_turbo|tada|kokoro|omnivoice)$"},
                        "model_size": {"pattern": "^(1\\.7B|0\\.6B|1B|3B)$"},
                    }}}}})
                elif self.path.startswith("/generate/") and self.path.endswith("/status"):
                    outer.gen_polls += 1
                    outer.audio_ready = True
                    self._sse({"id": "g1", "status": "completed", "duration": 0.2, "error": None})
                elif self.path.startswith("/audio/"):
                    if not outer.audio_ready:
                        self.send_error(404)
                        return
                    data = outer._wav_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_error(404)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                if self.path == "/generate":
                    outer.payloads.append(json.loads(body.decode("utf-8")))
                    outer.audio_ready = False
                    outer.gen_polls = 0
                    self._json({"id": "g1", "status": "generating", "audio_path": ""})
                elif self.path == "/profiles":
                    data = json.loads(body.decode("utf-8"))
                    outer.profiles.append(data)
                    self._json({"id": "p-new", "name": data.get("name"), "voice_type": "cloned"})
                elif self.path.startswith("/profiles/") and self.path.endswith("/samples"):
                    ref = outer._multipart_field(body, "reference_text")
                    outer.samples.append({"profile_id": self.path.split("/")[2], "reference_text": ref})
                    self._json({"id": "s1", "profile_id": self.path.split("/")[2],
                                "audio_path": "samples/s1.wav", "reference_text": ref})
                elif self.path == "/transcribe":
                    outer.transcriptions.append(len(body))
                    self._json({"text": "你好世界", "duration": 0.2})
                elif self.path == "/v1/audio/speech":
                    outer.speech_payloads.append(json.loads(body.decode("utf-8")))
                    data = outer._wav_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_error(404)

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @staticmethod
    def _multipart_field(body, name):
        m = re.search(rb'name="' + name.encode() + rb'"\r\n\r\n(.*?)\r\n--', body, re.S)
        return m.group(1).decode("utf-8", "replace") if m else ""

    @staticmethod
    def _wav_bytes():
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(b"\x00\x00" * 9600)
        return buf.getvalue()

    def __enter__(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


class StudioFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def install(self, host="generic", *extra):
        r = run(["install", "--target", str(self.tmp), "--host", host, *extra])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def sf(self, *args, env=None):
        installed = self.tmp / "studio" / "tools" / "sf.py"
        return run([*args], cwd=self.tmp) if not installed.is_file() else subprocess.run(
            [sys.executable, str(installed), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(self.tmp), env=env,
        )

    def project(self, eid):
        ep = f"series/测试/episodes/{eid}"
        r = self.sf("new", "--series", "测试", "--id", eid, "--title", "冒烟",
                    "--pipeline", "graphic", "--duration", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.tmp / ep / "brief.md").write_text(BRIEF_OK, encoding="utf-8")
        r = self.sf("plan", ep, "--set", "render=programmatic:remotion",
                    "--set", "tts=local:voicebox", "--confirm")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return ep

    def test_syntax_and_help(self):
        r = run(["--help"])
        self.assertEqual(r.returncode, 0, r.stderr)
        for cmd in ("init", "install", "approve", "output", "spend", "fetch", "advance", "return",
                    "tts", "voice", "migrate", "pipelines"):
            self.assertIn(cmd, r.stdout)

    def test_pipelines_lists_all(self):
        self.install()
        r = self.sf("pipelines")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("anime", r.stdout)
        self.assertIn("全 3D 动漫制作", r.stdout)
        self.assertIn("建模", r.stdout)
        r = self.sf("pipelines", "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        ids = {p["id"] for p in data}
        self.assertEqual(ids, {"portrait", "drama", "talking", "graphic",
                               "montage", "mv", "localize", "anime"})
        anime = next(p for p in data if p["id"] == "anime")
        for stage in ("model", "rig", "layout", "animate", "light", "render"):
            self.assertIn(stage, anime["stages"])
        self.assertEqual(anime["default_fps"], 24)

    def test_installed_launcher_propagates_exit_status(self):
        self.install()
        ep = self.project("E01-launcher")
        runner = self.tmp / "studio" / ("run.cmd" if os.name == "nt" else "run")
        env = {**os.environ, "STUDIO_FLOW_PYTHON": sys.executable}
        for command, expected in (("next", 0), ("check", 1)):
            with self.subTest(command=command):
                r = subprocess.run([str(runner), command, ep, "--json"], cwd=self.tmp,
                                   capture_output=True, encoding="utf-8", env=env)
                self.assertEqual(r.returncode, expected, r.stdout + r.stderr)
                self.assertIn("brief.creative-confirmed", r.stdout)

    def test_installed_version_uses_project_record(self):
        self.install()
        r = self.sf("version", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        info = json.loads(r.stdout)
        self.assertEqual(info["install"], "project")
        self.assertEqual(info["version"], info["project"]["frameworkVersion"])

    def test_invalid_pipeline_leaves_no_episode(self):
        self.install()
        pipe = self.tmp / "studio/pipelines/custom.json"
        invalid = [
            {"stages": ["brief", "shots", "audio"]},
            {"stages": ["brief", "audio", "layout", "shots"]},
            {"stages": ["brief", "audio", "audio"]},
            {"stages": ["brief", "other"]},
            {"stages": ["brief"], "extra_checks": {"brief": ["brief.unknown"]}},
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                pipe.write_text(json.dumps({"id": "custom", "name": "测试", **fields}), encoding="utf-8")
                r = self.sf("new", "--series", "demo", "--id", "E1", "--title", "测试", "--pipeline", "custom")
                self.assertEqual(r.returncode, 1)
                self.assertIn("custom.json", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertFalse((self.tmp / "series/demo/episodes/E1").exists())

    def test_custom_pipeline_snapshot_survives_config_change(self):
        self.install()
        folder = self.tmp / "studio/pipelines"
        pipe = json.loads((folder / "anime.json").read_text(encoding="utf-8"))
        pipe["id"] = "custom"
        path = folder / "custom.json"
        path.write_text(json.dumps(pipe), encoding="utf-8")
        r = self.sf("new", "--series", "demo", "--id", "E1", "--title", "测试", "--pipeline", "custom")
        self.assertEqual(r.returncode, 0, r.stderr)
        path.write_text("{}", encoding="utf-8")
        self.assertIn("无需变更", self.sf("migrate", "E1", "--dry-run").stdout)
        r = self.sf("plan", "E1", "--json")
        self.assertEqual(json.loads(r.stdout)["needed"], ["3d", "tts", "render"])
        r = self.sf("scaffold", "E1")
        self.assertEqual(r.returncode, 0, r.stderr)
        prompt = self.tmp / "series/demo/episodes/E1/shots/S01/prompt.md"
        self.assertIn("布局锁定", prompt.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(self.sf("next", "E1", "--json").stdout)["status"], "brief")

    def test_invalid_snapshot_blocks_checks_and_advance(self):
        self.install()
        ep = self.project("G1")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        for change in ({"status": "unknown"}, {"extra_checks": {"brief": ["brief.unknown"]}},
                       {"stages": ["brief", "shots", "audio", "archive"]}):
            with self.subTest(change=change):
                meta.write_text(json.dumps({**data, **change}), encoding="utf-8")
                before = meta.read_bytes()
                r = self.sf("check", ep, "--json")
                self.assertEqual(r.returncode, 1, r.stderr)
                checks = json.loads(r.stdout)
                self.assertEqual(checks[0]["id"], "workflow.snapshot")
                report = json.loads(self.sf("next", ep, "--json").stdout)
                self.assertEqual(report["checks"], checks)
                self.assertEqual(report["action"]["id"], "fix_checks")
                r = self.sf("advance", ep)
                self.assertEqual(r.returncode, 1)
                self.assertIn("workflow.snapshot", r.stdout)
                self.assertEqual(meta.read_bytes(), before)

    def test_json_plan_confirm_is_atomic_and_idempotent(self):
        self.install()
        r = self.sf("new", "--series", "demo", "--id", "P1", "--title", "测试", "--pipeline", "graphic")
        self.assertEqual(r.returncode, 0, r.stderr)
        meta = self.tmp / "series/demo/episodes/P1/episode.json"
        before = meta.read_bytes()
        r = self.sf("plan", "P1", "--set", "render=local:ffmpeg", "--confirm", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(meta.read_bytes(), before)
        r = self.sf("plan", "P1", "--auto", "--confirm", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        saved = json.loads(meta.read_text(encoding="utf-8"))["tool_plan"]
        self.assertEqual(saved, json.loads(r.stdout)["plan"])
        self.assertTrue(saved["confirmed"])
        self.assertEqual(json.loads(self.sf("plan", "P1", "--auto", "--json").stdout)["plan"], saved)

    def test_pick_respects_episode_plan_instead_of_reselecting_by_global_score(self):
        self.install()
        r = self.sf("new", "--series", "demo", "--id", "D1", "--title", "短剧", "--pipeline", "drama")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.sf("plan", "D1", "--set", "video=api:kling")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("pick", "D1", "--capability", "image2video")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("遵循计划草稿", r.stdout)
        saved = json.loads((self.tmp / "series/demo/episodes/D1/episode.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["locks"]["toolchain"]["image2video"]["provider"], "kling")

    def test_pick_plan_with_unsupported_capability_fails_without_lock_change(self):
        self.install()
        r = self.sf("new", "--series", "demo", "--id", "D2", "--title", "短剧", "--pipeline", "drama")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.sf("plan", "D2", "--set", "video=programmatic:remotion")
        r = self.sf("pick", "D2", "--capability", "image2video")
        self.assertEqual(r.returncode, 1)
        self.assertIn("非 API 路线", r.stderr)
        saved = json.loads((self.tmp / "series/demo/episodes/D2/episode.json").read_text(encoding="utf-8"))
        self.assertNotIn("image2video", saved["locks"]["toolchain"])

    def test_local_pick_obeys_tool_plan_instead_of_auto_selecting_available_tool(self):
        self.install()
        capabilities = self.tmp / "studio/capabilities.json"
        config = json.loads(capabilities.read_text(encoding="utf-8"))
        config["capabilities"]["tts"] = {
            "description": "测试配音工具",
            "preferred": {"id": "available-default", "tool": "Default", "probe": {
                "cmd": "{python} -c \"raise SystemExit(0)\""}},
            "alternatives": [{"id": "planned-voice", "tool": "Planned", "probe": {
                "cmd": "{python} -c \"raise SystemExit(0)\""}}],
        }
        capabilities.write_text(json.dumps(config), encoding="utf-8")
        r = self.sf("new", "--series", "demo", "--id", "D-local", "--title", "短剧", "--pipeline", "graphic")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.sf("plan", "D-local", "--set", "tts=local:planned-voice")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("pick", "D-local", "--capability", "tts")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("遵循计划草稿", r.stdout)
        saved = json.loads((self.tmp / "series/demo/episodes/D-local/episode.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["locks"]["toolchain"]["tts"]["provider"], "planned-voice")

    def test_render_pick_obeys_confirmed_local_tool_plan(self):
        self.install()
        capabilities = self.tmp / "studio/capabilities.json"
        config = json.loads(capabilities.read_text(encoding="utf-8"))
        config["capabilities"]["render"]["preferred"]["probe"] = {
            "cmd": "{python} -c \"raise SystemExit(0)\""}
        capabilities.write_text(json.dumps(config), encoding="utf-8")
        r = self.sf("new", "--series", "demo", "--id", "D-render", "--title", "短片", "--pipeline", "graphic")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.sf("plan", "D-render", "--set", "render=local:ffmpeg")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("pick", "D-render", "--capability", "render")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("遵循计划草稿", r.stdout)
        saved = json.loads((self.tmp / "series/demo/episodes/D-render/episode.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["locks"]["toolchain"]["render"]["provider"], "ffmpeg")

    def test_episode_guides_surface_creative_method_and_model_profile(self):
        self.install()
        r = self.sf("new", "--series", "demo", "--id", "D3", "--title", "短剧", "--pipeline", "drama")
        self.assertEqual(r.returncode, 0, r.stderr)
        brief = self.sf("guide", "D3")
        self.assertEqual(brief.returncode, 0, brief.stdout + brief.stderr)
        self.assertIn("三个方向", brief.stdout)
        meta = self.tmp / "series/demo/episodes/D3/episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "board"
        meta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        storyboard = self.tmp / "series/demo/episodes/D3/storyboard.csv"
        with storyboard.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=[*sf.SB_HEADER, "action"])
            writer.writeheader()
            writer.writerow({"shot_id": "S01", "dur_s": "5", "character": "char-a",
                             "action": "她拿起纸伞，然后转身走入雨中"})
        board = self.sf("guide", "D3")
        self.assertEqual(board.returncode, 0, board.stdout + board.stderr)
        board_text = board.stdout
        self.assertIn("S01", board_text)
        self.assertIn("同镜含多个动作节拍", board_text)
        self.assertIn("明显身体位移", board_text)
        self.assertIn("Seedance", board_text)
        self.assertIn("参考图", board_text)
        self.assertIn("因果", board_text)
        self.assertIn("预算口径", board_text)
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["tool_plan"] = {"video": {
            "route": "api", "tool": "hailuo", "provider": "hailuo", "model": "MiniMax-Hailuo-2.3",
        }}
        meta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        hailuo = self.sf("guide", "D3")
        self.assertEqual(hailuo.returncode, 0, hailuo.stdout + hailuo.stderr)
        hailuo_text = hailuo.stdout
        self.assertIn("MiniMax-Hailuo-2.3", hailuo_text)
        self.assertIn("单张首帧图", hailuo_text)
        self.assertIn("[Push in]", hailuo_text)
        self.assertIn("原生音频能力待核实", hailuo_text)
        data["tool_plan"] = {"video": {
            "route": "api", "tool": "hailuo", "provider": "hailuo", "model": "Hailuo-Future-Unverified",
        }}
        data["locks"] = {"toolchain": {"image2video": {
            "provider": "hailuo", "model": "MiniMax-Hailuo-2.3",
            "profile": {"camera_commands": {"推近": "[Push in]"}},
        }}}
        meta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        unverified = self.sf("guide", "D3")
        self.assertEqual(unverified.returncode, 0, unverified.stdout + unverified.stderr)
        unverified_text = unverified.stdout
        self.assertIn("Hailuo-Future-Unverified", unverified_text)
        self.assertIn("尚未核验这个版本", unverified_text)
        self.assertNotIn("[Push in]", unverified_text)

    def test_template_brief_does_not_pass_as_finished_creative_plan(self):
        self.install()
        r = self.sf("new", "--series", "demo", "--id", "B1", "--title", "测试", "--pipeline", "drama")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.sf("check", "B1", "--json")
        checks = {check["id"]: check for check in json.loads(r.stdout)}
        self.assertEqual(checks["brief.sections"]["status"], "FAIL")
        self.assertIn("创作方案/视觉风格", checks["brief.sections"]["message"])
        self.assertIn("创作方案/输出规格", checks["brief.sections"]["message"])

    def test_review_return_requires_fail_and_invalidates_old_report(self):
        self.install()
        ep = self.project("E-review-loop")
        folder = self.tmp / ep
        meta = folder / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "review"
        meta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        export = folder / "export" / "E-review-loop.mp4"
        export.write_bytes(b"first cut")
        report = folder / "review.md"
        report.write_text(
            "## 冷启动测试\n| 观众 | 复述 | 卡点 |\n|---|---|---|\n"
            "| A | 绒花要手工制作 | 制作过程不清楚 |\n| B | 她在做绒花 | 没听清年代 |\n"
            "| C | 传统手艺 | 不知道为什么濒危 |\n\n## 结论\n结论：pass\n", encoding="utf-8")
        r = self.sf("return", ep, "edit", "--note", "不能从冷启动复述里看懂核心信息")
        self.assertEqual(r.returncode, 1)
        report.write_text(report.read_text(encoding="utf-8").replace("结论：pass", "结论：fail"), encoding="utf-8")
        next_step = json.loads(self.sf("next", ep, "--json").stdout)
        self.assertEqual(next_step["action"]["id"], "return_edit")
        self.assertIn("return", next_step["action"]["command"])
        r = self.sf("return", ep, "edit", "--note", "S02 工序过程太快，补细节镜头")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        saved = json.loads(meta.read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "edit")
        self.assertIn("review_cycle", saved)
        self.assertNotIn("review.attest-cold-start", saved.get("attestations", {}))

        saved["status"] = "review"
        meta.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        r = self.sf("check", ep, "--json")
        checks = {check["id"]: check for check in json.loads(r.stdout)}
        self.assertEqual(checks["review.current"]["status"], "FAIL")
        self.assertEqual(checks["review.cold-start"]["status"], "PASS")

        export.write_bytes(b"revised second cut")
        report.write_text(
            "## 冷启动测试\n| 观众 | 复述 | 卡点 |\n|---|---|---|\n"
            "| A | 绒花要手工制作 | 都明白 |\n| B | 她在做绒花 | 都明白 |\n"
            "| C | 传统手艺如何制作 | 都明白 |\n\n说明：未关闭的问题应将结论填为 fail。\n"
            "## 结论\n结论：pass\n", encoding="utf-8")
        r = self.sf("check", ep, "--json")
        checks = {check["id"]: check for check in json.loads(r.stdout)}
        self.assertEqual(checks["review.current"]["status"], "PASS")
        self.assertEqual(checks["review.pass"]["status"], "PASS")

    def test_rechecks_prior_locks_after_advance(self):
        self.install()
        ep = self.project("G2")
        self.sf("approve", ep, "brief", "--note", "测试确认")
        self.sf("attest", ep, "brief.attest-hook", "--by", "ai", "--note", "测试")
        self.assertEqual(self.sf("advance", ep).returncode, 0)
        self.sf("output", ep, "--fps", "60")
        self.sf("plan", ep, "--set", "render=local:ffmpeg")
        report = json.loads(self.sf("next", ep, "--json").stdout)
        self.assertEqual(report["status"], "script")
        self.assertIn("brief.creative-confirmed", report["action"]["blockers"])
        self.assertIn("brief.tool-plan", report["action"]["blockers"])

    def test_ambiguous_short_id_requires_explicit_path(self):
        self.install()
        for series in ["甲", "乙"]:
            r = self.sf("new", "--series", series, "--id", "E1", "--title", "测试")
            self.assertEqual(r.returncode, 0, r.stderr)
        r = self.sf("next", "E1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("甲", r.stderr)
        self.assertIn("乙", r.stderr)
        self.assertEqual(self.sf("next", "series/甲/episodes/E1").returncode, 0)

    def test_install_auto_detects_codex(self):
        (self.tmp / ".codex").mkdir()
        self.install("auto")
        self.assertTrue((self.tmp / ".codex-plugin" / "plugin.json").is_file())
        self.assertTrue((self.tmp / ".agents" / "skills" / "studio-flow" / "SKILL.md").is_file())
        self.assertFalse((self.tmp / ".claude").exists())
        self.assertFalse((self.tmp / "studio" / "plugins").exists())
        rec = json.loads((self.tmp / ".studio-flow" / "install.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["hosts"], ["codex"])

    def test_install_prune_removes_old_host(self):
        (self.tmp / ".codex").mkdir()
        self.install("codex")
        r = run(["install", "--target", str(self.tmp), "--host", "qoder", "--prune"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.tmp / ".codex-plugin").exists())
        self.assertTrue((self.tmp / ".qoder-plugin" / "plugin.json").is_file())
        self.assertTrue((self.tmp / ".agents" / "skills").is_dir())

    def test_init_alias_writes_record(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.tmp / ".studio-flow" / "install.json").is_file())

    def test_brief_requires_user_approval(self):
        self.install()
        ep = self.project("E1")
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "brief.creative-confirmed" in l][0]
        self.assertIn("FAIL", line)
        r = self.sf("approve", ep, "brief", "--note", "测试确认")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "brief.creative-confirmed" in l][0]
        self.assertIn("PASS", line)
        (self.tmp / ep / "brief.md").write_text(BRIEF_OK + "\n补充一行。\n", encoding="utf-8")
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "brief.creative-confirmed" in l][0]
        self.assertIn("FAIL", line)

    def test_script_duration_lower_bound(self):
        self.install()
        ep = self.project("E2")
        self.sf("approve", ep, "brief", "--note", "测试确认")
        self.sf("attest", ep, "brief.attest-hook", "--by", "ai", "--note", "测试")
        r = self.sf("advance", ep)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.tmp / ep / "script.md").write_text("# 剧本\n\n## 台词\n[S01] 太短了。\n", encoding="utf-8")
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "script.duration" in l][0]
        self.assertIn("FAIL", line)

    def test_output_spec_invalidates_approval(self):
        self.install()
        ep = self.project("E3")
        self.sf("approve", ep, "brief", "--note", "测试确认")
        r = self.sf("output", ep, "--size", "1920x1080")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "brief.creative-confirmed" in l][0]
        self.assertIn("FAIL", line)

    def test_fetch_requires_api_key(self):
        self.install()
        ep = self.project("E4")
        env = {k: v for k, v in os.environ.items()
               if k not in ("PEXELS_API_KEY", "PIXABAY_API_KEY")}
        r = self.sf("fetch", ep, "--capability", "stock-video",
                    "--provider", "pexels", "--query", "courtyard", env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("PEXELS_API_KEY", r.stdout + r.stderr)

    def test_plan_requires_tts_for_voice_pipeline(self):
        self.install()
        ep = "series/测试/episodes/P1"
        r = self.sf("new", "--series", "测试", "--id", "P1", "--title", "计划",
                    "--pipeline", "graphic", "--duration", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("plan", ep, "--set", "render=programmatic:remotion", "--confirm")
        self.assertEqual(r.returncode, 1)
        self.assertIn("tts", r.stdout + r.stderr)
        r = self.sf("plan", ep, "--set", "render=programmatic:remotion",
                    "--set", "tts=local:voicebox", "--confirm")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_native_av_plan_skips_tts(self):
        self.install()
        ep = "series/测试/episodes/N1"
        r = self.sf("new", "--series", "测试", "--id", "N1", "--title", "原生",
                    "--pipeline", "drama", "--audio-mode", "native-av", "--duration", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("plan", ep,
                    "--set", "image=api:jimeng", "--set", "video=api:jimeng",
                    "--set", "lipsync=api:jimeng", "--set", "render=local:ffmpeg", "--confirm")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads((self.tmp / ep / "episode.json").read_text(encoding="utf-8"))
        self.assertNotIn("tts", data["tool_plan"])

    def test_anime_pipeline_new_and_scaffold(self):
        self.install()
        ep = "series/测试/episodes/A1"
        r = self.sf("new", "--series", "测试", "--id", "A1", "--title", "3D",
                    "--pipeline", "anime", "--duration", "60")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads((self.tmp / ep / "episode.json").read_text(encoding="utf-8"))
        for stage in ("model", "rig", "layout", "animate", "light", "render"):
            self.assertIn(stage, data["stages"])
        self.assertEqual(data["output"]["fps"], 24)
        self.assertTrue((self.tmp / ep / "3d").is_dir())
        self.assertTrue((self.tmp / ep / "shots").is_dir())
        r = self.sf("scaffold", ep)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        pm = self.tmp / ep / "shots" / "S01" / "prompt.md"
        text = pm.read_text(encoding="utf-8")
        for section in ("## 布局", "## 动画", "## 灯光", "## 渲染", "布局锁定"):
            self.assertIn(section, text)

    def test_anime_plan_requires_3d(self):
        self.install()
        ep = "series/测试/episodes/A2"
        r = self.sf("new", "--series", "测试", "--id", "A2", "--title", "3D计划",
                    "--pipeline", "anime", "--duration", "60")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.sf("plan", ep, "--set", "render=local:ffmpeg",
                    "--set", "tts=local:voicebox", "--confirm")
        self.assertEqual(r.returncode, 1)
        self.assertIn("3d", r.stdout + r.stderr)
        r = self.sf("plan", ep, "--set", "3d=local:blender",
                    "--set", "render=local:ffmpeg",
                    "--set", "tts=local:voicebox", "--confirm")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_tts_voicebox_end_to_end(self):
        self.install()
        ep = "series/测试/episodes/T1"
        r = self.sf("new", "--series", "测试", "--id", "T1", "--title", "配音",
                    "--pipeline", "graphic", "--duration", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.tmp / ep / "audio.csv").write_text(
            "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
            "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        card = ("# 声线卡\n- 来源：测试\n- 克隆工具：Voicebox\n- 参数：测试\n"
                "- 参考样本：assets/voices/samples/test.wav\n\n"
                "```json\n"
                '{"tool":"voicebox","profile_id":"p-test","engine":"qwen",'
                '"model":"0.6B","language":"zh","seed":7,"instruct":"温柔克制，语速 0.95"}\n'
                "```\n")
        (self.tmp / "assets" / "voices" / "voice-test.md").write_text(card, encoding="utf-8")

        stub = VoiceboxStub()
        with stub as base:
            r = self.sf("tts", ep, "--base-url", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(stub.payloads[0]["profile_id"], "p-test")
            self.assertEqual(stub.payloads[0]["language"], "zh")
            self.assertEqual(stub.payloads[0]["engine"], "qwen")
            self.assertEqual(stub.payloads[0]["instruct"], "温柔克制，语速 0.95")
        wav = self.tmp / ep / "audio" / "A01.wav"
        self.assertTrue(wav.is_file())
        self.assertGreater(wav.stat().st_size, 2048)
        with (self.tmp / ep / "audio.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["file"], "audio/A01.wav")
        data = json.loads(meta.read_text(encoding="utf-8"))
        self.assertEqual(data["locks"]["toolchain"]["tts"]["provider"], "voicebox")
        self.assertEqual(data["locks"]["toolchain"]["tts"]["profiles"]["voice-test"], "p-test")
        self.assertEqual(data["locks"]["tts"]["segments"]["A01"]["profile"], "p-test")
        self.assertGreaterEqual(stub.gen_polls, 1)
        self.assertTrue(any(c["capability"] == "tts" for c in data["tool_calls"]))

    def test_tts_openai_compatible_end_to_end(self):
        self.install()
        ep = "series/测试/episodes/T4"
        r = self.sf("new", "--series", "测试", "--id", "T4", "--title", "配音",
                    "--pipeline", "graphic", "--duration", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.tmp / ep / "audio.csv").write_text(
            "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
            "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        card = ("# 声线卡\n- 来源：测试\n- 克隆工具：OpenAI 兼容\n- 参数：测试\n"
                "- 参考样本：assets/voices/samples/test.wav\n\n"
                "```json\n"
                '{"tool":"openai-compatible","profile_id":"voice-7","model":"tts-1","language":"zh"}\n'
                "```\n")
        (self.tmp / "assets" / "voices" / "voice-test.md").write_text(card, encoding="utf-8")

        stub = VoiceboxStub()
        with stub as base:
            r = self.sf("tts", ep, "--api", "openai", "--provider", "openai-compatible",
                        "--base-url", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(stub.speech_payloads[0]["voice"], "voice-7")
            self.assertEqual(stub.speech_payloads[0]["model"], "tts-1")
            self.assertEqual(stub.speech_payloads[0]["input"], "你好世界")
        self.assertTrue((self.tmp / ep / "audio" / "A01.wav").is_file())
        data = json.loads(meta.read_text(encoding="utf-8"))
        self.assertEqual(data["locks"]["toolchain"]["tts"]["provider"], "openai-compatible")
        self.assertEqual(data["locks"]["tts"]["api"], "openai")
        self.assertTrue(any(c["provider"] == "openai-compatible" for c in data["tool_calls"]))

    def test_tts_refuses_without_profile(self):
        self.install()
        ep = "series/测试/episodes/T2"
        self.sf("new", "--series", "测试", "--id", "T2", "--title", "配音",
                "--pipeline", "graphic", "--duration", "30")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.tmp / ep / "audio.csv").write_text(
            "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
            "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        with VoiceboxStub() as base:
            r = self.sf("tts", ep, "--base-url", base)
            self.assertEqual(r.returncode, 1)
            self.assertIn("profile_id", r.stdout + r.stderr)

    def test_tts_reports_unreachable_service(self):
        self.install()
        ep = "series/测试/episodes/T3"
        self.sf("new", "--series", "测试", "--id", "T3", "--title", "配音",
                "--pipeline", "graphic", "--duration", "30")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.tmp / ep / "audio.csv").write_text(
            "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
            "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        r = self.sf("tts", ep, "--base-url", "http://127.0.0.1:1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("不可达", r.stdout + r.stderr)

    def test_tts_regenerates_when_text_changes(self):
        self.install()
        ep = "series/测试/episodes/T5"
        self.sf("new", "--series", "测试", "--id", "T5", "--title", "改词",
                "--pipeline", "graphic", "--duration", "30")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        audio_csv = self.tmp / ep / "audio.csv"
        header = "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
        audio_csv.write_text(header + "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        card = ("# 声线卡\n- 来源：测试\n- 克隆工具：Voicebox\n- 参数：测试\n"
                "- 参考样本：assets/voices/samples/test.wav\n\n"
                "```json\n"
                '{"tool":"voicebox","profile_id":"p-test","engine":"qwen",'
                '"model":"0.6B","language":"zh","seed":7}\n'
                "```\n")
        (self.tmp / "assets" / "voices" / "voice-test.md").write_text(card, encoding="utf-8")

        stub = VoiceboxStub()
        with stub as base:
            r = self.sf("tts", ep, "--base-url", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            audio_csv.write_text(header + "A01,S01,旁白,voice-test,再见世界,,\n", encoding="utf-8")
            r = self.sf("check", ep)
            line = [l for l in r.stdout.splitlines() if "audio.text-hash" in l][0]
            self.assertIn("FAIL", line)
            r = self.sf("tts", ep, "--base-url", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("[REGEN]", r.stdout)
            self.assertEqual(stub.payloads[-1]["text"], "再见世界")
            r = self.sf("check", ep)
            line = [l for l in r.stdout.splitlines() if "audio.text-hash" in l][0]
            self.assertIn("PASS", line)
        data = json.loads(meta.read_text(encoding="utf-8"))
        self.assertEqual(len(data["locks"]["tts"]["segments"]), 1)

    def test_tts_adopts_legacy_audio(self):
        self.install()
        ep = "series/测试/episodes/T6"
        self.sf("new", "--series", "测试", "--id", "T6", "--title", "旧音频",
                "--pipeline", "graphic", "--duration", "30")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.tmp / ep / "audio.csv").write_text(
            "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
            "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        write_wav(self.tmp / ep / "audio" / "A01.wav", seconds=1.0)
        card = ("# 声线卡\n- 来源：测试\n- 克隆工具：Voicebox\n- 参数：测试\n"
                "- 参考样本：assets/voices/samples/test.wav\n\n"
                "```json\n"
                '{"tool":"voicebox","profile_id":"p-test","engine":"qwen",'
                '"model":"0.6B","language":"zh","seed":7}\n'
                "```\n")
        (self.tmp / "assets" / "voices" / "voice-test.md").write_text(card, encoding="utf-8")
        stub = VoiceboxStub()
        with stub as base:
            r = self.sf("tts", ep, "--base-url", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(stub.payloads, [])
            self.assertIn("跳过已存在 1", r.stdout)
        data = json.loads(meta.read_text(encoding="utf-8"))
        self.assertIn("text_sha", data["locks"]["tts"]["segments"]["A01"])
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "audio.text-hash" in l][0]
        self.assertIn("PASS", line)

    def test_voice_creates_card_and_profile(self):
        self.install()
        ep = "series/测试/episodes/V1"
        self.sf("new", "--series", "测试", "--id", "V1", "--title", "声线",
                "--pipeline", "graphic", "--duration", "30")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "assets"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        sample = self.tmp / "ref.wav"
        write_wav(sample, seconds=6.0)

        stub = VoiceboxStub()
        with stub as base:
            r = self.sf("voice", ep, "--id", "voice-test", "--sample", str(sample),
                        "--reference-text", "你好世界",
                        "--base-url", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(stub.profiles[0]["voice_type"], "cloned")
            self.assertEqual(stub.samples[0]["reference_text"], "你好世界")
        card = self.tmp / "assets" / "voices" / "voice-test.md"
        text = card.read_text(encoding="utf-8")
        m = re.search(r"```json\s*(.*?)```", text, re.S)
        machine = json.loads(m.group(1))
        self.assertEqual(machine["profile_id"], "p-new")
        self.assertEqual(machine["sample"], "assets/voices/samples/voice-test.wav")
        self.assertTrue((self.tmp / "assets" / "voices" / "samples" / "voice-test.wav").is_file())
        data = json.loads(meta.read_text(encoding="utf-8"))
        self.assertTrue(any("voice-create" in c.get("note", "") for c in data["tool_calls"]))

    def test_audio_voice_sample_gate_flags_background(self):
        self.install()
        ep = "series/测试/episodes/V3"
        self.sf("new", "--series", "测试", "--id", "V3", "--title", "样本",
                "--pipeline", "graphic", "--duration", "30")
        meta = self.tmp / ep / "episode.json"
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["status"] = "audio"
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.tmp / ep / "audio.csv").write_text(
            "seg_id,shot_id,speaker,voice_id,text,file,dur_s\n"
            "A01,S01,旁白,voice-test,你好世界,,\n", encoding="utf-8")
        write_wav(self.tmp / "assets" / "voices" / "samples" / "test.wav", seconds=6.0)
        card = ("# 声线卡\n- 来源：测试\n- 克隆工具：Voicebox\n- 参数：测试\n"
                "- 参考样本：assets/voices/samples/test.wav\n\n"
                "```json\n"
                '{"tool":"voicebox","profile_id":"p-test","engine":"qwen",'
                '"model":"0.6B","language":"zh","seed":7,'
                '"sample":"assets/voices/samples/test.wav","sample_dur_s":6,'
                '"sample_noise_floor_db":-30}\n'
                "```\n")
        (self.tmp / "assets" / "voices" / "voice-test.md").write_text(card, encoding="utf-8")
        r = self.sf("check", ep)
        line = [l for l in r.stdout.splitlines() if "audio.voice-sample" in l][0]
        self.assertIn("FAIL", line)

    def test_scaffold_carries_board_action_and_camera_without_overwriting_edits(self):
        self.install()
        ep = self.project("E-board-notes")
        board = self.tmp / ep / "storyboard.csv"
        with (self.tmp / "studio" / "templates" / "storyboard.csv").open(encoding="utf-8") as f:
            header = next(csv.reader(f))
        fields = {name: "" for name in header}
        fields.update(shot_id="S01", start_s="0", dur_s="3", action="收回指尖",
                      camera="推近", motion="缓慢推近 6%", fx="纸纹呼吸", transition="开场硬切")
        with board.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=header)
            w.writeheader()
            w.writerow(fields)
        r = self.sf("scaffold", ep)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        prompt = self.tmp / ep / "shots" / "S01" / "prompt.md"
        body = prompt.read_text(encoding="utf-8")
        self.assertIn("## 分镜摘录（建镜时）", body)
        for text in ("时长（秒）：3", "主体动作：收回指尖", "运镜：推近，缓慢推近 6%", "动效：纸纹呼吸"):
            self.assertIn(text, body)
        self.assertNotIn("{{BOARD_NOTES}}", body)
        prompt.write_text(body + "\n人工补充\n", encoding="utf-8")
        self.assertEqual(self.sf("scaffold", ep).returncode, 0)
        self.assertTrue(prompt.read_text(encoding="utf-8").endswith("\n人工补充\n"))

    def test_migrate_fills_legacy_schema(self):
        self.install()
        d = self.tmp / "series/测试/episodes/L1"
        d.mkdir(parents=True)
        legacy = {
            "id": "L1", "series": "测试", "title": "旧集", "pipeline": "graphic",
            "status": "brief",
            "stages": ["brief", "script", "assets", "audio", "shots", "edit", "review", "publish", "archive"],
            "target_duration_s": 30, "history": [], "locks": {"image_model": None},
            "attestations": {}, "publish": {}, "metrics": {},
        }
        (d / "episode.json").write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        r = self.sf("migrate", "series/测试/episodes/L1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads((d / "episode.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], 2)
        self.assertEqual(data["audio_mode"], "voiceover")
        self.assertEqual(data["output"], {"width": 1080, "height": 1920, "fps": 30})
        self.assertEqual(data["tool_calls"], [])
        self.assertIn("tts", data["locks"])
        self.assertEqual(data["required_assets"], ["voice", "style"])


# 单元测试复用命令行入口导出的类型和检查函数，CLI 集成测试仍从独立进程运行。
spec = importlib.util.spec_from_file_location("sf_under_test", SF)
sf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sf)
from studio_flow.learning import classify_reason, parse_take_rows, series_learning_report


class EpisodeStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-state-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "episode.json").write_text("{}", encoding="utf-8")

    def test_stale_snapshot_cannot_overwrite_another_writer(self):
        first, stale = sf.EP(self.tmp), sf.EP(self.tmp)
        first.data["title"] = "已保存"
        first.save()
        stale.data["title"] = "旧副本"
        with self.assertRaisesRegex(SystemExit, "其他操作"):
            stale.save()
        self.assertEqual(sf.EP(self.tmp).data["title"], "已保存")
        self.assertFalse((self.tmp / "episode.json.tmp").exists())


class BoardMotionTests(unittest.TestCase):

    @staticmethod
    def rows(n, transitions=None, fixed=False):
        trans = transitions or [""] + ["硬切"] * (n - 1)
        cams = ["推近", "横移", "拉远", "上下摇"]
        moves = ["缓慢推近", "左移 5%", "缓慢拉远", "向下 6%"]
        out = []
        for i in range(n):
            out.append({
                "shot_id": f"S{i + 1:02d}",
                "camera": "固定" if fixed else cams[i % 4],
                "motion": "固定" if fixed else moves[i % 4],
                "fx": "描线生长 + 纸纹呼吸",
                "transition": trans[i],
            })
        return out

    def test_header_has_motion_columns(self):
        for col in ("fx", "transition"):
            self.assertIn(col, sf.SB_HEADER)

    def test_requires_fx_and_transition(self):
        rows = self.rows(4)
        self.assertEqual(sf.board_motion(rows)["status"], "PASS")
        rows[1]["fx"] = ""
        self.assertEqual(sf.board_motion(rows)["status"], "FAIL")
        rows = self.rows(4)
        rows[2]["transition"] = ""
        self.assertEqual(sf.board_motion(rows)["status"], "FAIL")

    def test_transition_variety(self):
        rows = self.rows(6)
        self.assertEqual(sf.board_motion(rows)["status"], "FAIL")
        rows[3]["transition"] = "墨滴"
        self.assertEqual(sf.board_motion(rows)["status"], "PASS")

    def test_all_still_rejected(self):
        self.assertEqual(sf.board_motion(self.rows(6, fixed=True))["status"], "FAIL")


class BoardActionTimelineTests(unittest.TestCase):

    @staticmethod
    def rows():
        return [
            {"shot_id": "S01", "start_s": "0", "dur_s": "3", "action": "低头捻绒花",
             "transition": "开场硬切", "notes": ""},
            {"shot_id": "S02", "start_s": "3", "dur_s": "2.5", "action": "抬头看向镜头",
             "transition": "硬切", "notes": ""},
        ]

    def test_action_skips_old_table_and_rejects_blank(self):
        self.assertEqual(sf.board_action([{"shot_id": "S01"}])["status"], "SKIP")
        rows = self.rows()
        rows[1]["action"] = "  "
        self.assertEqual(sf.board_action(rows)["status"], "FAIL")
        self.assertIn("S02", sf.board_action(rows)["message"])

    def test_action_accepts_filled_rows(self):
        self.assertEqual(sf.board_action(self.rows())["status"], "PASS")

    def test_timeline_skips_old_table(self):
        self.assertEqual(sf.board_timeline([{"shot_id": "S01", "dur_s": "3"}])["status"], "SKIP")

    def test_timeline_allows_contiguous_and_documented_dissolve(self):
        rows = self.rows()
        self.assertEqual(sf.board_timeline(rows)["status"], "PASS")
        rows[1].update(start_s="2.7", dur_s="2.3", transition="叠化", notes="与 S01 叠化 0.3s")
        r = sf.board_timeline(rows)
        self.assertEqual(r["status"], "PASS", r)
        self.assertIn("含叠化", r["message"])

    def test_timeline_rejects_gap_and_overlap_without_explanation(self):
        rows = self.rows()
        rows[1]["start_s"] = "3.5"
        self.assertEqual(sf.board_timeline(rows)["status"], "FAIL")
        rows[1]["start_s"] = "2.9"
        self.assertEqual(sf.board_timeline(rows)["status"], "FAIL")
        rows[1]["start_s"] = "2"
        self.assertEqual(sf.board_timeline(rows)["status"], "FAIL")
        rows[1].update(transition="叠化", notes="前镜末段与本镜首段叠化 1s")
        self.assertEqual(sf.board_timeline(rows)["status"], "PASS")

    def test_timeline_documented_gap_is_deliberate(self):
        rows = self.rows()
        rows[0]["notes"] = "留白 0.5s，等待旁白收尾"
        rows[1]["start_s"] = "3.5"
        self.assertEqual(sf.board_timeline(rows)["status"], "PASS")
        rows[0].update(start_s="0.5", notes="片头黑场 0.5s")
        self.assertEqual(sf.board_timeline(rows)["status"], "PASS")

    def test_timeline_rejects_invalid_and_unexplained_early_end(self):
        for bad in ("", "-1", "NaN", "inf", "abc"):
            with self.subTest(start=bad):
                rows = self.rows()
                rows[1]["start_s"] = bad
                self.assertEqual(sf.board_timeline(rows)["status"], "FAIL")
        rows = self.rows()
        rows[1]["start_s"] = "2"
        self.assertEqual(sf.board_timeline(rows)["status"], "FAIL")
        rows[1].update(transition="叠化", notes="尾段由转场黑场收束 1s")
        self.assertEqual(sf.board_timeline(rows)["status"], "PASS")


class BoardLanguageTests(unittest.TestCase):

    @staticmethod
    def rows(n):
        sizes = ["近景", "特写", "中景", "近景"]
        angles = ["侧 45°", "俯拍 15°", "平视", "侧 45°"]
        return [{
            "shot_id": f"S{i + 1:02d}",
            "shot_type": sizes[i % 4],
            "angle": angles[i % 4],
            "lens": "85mm",
            "composition": "三分法",
            "lighting": "侧光",
            "pov": "客观",
        } for i in range(n)]

    def test_skips_without_language_columns(self):
        rows = [{"shot_id": "S01", "camera": "固定", "motion": "推近",
                 "fx": "描线", "transition": ""}]
        r = sf.board_language(rows)
        self.assertEqual(r["status"], "SKIP")

    def test_passes_with_full_columns(self):
        self.assertEqual(sf.board_language(self.rows(4))["status"], "PASS")

    def test_fails_on_missing_value(self):
        rows = self.rows(4)
        rows[1]["lighting"] = ""
        self.assertEqual(sf.board_language(rows)["status"], "FAIL")

    def test_requires_size_variety(self):
        rows = self.rows(4)
        for r in rows:
            r["shot_type"] = "近景"
        self.assertEqual(sf.board_language(rows)["status"], "FAIL")

    def test_requires_angle_variety(self):
        rows = self.rows(3)
        for r in rows:
            r["angle"] = "平视"
        self.assertEqual(sf.board_language(rows)["status"], "FAIL")


class AudioGateTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-audio-"))
        self.assets = self.tmp / "assets"
        (self.assets / "voices").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_ep(self, audio_rows, card=None, locks=None, mode="voiceover", name="ep"):
        d = self.tmp / name
        d.mkdir()
        data = {"id": "X", "pipeline": "graphic", "status": "audio",
                "stages": ["brief", "script", "assets", "audio", "shots",
                           "edit", "review", "publish", "archive"],
                "audio_mode": mode, "attest_required": {}, "locks": locks or {}}
        (d / "episode.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with (d / "audio.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=sf.AUDIO_HEADER)
            w.writeheader()
            w.writerows(audio_rows)
        if card:
            (self.assets / "voices" / f"{card['id']}.md").write_text(card["text"], encoding="utf-8")
        return sf.EP(d, assets=self.assets)

    def results(self, ep):
        return {r["id"]: r["status"] for r in sf.checks_audio(ep)}

    def test_missing_declared_sample_is_a_failure(self):
        card = {"id": "voice-x", "text": '```json\n{"sample":"missing.wav"}\n```'}
        ep = self.make_ep([{"seg_id": "A01", "voice_id": "voice-x"}], card)
        self.assertEqual(self.results(ep)["audio.voice-sample"], "FAIL")

    def test_mock_audio_placeholder_is_skipped(self):
        ep = self.make_ep([{"seg_id": "A01", "shot_id": "S01", "speaker": "旁白",
                            "voice_id": "", "text": "你好", "file": "audio/A01.wav", "dur_s": "1.0"}])
        sf._write_silent_wav(ep.dir / "audio" / "A01.mock.wav")
        self.assertEqual(self.results(ep)["audio.files"], "SKIP")

    def test_voice_lock_validates_profile_and_tool(self):
        card = ("# 声线卡\n\n```json\n"
                '{"tool":"voicebox","profile_id":"p1","language":"zh"}\n```\n')
        rows = [{"seg_id": "A01", "shot_id": "S01", "speaker": "旁白",
                 "voice_id": "voice-x", "text": "你好", "file": "audio/A01.wav", "dur_s": "1"}]
        ep = self.make_ep(rows, {"id": "voice-x", "text": card},
                          {"toolchain": {"tts": {"provider": "voicebox"}}})
        self.assertEqual(self.results(ep)["audio.voice-lock"], "PASS")
        ep.data["locks"]["toolchain"]["tts"]["provider"] = "cosyvoice2"
        self.assertEqual(self.results(ep)["audio.voice-lock"], "FAIL")
        no_profile = card.replace('"profile_id":"p1"', '"profile_id":""')
        ep2 = self.make_ep(rows, {"id": "voice-x", "text": no_profile},
                           {"toolchain": {"tts": {"provider": "voicebox"}}}, name="ep2")
        self.assertEqual(self.results(ep2)["audio.voice-lock"], "FAIL")

    def test_voice_card_json_block(self):
        p = self.tmp / "card.md"
        p.write_text('前言\n```json\n{"tool":"voicebox","profile_id":"p1"}\n```\n', encoding="utf-8")
        self.assertEqual(sf.voice_card_params(p),
                         {"tool": "voicebox", "profile_id": "p1"})
        p.write_text("无参数块", encoding="utf-8")
        self.assertIsNone(sf.voice_card_params(p))

    def test_probe_http(self):
        with VoiceboxStub() as base:
            self.assertTrue(sf.probe_http(f"{base}/health"))
            self.assertFalse(sf.probe_http(f"{base}/missing", 1))

    def test_probe_python_placeholder(self):
        self.assertTrue(sf.probe_entry({"probe": {"cmd": '{python} -c "import sys"'}}, {}))
        self.assertFalse(sf.probe_entry(
            {"probe": {"cmd": '{python} -c "import definitely_missing_module_xyz"'}}, {}))


class ShotsAcceptanceTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-accept-"))
        (self.tmp / "shots" / "S01").mkdir(parents=True)
        with (self.tmp / "storyboard.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=sf.SB_HEADER)
            w.writeheader()
            w.writerow({"shot_id": "S01", "dur_s": "3", "character": "char-a",
                        "scene": "scene-a", "prop": "", "shot_type": "近景",
                        "camera": "固定", "motion": "缓慢推近", "fx": "纸纹",
                        "transition": "开场硬切", "line": "你好",
                        "audio_ref": "", "ref_images": ""})
        (self.tmp / "episode.json").write_text(json.dumps(
            {"id": "X", "pipeline": "drama", "status": "shots",
             "stages": ["shots"], "extra_checks": {"shots": ["shots.acceptance"]}},
            ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def result(self):
        return sf.extra_shots_acceptance(sf.EP(self.tmp))

    def test_shot_digest_requires_all_prompts(self):
        ep = sf.EP(self.tmp)
        prompt = self.tmp / "shots/S01/prompt.md"
        prompt.write_text("## 提示词\n镜头一", encoding="utf-8")
        self.assertIsNotNone(sf.approval_digest(ep, "shots"))
        with (self.tmp / "storyboard.csv").open("a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(["S02", "3"])
        self.assertIsNone(sf.approval_digest(ep, "shots"))

    def test_requires_acceptance_section(self):
        (self.tmp / "shots" / "S01" / "prompt.md").write_text(
            "## 模型\nx\n## 参考\nx\n## take 记录\nx\n## 抽检\nx\n", encoding="utf-8")
        self.assertEqual(self.result()["status"], "FAIL")

    def test_template_placeholder_does_not_pass(self):
        (self.tmp / "shots" / "S01" / "prompt.md").write_text(
            "## 验收\n结论：未通过（原因）→ 改后重抽；全部勾选后写 `结论：通过`。\n",
            encoding="utf-8")
        self.assertEqual(self.result()["status"], "FAIL")

    def test_passed_acceptance(self):
        (self.tmp / "shots" / "S01" / "prompt.md").write_text(
            "## 验收\n- [x] 人物一致性\n\n结论：通过（take-02）\n", encoding="utf-8")
        self.assertEqual(self.result()["status"], "PASS")


class ShotsPrecheckTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-precheck-"))
        assets = self.tmp / "assets"
        (assets / "characters" / "refs").mkdir(parents=True)
        (assets / "scenes" / "refs").mkdir(parents=True)
        (assets / "characters" / "char-a.md").write_text(
            "# 角色卡\n\n## 参考图\n- refs/char-a-front.png\n- refs/char-a-45.png\n- refs/char-a-full.png\n\n"
            "## 一致性锚点\n1. 脸型\n2. 发型\n3. 服装\n4. 配饰\n", encoding="utf-8")
        for name in ("char-a-front.png", "char-a-45.png", "char-a-full.png"):
            (assets / "characters" / "refs" / name).write_bytes(b"png")
        (assets / "scenes" / "scene-a.md").write_text(
            "# 场景卡\n\n## 参考图\n- refs/scene-a-base.png\n", encoding="utf-8")
        (assets / "scenes" / "refs" / "scene-a-base.png").write_bytes(b"png")
        self.write_storyboard(["S01"])
        (self.tmp / "episode.json").write_text(json.dumps({
            "id": "P", "pipeline": "drama", "status": "shots", "stages": ["shots"],
            "provider_policy": "api",
            "locks": {"toolchain": {"image2video": {"provider": "jimeng", "model": "Seedance 2.x"}}},
            "extra_checks": {"shots": ["shots.precheck", "shots.acceptance"]},
        }, ensure_ascii=False), encoding="utf-8")
        self.write_shot("S01", style="电影质感，16:9，冷白日光", model="Seedance 2.x")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_storyboard(self, ids):
        with (self.tmp / "storyboard.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=sf.SB_HEADER)
            w.writeheader()
            for sid in ids:
                w.writerow({"shot_id": sid, "dur_s": "3", "character": "char-a",
                            "scene": "scene-a", "prop": "", "shot_type": "近景",
                            "camera": "固定", "motion": "缓慢推近", "fx": "纸纹",
                            "transition": "开场硬切", "line": "你好",
                            "audio_ref": "", "ref_images": ""})

    def write_shot(self, sid, style, model="Seedance 2.x", refs=True):
        d = self.tmp / "shots" / sid
        (d / "refs").mkdir(parents=True, exist_ok=True)
        (d / "refs" / "char-a-front.png").write_bytes(b"png")
        (d / "refs" / "scene-a-base.png").write_bytes(b"png")
        ref_line = ("- 图1 refs/char-a-front.png 控制人物A\n"
                    "- 图2 refs/scene-a-base.png 控制场景") if refs else ""
        (d / "prompt.md").write_text(
            f"# 镜头：{sid}\n\n## 模型\n- 生视频：{model}\n\n## 风格\n{style}\n\n"
            f"## 参考图\n{ref_line}\n\n## seed\n42\n\n正文 @char-a scene-a\n",
            encoding="utf-8")

    def result(self):
        return sf.extra_shots_precheck(sf.EP(self.tmp, assets=self.tmp / "assets"))

    def test_pass(self):
        self.assertEqual(self.result()["status"], "PASS")

    def test_missing_style_fails(self):
        (self.tmp / "shots" / "S01" / "prompt.md").write_text(
            "## 模型\n- 生视频：Seedance 2.x\n## 参考图\n- 图1 refs/char-a-front.png 控制人物A\n"
            "## seed\n42\n正文 @char-a scene-a\n", encoding="utf-8")
        self.assertEqual(self.result()["status"], "FAIL")

    def test_style_mismatch_fails(self):
        self.write_storyboard(["S01", "S02"])
        self.write_shot("S02", style="古装宫廷，冷调")
        self.assertEqual(self.result()["status"], "FAIL")
        self.assertIn("风格", self.result()["message"])

    def test_missing_refs_purpose_fails(self):
        self.write_shot("S01", style="电影质感，16:9，冷白日光", refs=False)
        self.assertEqual(self.result()["status"], "FAIL")

    def _rewrite_refs(self, lines):
        prompt = self.tmp / "shots" / "S01" / "prompt.md"
        text = prompt.read_text(encoding="utf-8")
        updated, count = re.subn(r"## 参考图\n.*?\n\n## seed", lambda _: f"## 参考图\n{lines}\n\n## seed",
                                 text, flags=re.S)
        self.assertEqual(count, 1)
        prompt.write_text(updated, encoding="utf-8")

    def test_one_blank_ref_purpose_is_not_covered_by_another_row(self):
        self._rewrite_refs("- 图1 refs/char-a-front.png 控制\n- 图2 refs/scene-a-base.png 控制场景")
        r = self.result()
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("char-a-front.png", r["message"])

    def test_ref_table_requires_purpose_for_each_row(self):
        self._rewrite_refs("| 图号 | 文件 | 控制什么 |\n|---|---|---|\n"
                            "| 图1 | refs/char-a-front.png | 人物 A 面部身份 |\n"
                            "| 图2 | refs/scene-a-base.png | 庭院空间与站位 |")
        self.assertEqual(self.result()["status"], "PASS", self.result())
        self._rewrite_refs("| 图号 | 文件 | 控制什么 |\n|---|---|---|\n"
                            "| 图1 | refs/char-a-front.png | 控制什么 |\n"
                            "| 图2 | refs/scene-a-base.png | 庭院空间与站位 |")
        self.assertEqual(self.result()["status"], "FAIL")

    def test_multiple_refs_need_separate_rows(self):
        self._rewrite_refs("- 图1 refs/char-a-front.png、refs/scene-a-base.png 控制人物与场景")
        self.assertEqual(self.result()["status"], "FAIL")

    def test_missing_prompt_ref_file_fails(self):
        (self.tmp / "shots" / "S01" / "refs" / "char-a-front.png").unlink()
        r = self.result()
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("参考图文件缺失", r["message"])

    def test_missing_asset_card_fails(self):
        (self.tmp / "assets" / "characters" / "char-a.md").unlink()
        r = self.result()
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("缺资产卡", r["message"])

    def test_missing_lock_fails(self):
        data = json.loads((self.tmp / "episode.json").read_text(encoding="utf-8"))
        data["locks"] = {}
        (self.tmp / "episode.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.result()["status"], "FAIL")


class SeriesLearningTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="sf-series-learning-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.episodes = self.root / "series" / "show" / "episodes"
        self.episodes.mkdir(parents=True)

    def write_episode(self, name, take_rows):
        folder = self.episodes / name
        shot = folder / "shots" / "S01"
        shot.mkdir(parents=True)
        (folder / "episode.json").write_text(json.dumps({
            "id": name, "series": "show", "pipeline": "drama", "status": "review",
            "stages": ["shots", "review"],
            "locks": {"toolchain": {"image2video": {"provider": "jimeng", "model": "Seedance"}}},
            "metrics": {"credits": 12},
        }), encoding="utf-8")
        (folder / "storyboard.csv").write_text("shot_id,dur_s\nS01,3\n", encoding="utf-8")
        prompt = "## take 记录\n| 序号 | 结果 | 废片原因/有效做法 | 改动与成本 |\n|---|---|---|---|\n"
        prompt += "\n".join(take_rows) + "\n\n## 抽检\n"
        (shot / "prompt.md").write_text(prompt, encoding="utf-8")
        return folder

    def test_take_parser_and_failure_classifier(self):
        rows = parse_take_rows(
            "| take-01 | 采用 | 手势自然 | 降到低档 |\n"
            "| take-02 | 未采用 | 人物没有向前走 | 拆成两镜 |\n"
            "| take-03 | 待填 | | |\n")
        self.assertEqual([row["outcome"] for row in rows], ["accepted", "rejected"])
        self.assertIn("动作未完成", classify_reason(rows[1]["reason"]))

    def test_series_report_aggregates_observed_failures_and_models(self):
        self.write_episode("E01", [
            "| take-01 | 采用 | 姿态自然 | 低档 |",
            "| take-02 | 未采用 | 人物没有向前走 | 拆成预备/迈步 |",
            "| take-03 | 未通过 | 手指变形，多一根 | 手部遮挡 |",
        ])
        current = self.write_episode("E02", [])
        report = series_learning_report(sf.EP(current))
        self.assertEqual(len(report["episodes"]), 1)
        self.assertEqual(report["failures"]["动作未完成"], 1)
        self.assertEqual(report["failures"]["形变穿模"], 1)
        model = report["models"][("jimeng", "Seedance")]
        self.assertEqual(model["accepted"], 1)
        self.assertEqual(model["rejected"], 2)
        self.assertEqual(model["credits"], 12)


class InstalledProjectUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_init_warns_when_framework_outdated(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec_path = self.tmp / ".studio-flow" / "install.json"
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        rec["version"] = "0.0.1"
        rec["frameworkVersion"] = "0.0.1"
        rec_path.write_text(json.dumps(rec), encoding="utf-8")
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[WARN]", r.stdout)
        self.assertIn("sf sync", r.stdout)
        rec2 = json.loads(rec_path.read_text(encoding="utf-8"))
        self.assertEqual(rec2["frameworkVersion"], "0.0.1")

    def test_init_force_updates_framework_version(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec_path = self.tmp / ".studio-flow" / "install.json"
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        rec["version"] = "0.0.1"
        rec["frameworkVersion"] = "0.0.1"
        rec_path.write_text(json.dumps(rec), encoding="utf-8")
        r = run(["init", str(self.tmp), "--host", "generic", "--force"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec2 = json.loads(rec_path.read_text(encoding="utf-8"))
        current = json.loads((ROOT / "studio" / "plugins" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(rec2["frameworkVersion"], current["version"])

    def _mark_outdated(self, version="0.0.1"):
        rec_path = self.tmp / ".studio-flow" / "install.json"
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        rec["version"] = version
        rec["frameworkVersion"] = version
        rec_path.write_text(json.dumps(rec), encoding="utf-8")
        return rec_path

    def test_sync_requires_install_record(self):
        r = run(["sync", str(self.tmp)])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("install.json", r.stdout + r.stderr)

    def test_sync_updates_framework_and_keeps_project_files(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        keep = self.tmp / "series" / "demo" / "brief.md"
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text("keep\n", encoding="utf-8")
        rec_path = self._mark_outdated()
        r = run(["sync", str(self.tmp)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        current = json.loads((ROOT / "studio" / "plugins" / "manifest.json").read_text(encoding="utf-8"))
        rec2 = json.loads(rec_path.read_text(encoding="utf-8"))
        self.assertEqual(rec2["frameworkVersion"], current["version"])
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep\n")

    def test_sync_dry_run_keeps_record(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec_path = self._mark_outdated()
        r = run(["sync", str(self.tmp), "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[DRY]", r.stdout)
        rec2 = json.loads(rec_path.read_text(encoding="utf-8"))
        self.assertEqual(rec2["frameworkVersion"], "0.0.1")

    def test_version_reports_project_framework(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run(["version", "--path", str(self.tmp), "--json"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        current = json.loads((ROOT / "studio" / "plugins" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(data["project"]["frameworkVersion"], current["version"])

    def test_version_warns_when_project_outdated(self):
        r = run(["init", str(self.tmp), "--host", "generic"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self._mark_outdated()
        r = run(["version", "--path", str(self.tmp)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[WARN]", r.stdout)
        self.assertIn("sf sync", r.stdout)


class VersionUpgradeTests(unittest.TestCase):
    def test_version_outputs_current_version(self):
        r = run(["version"])
        self.assertEqual(r.returncode, 0)
        self.assertIn("studio-flow", r.stdout)
        self.assertRegex(r.stdout, r"\d+\.\d+\.\d+")

    def test_version_json(self):
        r = run(["version", "--json"])
        data = json.loads(r.stdout)
        self.assertRegex(data["version"], r"^\d+\.\d+\.\d+$")
        self.assertIn(data["install"], {"npm", "source"})

    def fake_npm(self, version):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        if os.name == "nt":
            (tmp / "npm.cmd").write_text(f"@echo off\r\necho {version}\r\n", encoding="utf-8")
        else:
            p = tmp / "npm"
            p.write_text(f"#!/bin/sh\necho {version}\n", encoding="utf-8")
            p.chmod(0o755)
        env = dict(os.environ)
        env["PATH"] = str(tmp) + os.pathsep + env.get("PATH", "")
        return env

    def test_upgrade_check_reports_newer(self):
        r = run(["upgrade", "--check"], env=self.fake_npm("9.9.9"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("可升级", r.stdout)
        self.assertIn("9.9.9", r.stdout)

    def test_upgrade_check_up_to_date(self):
        current = json.loads((ROOT / "studio" / "plugins" / "manifest.json").read_text(encoding="utf-8"))
        r = run(["upgrade", "--check"], env=self.fake_npm(current["version"]))
        self.assertEqual(r.returncode, 0)
        self.assertIn("已是最新", r.stdout)


if __name__ == "__main__":
    unittest.main()
