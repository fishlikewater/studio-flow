import json
import shutil
import subprocess
import sys
import tempfile
import unittest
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


def run(args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SF), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd or ROOT),
    )


class StudioFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sf-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def install(self, host="generic", *extra):
        r = run(["install", "--target", str(self.tmp), "--host", host, *extra])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def sf(self, *args):
        installed = self.tmp / "studio" / "tools" / "sf.py"
        return run([*args], cwd=self.tmp) if not installed.is_file() else subprocess.run(
            [sys.executable, str(installed), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(self.tmp),
        )

    def project(self, eid):
        ep = f"series/测试/episodes/{eid}"
        r = self.sf("new", "--series", "测试", "--id", eid, "--title", "冒烟",
                    "--pipeline", "graphic", "--duration", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.tmp / ep / "brief.md").write_text(BRIEF_OK, encoding="utf-8")
        r = self.sf("plan", ep, "--set", "render=programmatic:remotion", "--confirm")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return ep

    def test_syntax_and_help(self):
        r = run(["--help"])
        self.assertEqual(r.returncode, 0, r.stderr)
        for cmd in ("init", "install", "approve", "output", "spend", "advance"):
            self.assertIn(cmd, r.stdout)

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


if __name__ == "__main__":
    unittest.main()
