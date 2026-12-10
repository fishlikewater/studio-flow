#!/usr/bin/env node
"use strict";

const { spawnSync } = require("node:child_process");
const path = require("node:path");

const script = path.join(__dirname, "..", "studio", "tools", "sf.py");
const args = process.argv.slice(2);

const candidates = process.env.STUDIO_FLOW_PYTHON
  ? [process.env.STUDIO_FLOW_PYTHON]
  : process.platform === "win32"
    ? ["python", "py"]
    : ["python3", "python"];

for (const bin of candidates) {
  const probe = spawnSync(
    bin,
    ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"],
    { stdio: "ignore" }
  );
  if (probe.status !== 0) continue;
  const argv = bin === "py" ? ["-3", script, ...args] : [script, ...args];
  const run = spawnSync(bin, argv, { stdio: "inherit" });
  process.exit(run.status === null ? 1 : run.status);
}

console.error("未找到 Python 3.10+。studio-flow 需要 Python；可用 STUDIO_FLOW_PYTHON 指定解释器。");
process.exit(1);
