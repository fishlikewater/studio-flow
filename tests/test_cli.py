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
        for cmd in ("init", "install", "approve", "output", "spend", "fetch", "advance",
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


class BoardMotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("sf_under_test", ROOT / "studio" / "tools" / "sf.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.sf = mod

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
            self.assertIn(col, self.sf.SB_HEADER)

    def test_requires_fx_and_transition(self):
        rows = self.rows(4)
        self.assertEqual(self.sf.board_motion(rows)["status"], "PASS")
        rows[1]["fx"] = ""
        self.assertEqual(self.sf.board_motion(rows)["status"], "FAIL")
        rows = self.rows(4)
        rows[2]["transition"] = ""
        self.assertEqual(self.sf.board_motion(rows)["status"], "FAIL")

    def test_transition_variety(self):
        rows = self.rows(6)
        self.assertEqual(self.sf.board_motion(rows)["status"], "FAIL")
        rows[3]["transition"] = "墨滴"
        self.assertEqual(self.sf.board_motion(rows)["status"], "PASS")

    def test_all_still_rejected(self):
        self.assertEqual(self.sf.board_motion(self.rows(6, fixed=True))["status"], "FAIL")


class BoardLanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("sf_lang_under_test", ROOT / "studio" / "tools" / "sf.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.sf = mod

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
        r = self.sf.board_language(rows)
        self.assertEqual(r["status"], "SKIP")

    def test_passes_with_full_columns(self):
        self.assertEqual(self.sf.board_language(self.rows(4))["status"], "PASS")

    def test_fails_on_missing_value(self):
        rows = self.rows(4)
        rows[1]["lighting"] = ""
        self.assertEqual(self.sf.board_language(rows)["status"], "FAIL")

    def test_requires_size_variety(self):
        rows = self.rows(4)
        for r in rows:
            r["shot_type"] = "近景"
        self.assertEqual(self.sf.board_language(rows)["status"], "FAIL")

    def test_requires_angle_variety(self):
        rows = self.rows(3)
        for r in rows:
            r["angle"] = "平视"
        self.assertEqual(self.sf.board_language(rows)["status"], "FAIL")


class AudioGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("sf_audio_under_test", ROOT / "studio" / "tools" / "sf.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.mod = mod
        cls.original_assets = mod.ASSETS

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-audio-"))
        self.mod.ASSETS = self.tmp / "assets"
        (self.mod.ASSETS / "voices").mkdir(parents=True)

    def tearDown(self):
        self.mod.ASSETS = self.original_assets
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
            w = csv.DictWriter(f, fieldnames=self.mod.AUDIO_HEADER)
            w.writeheader()
            w.writerows(audio_rows)
        if card:
            (self.mod.ASSETS / "voices" / f"{card['id']}.md").write_text(card["text"], encoding="utf-8")
        return self.mod.EP(d)

    def results(self, ep):
        return {r["id"]: r["status"] for r in self.mod.checks_audio(ep)}

    def test_mock_audio_placeholder_is_skipped(self):
        ep = self.make_ep([{"seg_id": "A01", "shot_id": "S01", "speaker": "旁白",
                            "voice_id": "", "text": "你好", "file": "audio/A01.wav", "dur_s": "1.0"}])
        self.mod._write_silent_wav(ep.dir / "audio" / "A01.mock.wav")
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
        self.assertEqual(self.mod.voice_card_params(p),
                         {"tool": "voicebox", "profile_id": "p1"})
        p.write_text("无参数块", encoding="utf-8")
        self.assertIsNone(self.mod.voice_card_params(p))

    def test_probe_http(self):
        with VoiceboxStub() as base:
            self.assertTrue(self.mod.probe_http(f"{base}/health"))
            self.assertFalse(self.mod.probe_http(f"{base}/missing", 1))

    def test_probe_python_placeholder(self):
        self.assertTrue(self.mod.probe_entry({"probe": {"cmd": '{python} -c "import sys"'}}, {}))
        self.assertFalse(self.mod.probe_entry(
            {"probe": {"cmd": '{python} -c "import definitely_missing_module_xyz"'}}, {}))


class ShotsAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("sf_accept_under_test", ROOT / "studio" / "tools" / "sf.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.mod = mod

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-accept-"))
        (self.tmp / "shots" / "S01").mkdir(parents=True)
        with (self.tmp / "storyboard.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=self.mod.SB_HEADER)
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
        return self.mod.extra_shots_acceptance(self.mod.EP(self.tmp))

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
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("sf_precheck_under_test", ROOT / "studio" / "tools" / "sf.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.mod = mod

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-precheck-"))
        self.original_assets = self.mod.ASSETS
        assets = self.tmp / "assets"
        self.mod.ASSETS = assets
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
        self.mod.ASSETS = self.original_assets
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_storyboard(self, ids):
        with (self.tmp / "storyboard.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=self.mod.SB_HEADER)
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
        return self.mod.extra_shots_precheck(self.mod.EP(self.tmp))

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

    def test_missing_lock_fails(self):
        data = json.loads((self.tmp / "episode.json").read_text(encoding="utf-8"))
        data["locks"] = {}
        (self.tmp / "episode.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.result()["status"], "FAIL")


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
