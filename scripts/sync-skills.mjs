#!/usr/bin/env node
// 技能源在 studio/skills/，随 npm 包分发；本仓库根部的 .agents/skills/ 是
// 供自身 harness 识别的生成副本。默认同步，--check 只校验一致性（CI 用）。
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

const SRC = "studio/skills";
const DST = ".agents/skills";
const checkOnly = process.argv.includes("--check");

function walk(root, rel = "") {
  const out = [];
  let entries;
  try {
    entries = readdirSync(join(root, rel), { withFileTypes: true });
  } catch {
    return out;
  }
  for (const entry of entries) {
    const next = rel ? join(rel, entry.name) : entry.name;
    if (entry.isDirectory()) out.push(...walk(root, next));
    else if (entry.isFile()) out.push(next);
  }
  return out;
}

if (!existsSync(SRC)) {
  console.error(`✖ 找不到技能源目录 ${SRC}`);
  process.exit(1);
}

const srcFiles = walk(SRC).sort();
const dstFiles = walk(DST).sort();
const missing = srcFiles.filter((f) => !dstFiles.includes(f));
const extra = dstFiles.filter((f) => !srcFiles.includes(f));
const changed = srcFiles.filter(
  (f) => dstFiles.includes(f) && !readFileSync(join(SRC, f)).equals(readFileSync(join(DST, f)))
);

if (checkOnly) {
  if (!existsSync(DST)) {
    console.log(`✓ ${DST} 未生成，跳过一致性校验（需要时运行 npm run sync:skills）`);
    process.exit(0);
  }
  const problems = [];
  if (missing.length) problems.push(`缺少：${missing.join(", ")}`);
  if (extra.length) problems.push(`多余：${extra.join(", ")}`);
  if (changed.length) problems.push(`内容不一致：${changed.join(", ")}`);
  if (problems.length) {
    for (const p of problems) console.error(`✖ ${p}`);
    console.error(`✖ ${DST} 与 ${SRC} 不一致；运行 npm run sync:skills 同步`);
    process.exit(1);
  }
  console.log(`✓ 技能副本一致：${SRC} → ${DST}（${srcFiles.length} 个文件）`);
  process.exit(0);
}

for (const f of extra) rmSync(join(DST, f), { force: true });
for (const f of [...missing, ...changed]) {
  mkdirSync(dirname(join(DST, f)), { recursive: true });
  writeFileSync(join(DST, f), readFileSync(join(SRC, f)));
}

const total = missing.length + changed.length + extra.length;
if (total === 0) console.log(`✓ ${DST} 已是最新（${srcFiles.length} 个文件）`);
else
  console.log(
    `✓ 同步 ${DST}：新增 ${missing.length}、更新 ${changed.length}、删除 ${extra.length}（共 ${srcFiles.length} 个文件）`
  );
