import { execSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";

const raw = execSync("npm pack --dry-run --json", {
  encoding: "utf8",
  maxBuffer: 64 * 1024 * 1024,
});
const [info] = JSON.parse(raw);
const files = new Set(info.files.map((f) => f.path.replace(/\\/g, "/")));

const must = [
  "bin/studio-flow.js",
  "studio/tools/sf.py",
  ...readdirSync("studio/tools/studio_flow")
    .filter((name) => name.endsWith(".py"))
    .map((name) => `studio/tools/studio_flow/${name}`),
  "studio/plugins/hosts.json",
  "studio/plugins/manifest.json",
  "studio/plugins/commands/studio-next.md",
  "studio/spec/motion-spec.md",
  "studio/spec/shot-language-spec.md",
  "studio/render-kit/src/MotionCamera.tsx",
  "studio/skills/studio-flow/SKILL.md",
  "studio/skills/studio-planning/SKILL.md",
  "AGENTS.md",
  "studio-flow",
  "sf",
];

const missing = must.filter((f) => !files.has(f));
const forbidden = [...files].filter(
  (f) =>
    /^render\//.test(f) ||
    /^series\//.test(f) ||
    /^archive\//.test(f) ||
    /node_modules\//.test(f) ||
    /__pycache__/.test(f) ||
    /\.pyc$/.test(f) ||
    /^\.github\//.test(f) ||
    /^tests\//.test(f) ||
    /^\.studio-flow\//.test(f) ||
    /^\.agents\//.test(f) ||
    /\.tgz$/.test(f)
);

const pkg = JSON.parse(readFileSync("package.json", "utf8"));
const plugin = JSON.parse(readFileSync("studio/plugins/manifest.json", "utf8"));

const problems = [];
if (missing.length) problems.push(`缺少必需文件：${missing.join(", ")}`);
if (forbidden.length) problems.push(`包含不应发布的文件：${forbidden.slice(0, 10).join(", ")}`);
if (pkg.version !== plugin.version) {
  problems.push(`版本不一致：package.json ${pkg.version} ≠ studio/plugins/manifest.json ${plugin.version}`);
}

if (problems.length) {
  for (const p of problems) console.error(`✖ ${p}`);
  process.exit(1);
}
console.log(`✓ npm pack 检查通过：${files.size} 个文件，版本 ${pkg.version}`);
