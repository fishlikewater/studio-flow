"""素材库检索、下载与来源登记。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .core import resolve_ep, today


USER_AGENT = "studio-flow/1.2 (+https://github.com/fishlikewater/studio-flow)"


def _stock_get(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _search_pexels(cap: str, query: str, count: int, key: str) -> list[dict]:
    q = urllib.parse.quote(query)
    out: list[dict] = []
    if cap == "stock-video":
        data = _stock_get(
            f"https://api.pexels.com/videos/search?query={q}&per_page={count}&orientation=portrait",
            {"Authorization": key})
        for v in data.get("videos") or []:
            files = v.get("video_files") or []
            if not files:
                continue
            f = sorted(files, key=lambda x: (x.get("height") or 0, x.get("width") or 0))[-1]
            out.append({
                "provider": "pexels", "kind": "video", "id": str(v.get("id")),
                "title": (v.get("user") or {}).get("name") or f"pexels-{v.get('id')}",
                "width": f.get("width"), "height": f.get("height"),
                "duration": v.get("duration"),
                "author": (v.get("user") or {}).get("name") or "",
                "license": "Pexels License", "license_url": "https://www.pexels.com/license/",
                "page_url": v.get("url") or "",
                "download_url": f.get("link"), "ext": ".mp4",
            })
    else:
        data = _stock_get(
            f"https://api.pexels.com/v1/search?query={q}&per_page={count}&orientation=portrait",
            {"Authorization": key})
        for p in data.get("photos") or []:
            src = p.get("src") or {}
            out.append({
                "provider": "pexels", "kind": "image", "id": str(p.get("id")),
                "title": (p.get("alt") or f"pexels-{p.get('id')}")[:60],
                "width": p.get("width"), "height": p.get("height"), "duration": None,
                "author": p.get("photographer") or "",
                "license": "Pexels License", "license_url": "https://www.pexels.com/license/",
                "page_url": p.get("url") or "",
                "download_url": src.get("original") or src.get("large2x"), "ext": ".jpg",
            })
    return out


def _search_pixabay(cap: str, query: str, count: int, key: str) -> list[dict]:
    q = urllib.parse.quote(query)
    out: list[dict] = []
    if cap == "stock-video":
        data = _stock_get(
            f"https://pixabay.com/api/videos/?key={key}&q={q}&per_page={count}&safesearch=true")
        for h in data.get("hits") or []:
            v = (h.get("videos") or {}).get("large") or (h.get("videos") or {}).get("medium") or {}
            if not v.get("url"):
                continue
            out.append({
                "provider": "pixabay", "kind": "video", "id": str(h.get("id")),
                "title": (h.get("tags") or f"pixabay-{h.get('id')}")[:60],
                "width": v.get("width"), "height": v.get("height"),
                "duration": h.get("duration"),
                "author": h.get("user") or "",
                "license": "Pixabay License", "license_url": "https://pixabay.com/service/license-summary/",
                "page_url": h.get("pageURL") or "",
                "download_url": v.get("url"), "ext": ".mp4",
            })
    else:
        data = _stock_get(
            f"https://pixabay.com/api/?key={key}&q={q}&per_page={count}&image_type=photo&safesearch=true")
        for h in data.get("hits") or []:
            out.append({
                "provider": "pixabay", "kind": "image", "id": str(h.get("id")),
                "title": (h.get("tags") or f"pixabay-{h.get('id')}")[:60],
                "width": h.get("imageWidth"), "height": h.get("imageHeight"), "duration": None,
                "author": h.get("user") or "",
                "license": "Pixabay License", "license_url": "https://pixabay.com/service/license-summary/",
                "page_url": h.get("pageURL") or "",
                "download_url": h.get("largeImageURL") or h.get("webformatURL"), "ext": ".jpg",
            })
    return out


def _search_openverse(cap: str, query: str, count: int) -> list[dict]:
    if cap != "stock-image":
        sys.exit("[FAIL] Openverse 只有图片；视频请用 --provider pexels 或 pixabay")
    q = urllib.parse.quote(query)
    data = _stock_get(
        f"https://api.openverse.org/v1/images/?q={q}&page_size={count}&license_type=commercial")
    out = []
    for r in data.get("results") or []:
        lic = " ".join(x for x in ("CC", (r.get("license") or "").upper(),
                                   r.get("license_version") or "") if x).strip()
        ext = Path(urllib.parse.urlparse(r.get("url") or "").path).suffix or ".jpg"
        out.append({
            "provider": "openverse", "kind": "image", "id": str(r.get("id")),
            "title": (r.get("title") or "")[:60],
            "width": r.get("width"), "height": r.get("height"), "duration": None,
            "author": r.get("creator") or "",
            "license": lic.strip(), "license_url": r.get("license_url") or "",
            "page_url": r.get("foreign_landing_url") or "",
            "download_url": r.get("url"), "ext": ext,
        })
    return out


STOCK_SEARCH = {"pexels": _search_pexels, "pixabay": _search_pixabay, "openverse": _search_openverse}
STOCK_KEYS = {"pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY", "openverse": None}


def default_stock_provider() -> str:
    if os.environ.get("PEXELS_API_KEY", "").strip():
        return "pexels"
    if os.environ.get("PIXABAY_API_KEY", "").strip():
        return "pixabay"
    sys.exit("[FAIL] 未配置素材库密钥：设置 PEXELS_API_KEY 或 PIXABAY_API_KEY（Openverse 无密钥，仅图片，用 --provider openverse）")


def stock_search(provider: str, cap: str, query: str, count: int) -> list[dict]:
    fn = STOCK_SEARCH.get(provider)
    if not fn:
        sys.exit(f"[FAIL] 不支持的供应商 {provider}；可选：{', '.join(STOCK_SEARCH)}"
                 "（OpenMontage 请先用它下载到 footage/）")
    env_name = STOCK_KEYS.get(provider)
    key = os.environ.get(env_name, "").strip() if env_name else ""
    if env_name and not key:
        sys.exit(f"[FAIL] 缺少 {env_name}：{provider} 检索需要密钥（只走环境变量，不写入仓库）")
    return fn(cap, query, count, key) if provider != "openverse" else fn(cap, query, count)


def _download(url: str, dest: Path) -> tuple[str, int]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as f:
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def cmd_fetch(args) -> None:
    ep = resolve_ep(args.episode)
    if args.pick:
        ep.require_active()
    cap = args.capability
    query = (args.query or "").strip()
    if not query:
        sys.exit("[FAIL] --query 必填：主体 + 场景 + 画面特征，如「老宅 门槛 特写」")
    count = max(1, min(20, int(args.max or 8)))
    provider = args.provider or default_stock_provider()
    try:
        cands = stock_search(provider, cap, query, count)
    except urllib.error.URLError as e:
        sys.exit(f"[FAIL] 检索失败（网络/密钥/配额）：{e}")
    if not cands:
        print(f"[SKIP] {provider} 未检索到「{query}」的结果")
        return

    print(f"检索 {provider}｜{'视频' if cap == 'stock-video' else '图片'}｜{query}｜{len(cands)} 条")
    for i, c in enumerate(cands, 1):
        spec = f"{c.get('width')}×{c.get('height')}"
        dur = f" {c['duration']}s" if c.get("duration") else ""
        print(f"[{i}] {spec}{dur}  {c['license']}  by {c['author'] or '?'}")
        print(f"    页面：{c['page_url']}")
        print(f"    文件：{c['download_url']}")

    if not args.pick:
        print("先给用户看清单；用户确认后执行：run fetch <ep> ... --pick 1,3")
        return

    picks = list(range(1, len(cands) + 1)) if args.pick.strip().lower() == "all" else [
        int(x) for x in re.split(r"[,，\s]+", args.pick.strip()) if x
    ]
    bad_picks = [i for i in picks if not (1 <= i <= len(cands))]
    if bad_picks:
        sys.exit(f"[FAIL] 序号越界：{bad_picks}（共 {len(cands)} 条）")

    downloaded = 0
    for i in picks:
        c = cands[i - 1]
        ext = c.get("ext") or ".mp4"
        name = f"{c['provider']}-{c['id']}{ext}"
        dest = ep.dir / "footage" / name
        if dest.exists():
            print(f"[SKIP] {name} 已存在")
            continue
        try:
            digest, size = _download(c["download_url"], dest)
        except urllib.error.URLError as e:
            print(f"[FAIL] 第 {i} 条下载失败：{e}")
            continue
        ep.data.setdefault("tool_calls", []).append({
            "at": today(), "capability": cap, "provider": c["provider"],
            "model": None, "credits": 0, "note": f"素材下载 {name}（{query}）",
        })
        downloaded += 1
        print(f"[OK] {name}  {size // 1024} KB  sha256:{digest[:12]}")
    if downloaded:
        ep.save()
    print("已下载到 footage/；素材原片不入库；分镜与剪辑引用相对路径。")
