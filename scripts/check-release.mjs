import { readFileSync } from "node:fs";

const pkg = JSON.parse(readFileSync("package.json", "utf8"));
const plugin = JSON.parse(readFileSync("studio/plugins/manifest.json", "utf8"));
const tag = process.env.RELEASE_TAG || "";

if (pkg.version !== plugin.version) {
  console.error(`✖ 版本不一致：package.json ${pkg.version} ≠ studio/plugins/manifest.json ${plugin.version}`);
  process.exit(1);
}
if (tag && tag !== `v${pkg.version}`) {
  console.error(`✖ tag ${tag} 与包版本 v${pkg.version} 不一致`);
  process.exit(1);
}
console.log(`✓ 版本一致：${pkg.version}${tag ? `（tag ${tag}）` : ""}`);
