---
description: 记录用户对创作方案的确认（studio-flow）
---
仅在用户明确同意后使用：把方案原样呈现给用户，得到认可后运行
`./studio/run approve <episode-dir> <brief|script|shots> --note "用户于对话中确认：<依据>"`。
`anime` 管线的镜头清单确认同样用 `shots`，时机在 `layout` 工序（构图预演与机位定稿后、开动画前）。
用户确认前不得执行；确认后内容再改动会自动失效。
