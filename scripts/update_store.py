#!/usr/bin/env python3
"""Generator katalog BC Store.

Mengambil rilis terbaru dari GitHub Releases untuk aplikasi yang terdaftar di apps.json
(mendukung paket Android .apk maupun aplikasi Windows terkurasi seperti .exe / .msi),
plus menemukan otomatis repo publik lain milik 'ropick' yang menerbitkan rilis .apk.
Menghasilkan:
  - data/catalog.json (data katalog terstruktur)
  - index.html (halaman statis siap tayang di GitHub Pages)

Hanya memakai Python standard library (tanpa pip install).
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"
WIB = timezone(timedelta(hours=7), "WIB")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""

MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
MONTHS_LONG = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


def api_json(path_or_url: str, timeout: int = 20):
    url = path_or_url if path_or_url.startswith("http") else f"{API}{path_or_url}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "bc-store-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_text(url: str, timeout: int = 20) -> str:
    headers = {"User-Agent": "bc-store-updater"}
    if TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {TOKEN}"
        headers["Accept"] = "application/vnd.github.raw+json"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(65536).decode("utf-8", errors="replace")


def parse_iso(value: str) -> datetime:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00")).astimezone(WIB)
    except ValueError:
        return datetime.now(WIB)


def format_size(size_bytes: int) -> str:
    if not size_bytes or size_bytes <= 0:
        return "-"
    if size_bytes >= 1_000_000_000:
        val = f"{size_bytes / 1_000_000_000:.2f}".rstrip("0").rstrip(".")
        return val.replace(".", ",") + " GB"
    val = f"{size_bytes / 1_000_000:.1f}".rstrip("0").rstrip(".")
    return val.replace(".", ",") + " MB"


def format_date_short(dt: datetime) -> str:
    return f"{dt.day} {MONTHS_SHORT[dt.month - 1]} {dt.year}"


def format_date_long(dt: datetime) -> str:
    return f"{dt.day} {MONTHS_LONG[dt.month - 1]} {dt.year}"


def format_datetime_wib(dt: datetime) -> str:
    return f"{dt.day} {MONTHS_LONG[dt.month - 1]} {dt.year}, {dt.hour:02d}.{dt.minute:02d} WIB"


def svg_icon(name: str, cls: str = "icon") -> str:
    return (
        f'<svg class="{html.escape(cls, quote=True)}" aria-hidden="true" focusable="false">'
        f'<use href="#i-{html.escape(name, quote=True)}"></use></svg>'
    )


# ---------------------------------------------------------------------------
# Konversi Markdown catatan rilis (subset aman) -> HTML
# ---------------------------------------------------------------------------

def md_inline(text: str) -> str:
    """Escape HTML lalu terapkan format inline dasar dengan aman."""
    tokens: list[str] = []

    def stash(snippet: str) -> str:
        tokens.append(snippet)
        return f"\x00{len(tokens) - 1}\x00"

    escaped = html.escape(text, quote=False)

    # Kode inline `...`
    def repl_code(m: re.Match) -> str:
        return stash(f"<code>{m.group(1)}</code>")

    escaped = re.sub(r"`([^`]+)`", repl_code, escaped)

    # Tautan markdown [label](https://...)
    def repl_link(m: re.Match) -> str:
        label, url = m.group(1).strip(), m.group(2).strip()
        if not (url.startswith("https://") or url.startswith("http://")):
            return m.group(0)
        safe_url = html.escape(url, quote=True)
        return stash(f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{label}</a>')

    escaped = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", repl_link, escaped)

    # URL telanjang
    def repl_bare(m: re.Match) -> str:
        url = m.group(0).rstrip(".,;")
        trail = m.group(0)[len(url):]
        return stash(f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(url)}</a>') + trail

    escaped = re.sub(r"https?://[^\s<\x00]+", repl_bare, escaped)

    # Bold dan italic
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"<em>\1</em>", escaped)

    def restore(m: re.Match) -> str:
        return tokens[int(m.group(1))]

    return re.sub(r"\x00(\d+)\x00", restore, escaped)


def md_to_html(md: str) -> str:
    lines = (md or "").replace("\r\n", "\n").split("\n")
    out: list[str] = []
    list_type: str | None = None
    para: list[str] = []

    def close_para() -> None:
        nonlocal para
        if para:
            joined = " ".join(md_inline(p) for p in para)
            out.append(f"<p>{joined}</p>")
            para = []

    def close_list() -> None:
        nonlocal list_type
        if list_type:
            out.append(f"</{list_type}>")
            list_type = None

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            close_para()
            close_list()
            continue
        # Lewati baris gambar markdown murni agar tidak menampilkan URL mentah panjang
        if re.fullmatch(r"!\[[^\]]*\]\([^)]+\)", stripped):
            continue
        h = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if h:
            close_para()
            close_list()
            out.append(f'<h4 class="rn-heading">{md_inline(h.group(2))}</h4>')
            continue
        ul = re.match(r"^[-*•]\s+(.*)$", stripped)
        if ul:
            close_para()
            if list_type != "ul":
                close_list()
                out.append('<ul class="rn-list">')
                list_type = "ul"
            out.append(f"<li>{md_inline(ul.group(1))}</li>")
            continue
        ol = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if ol:
            close_para()
            if list_type != "ol":
                close_list()
                out.append('<ol class="rn-list">')
                list_type = "ol"
            out.append(f"<li>{md_inline(ol.group(1))}</li>")
            continue
        close_list()
        para.append(stripped)

    close_para()
    close_list()
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Pengambilan rilis GitHub
# ---------------------------------------------------------------------------

def app_asset_extensions(app_cfg: dict | None) -> tuple[str, ...]:
    exts = (app_cfg or {}).get("assetExtensions")
    if exts:
        norm = []
        for e in exts:
            e_l = str(e).strip().lower()
            if e_l:
                norm.append(e_l if e_l.startswith(".") else "." + e_l)
        if norm:
            return tuple(norm)
    return (".apk",)


def pick_package_asset(rel: dict, app_cfg: dict) -> dict | None:
    exts = app_asset_extensions(app_cfg)
    assets = [
        a for a in rel.get("assets", [])
        if a.get("name", "").lower().endswith(exts) and a.get("state", "uploaded") != "starter"
    ]
    if not assets:
        return None
    non_debug = [a for a in assets if "debug" not in a["name"].lower()]
    pool = non_debug or assets

    pattern = app_cfg.get("assetContains") or app_cfg.get("apkContains")
    if pattern:
        matched = [a for a in pool if pattern.lower() in a["name"].lower()]
        if matched:
            pool = matched

    app_key = (app_cfg.get("id") or "").lower()
    key_variants = {k for k in (app_key, app_key.replace("-", "")) if k}
    if key_variants:
        named = [
            a for a in pool
            if any(k in a["name"].lower().replace("_", "").replace("-", "") for k in key_variants)
        ]
        if named:
            pool = named

    pool.sort(
        key=lambda a: (
            0 if any(k in a["name"].lower() for k in ("release", "setup", "installer")) else 1,
            len(a["name"]),
        )
    )
    return pool[0]


def pick_apk_asset(rel: dict, app_cfg: dict) -> dict | None:
    return pick_package_asset(rel, app_cfg)


def fetch_sha256(rel: dict, apk_asset: dict, body: str) -> str:
    apk_name = apk_asset["name"]
    assets = rel.get("assets", [])
    sha_candidates = [
        a for a in assets
        if a["name"].lower() in (
            f"{apk_name}.sha256".lower(),
            f"{apk_name}.sha256.txt".lower(),
            "sha256sums.txt",
            "sha256sums",
        )
    ]
    sha_candidates.sort(key=lambda a: 0 if a["name"] == f"{apk_name}.sha256" else 1)
    for asset in sha_candidates[:2]:
        try:
            txt = fetch_text(asset["browser_download_url"])
            m = re.search(r"\b([0-9a-fA-F]{64})\b", txt)
            if m:
                return m.group(1).lower()
        except Exception as exc:
            print(f"  [warn] gagal membaca {asset['name']}: {exc}")

    for line in (body or "").splitlines():
        if "sha" in line.lower():
            m = re.search(r"\b([0-9a-fA-F]{64})\b", line)
            if m:
                return m.group(1).lower()
    m = re.search(r"\b([0-9a-fA-F]{64})\b", body or "")
    if m:
        return m.group(1).lower()
    return ""


def find_latest_release_with_pkg(repo: str, app_cfg: dict | None = None) -> dict | None:
    """Ambil rilis non-draft terbaru yang punya lampiran paket sesuai app_cfg (default .apk)."""
    app_cfg = app_cfg or {}
    exts = app_asset_extensions(app_cfg)
    try:
        rel = api_json(f"/repos/{repo}/releases/latest")
        if not rel.get("draft") and pick_package_asset(rel, app_cfg):
            return rel
    except urllib.error.HTTPError as exc:
        if exc.code not in (404, 403):
            raise
        # 404 umum jika tidak ada rilis atau hanya prerelease; cek daftar rilis untuk kurasi.
    releases = api_json(f"/repos/{repo}/releases?per_page=20")
    for rel in releases:
        if rel.get("draft"):
            continue
        if any(a.get("name", "").lower().endswith(exts) for a in rel.get("assets", [])):
            return rel
    return None


def find_latest_release_with_apk(repo: str) -> dict | None:
    return find_latest_release_with_pkg(repo, {"assetExtensions": [".apk"]})


def build_release_fields(rel: dict, repo: str, app_cfg: dict, releases_page: str) -> dict | None:
    apk = pick_package_asset(rel, app_cfg)
    if not apk:
        return None
    body = rel.get("body") or ""
    sha = fetch_sha256(rel, apk, body)
    file_ext = os.path.splitext(apk["name"])[1].lstrip(".").lower()
    published = parse_iso(rel.get("published_at") or rel.get("created_at") or "")
    tag = rel.get("tag_name") or ""
    version = re.sub(r"^[vV]", "", tag) or tag
    size_bytes = int(apk.get("size") or 0)

    # Cari lampiran gambar pada rilis (berguna untuk auto-discovery).
    image_assets = []
    icon_url = ""
    for a in rel.get("assets", []):
        name_l = a.get("name", "").lower()
        if name_l.endswith((".png", ".jpg", ".jpeg", ".webp")):
            if any(k in name_l for k in ("icon", "logo")) and not icon_url:
                icon_url = a["browser_download_url"]
            elif not any(k in name_l for k in ("icon", "logo")):
                image_assets.append({"src": a["browser_download_url"], "alt": f"Pratinjau dari {name_l}"})

    release_page_url = rel.get("html_url") or f"{releases_page}/tag/{tag}"
    return {
        "version": version,
        "tag": tag,
        "apkName": apk["name"],
        "apkUrl": apk["browser_download_url"],
        "apkSizeBytes": size_bytes,
        "fileName": apk["name"],
        "fileUrl": apk["browser_download_url"],
        "fileSizeBytes": size_bytes,
        "fileExt": file_ext,
        "sizeFormatted": format_size(size_bytes),
        "sha256": sha,
        "publishedIso": rel.get("published_at") or rel.get("created_at") or "",
        "publishedTs": int(published.timestamp()),
        "dateShort": format_date_short(published),
        "dateLong": format_date_long(published),
        "releaseNotesHtml": md_to_html(body),
        "releaseNotesRaw": body,
        "releasePageUrl": release_page_url,
        "releaseRepo": repo,
        "discoveredIcon": icon_url,
        "discoveredImages": image_assets[:6],
    }


def enrich_app(cfg: dict, rel_fields: dict) -> dict:
    merged = dict(cfg)
    merged.update(rel_fields)
    if not merged.get("icon"):
        merged["icon"] = rel_fields.get("discoveredIcon") or "assets/brand/bc-store-logo.png"
    if not merged.get("screenshots") and rel_fields.get("discoveredImages"):
        merged["screenshots"] = rel_fields["discoveredImages"]
    merged["screenshots"] = merged.get("screenshots") or []
    merged["features"] = merged.get("features") or []
    merged["description"] = merged.get("description") or []
    merged["donation"] = merged.get("donation") or {"type": "qris"}
    merged["minAndroid"] = merged.get("minAndroid") or "7.0 (API 24)"
    merged["minAndroidShort"] = merged.get("minAndroidShort") or "Android 7.0+"
    merged["devices"] = merged.get("devices") or ("PC / Laptop Windows (64-bit)" if (merged.get("fileExt") or "apk").lower() in ("exe", "msi") else "HP Android & Android TV")
    merged["accent"] = merged.get("accent") or "#3B82F6"
    merged["packageName"] = merged.get("packageName") or ""
    merged["updateNote"] = merged.get("updateNote") or ""

    # Informasi platform & label unduhan (Android default; Windows untuk paket EXE/MSI terkurasi)
    file_ext = (merged.get("fileExt") or ("exe" if merged.get("platform") == "windows" else "apk")).lower()
    platform = merged.get("platform") or ("windows" if file_ext in ("exe", "msi", "msix", "appx") else "android")
    is_win = platform != "android"
    merged["platform"] = platform
    merged["fileExt"] = file_ext
    merged["fileExtLabel"] = file_ext.upper()
    merged["downloadLabel"] = merged.get("downloadLabel") or (f"Download {file_ext.upper()}" if is_win else "Download APK")
    merged["osName"] = merged.get("osName") or ("Windows" if is_win else "Android")
    merged["osShort"] = merged.get("osShort") or ("Windows 10/11 64-bit" if is_win else merged["minAndroidShort"])
    merged["osMin"] = merged.get("osMin") or ("Windows 10 / 11 (64-bit)" if is_win else merged["minAndroid"])
    merged["osVerShort"] = re.sub(r"^" + re.escape(merged["osName"]) + r"\s*", "", merged["osShort"], flags=re.IGNORECASE) or merged["osShort"]
    merged["osRowLabel"] = "Sistem Operasi" if is_win else "Minimum Android"
    merged["searchPlatformKw"] = "windows pc laptop komputer exe installer desktop" if is_win else "android apk hp handphone stb tv android tv"
    return merged


def humanize_name(repo_name: str) -> str:
    base = re.sub(r"[-_]releases?$", "", repo_name, flags=re.IGNORECASE)
    words = re.split(r"[-_\s]+", base)
    pretty = []
    for w in words:
        if not w:
            continue
        if w.isupper() and len(w) <= 5:
            pretty.append(w)
        else:
            pretty.append(w[:1].upper() + w[1:])
    return " ".join(pretty) or repo_name


def discover_new_apps(owner: str, curated: list[dict], known_repos: set[str], ignore: set[str]) -> list[dict]:
    repos = []
    page = 1
    while True:
        batch = api_json(f"/users/{owner}/repos?type=public&per_page=100&page={page}")
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    candidates = [
        r for r in repos
        if not r.get("fork")
        and r["full_name"] not in ignore
        and r["full_name"] not in known_repos
    ]
    print(f"Auto-discovery: memeriksa {len(candidates)} repo publik lain milik {owner}...")

    found: list[dict] = []
    existing_ids = {c["id"] for c in curated}

    def check_repo(r: dict):
        repo_name = r["full_name"]
        try:
            rel = api_json(f"/repos/{repo_name}/releases/latest")
            if rel.get("draft"):
                return None
            fields = build_release_fields(
                rel, repo_name, {"id": re.sub(r"[^a-z0-9]+", "-", r["name"].lower()).strip("-")},
                f"https://github.com/{repo_name}/releases",
            )
            if not fields:
                return None
            return (r, fields)
        except Exception as exc:
            print(f"  [info] lewati {repo_name}: {exc}")
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(check_repo, candidates))

    for item in results:
        if not item:
            continue
        r, fields = item
        base_id = re.sub(r"[^a-z0-9]+", "-", r["name"].lower()).strip("-") or "app"
        app_id = base_id
        idx = 2
        while app_id in existing_ids:
            app_id = f"{base_id}-{idx}"
            idx += 1
        existing_ids.add(app_id)

        display_name = humanize_name(r["name"])
        short_desc = (r.get("description") or "").strip()
        if not short_desc:
            for ln in (fields["releaseNotesRaw"] or "").splitlines():
                ln = ln.strip().lstrip("-#* ").strip()
                if len(ln) > 20:
                    short_desc = ln[:220]
                    break
        if not short_desc:
            short_desc = f"Aplikasi Android resmi {display_name} dari Ropick. Unduh APK versi terbaru secara langsung dan gratis."

        cfg = {
            "id": app_id,
            "name": display_name,
            "tagline": short_desc[:95],
            "category": "Lainnya",
            "accent": "#8B5CF6",
            "releaseRepos": [r["full_name"]],
            "releasesPage": f"https://github.com/{r['full_name']}/releases",
            "icon": fields.get("discoveredIcon") or "assets/brand/bc-store-logo.png",
            "screenshots": fields.get("discoveredImages") or [],
            "packageName": "",
            "minAndroid": "7.0 (API 24)",
            "minAndroidShort": "Android 7.0+",
            "devices": "HP Android & Android TV",
            "shortDesc": short_desc,
            "description": [short_desc],
            "features": [],
            "donation": {"type": "qris"},
            "updateNote": "Aplikasi ini ditambahkan otomatis dari GitHub Releases publik ropick. Lihat catatan rilis di bawah untuk detail pemasangan dan pembaruan.",
            "autoDiscovered": True,
        }
        print(f"  [baru] ditemukan aplikasi otomatis: {display_name} ({fields['version']}) dari {r['full_name']}")
        found.append(enrich_app(cfg, fields))

    return found


# ---------------------------------------------------------------------------
# Render HTML komponen
# ---------------------------------------------------------------------------

def e(text, quote: bool = True) -> str:
    return html.escape(str(text or ""), quote=quote)


def render_chips(categories: list[str], apps: list[dict]) -> str:
    chips = [
        f'<button type="button" class="chip is-active" data-filter="all" aria-pressed="true">'
        f'<span>Semua</span><span class="chip-count">{len(apps)}</span></button>'
    ]
    for cat in categories:
        count = sum(1 for a in apps if a["category"] == cat)
        if count:
            chips.append(
                f'<button type="button" class="chip" data-filter="{e(cat)}" aria-pressed="false">'
                f'<span>{e(cat)}</span><span class="chip-count">{count}</span></button>'
            )
    return "\n".join(chips)


def search_blob(app: dict) -> str:
    shots_alt = " ".join(s.get("alt", "") for s in (app.get("screenshots") or []))
    don_type = (app.get("donation") or {}).get("type", "")
    don_kw = "qris donasi pembayaran" if don_type == "qris" else ("sociabuzz donasi qris pembayaran" if don_type == "sociabuzz" else "")
    # Sengaja tidak mengindeks isi mentah catatan rilis agar promosi silang ke aplikasi lain
    # tidak membuat hasil pencarian fitur menjadi tidak relevan.
    parts = [
        app["name"], app["tagline"], app["category"], app["shortDesc"],
        " ".join(app.get("features") or []), " ".join(app.get("description") or []),
        app.get("packageName", ""), shots_alt, don_kw,
        app.get("searchPlatformKw", ""), app.get("osShort", ""), app.get("osMin", ""),
    ]
    return re.sub(r"\s+", " ", " ".join(parts)).strip().lower()


def render_card(app: dict) -> str:
    app_id = e(app["id"])
    accent = e(app.get("accent") or "#3B82F6")
    shots = app.get("screenshots") or []
    if shots:
        first = shots[0]
        preview_inner = f'<img src="{e(first["src"])}" alt="{e(first["alt"] or "Pratinjau " + app["name"])}" loading="lazy" decoding="async" width="1280" height="720">'
        count_badge = (
            f'<span class="preview-count">{svg_icon("image")}{len(shots)} foto</span>'
            if len(shots) > 1 else ""
        )
    else:
        preview_inner = (
            f'<div class="app-preview-placeholder">'
            f'<img src="{e(app["icon"])}" alt="Ikon {e(app["name"])}" loading="lazy" width="112" height="112">'
            f"</div>"
        )
        count_badge = ""

    version_label = f"v{e(app['version'])}"
    meta_size = e(app["sizeFormatted"])
    os_label = e(app.get("osName") or "Android")
    title_full = f"{e(app['name'])} ({os_label})"
    return f"""
<article class="app-card" data-app-id="{app_id}" data-category="{e(app['category'])}" data-updated-ts="{app['publishedTs']}" data-name="{e(app['name'].lower())}" data-search="{e(search_blob(app))}" style="--app-accent:{accent}">
  <div class="app-card-head">
    <a href="#app-{app_id}" class="app-icon-wrap" aria-label="Detail {title_full}">
      <img class="app-icon" src="{e(app['icon'])}" alt="Ikon {title_full}" width="80" height="80" loading="lazy" decoding="async">
    </a>
    <div class="app-card-titles">
      <h3 class="app-card-name"><a href="#app-{app_id}">{e(app['name'])} <span class="title-os">({os_label})</span></a></h3>
      <div class="app-badges">
        <span class="badge badge-version">{version_label}</span>
        <span class="badge badge-category">{e(app['category'])}</span>
      </div>
    </div>
  </div>
  <a href="#app-{app_id}" class="app-preview" aria-label="Lihat pratinjau {e(app['name'])}">
    {preview_inner}
    {count_badge}
  </a>
  <div class="app-meta-strip">
    <span>{meta_size}</span>
    <span class="meta-sep" aria-hidden="true">&middot;</span>
    <span>{e(app.get('osShort') or app['minAndroidShort'])}</span>
    <span class="meta-sep" aria-hidden="true">&middot;</span>
    <span>{e(app['dateShort'])}</span>
  </div>
  <div class="app-card-actions">
    {(
      f'<a class="btn btn-download" href="{e(app["apkUrl"])}" rel="noopener" title="Unduh {e(app["apkName"])} ({meta_size})">{svg_icon("download")}<span>{e(app.get("downloadLabel") or "Download APK")}</span></a>'
      if app.get("apkUrl") else
      f'<span class="btn btn-download is-disabled" aria-disabled="true">{svg_icon("download")}<span>Segera hadir</span></span>'
    )}
    <a class="btn btn-secondary" href="#app-{app_id}">Detail</a>
  </div>
</article>"""


def render_donation_buttons(app: dict, large: bool = False) -> str:
    don = app.get("donation") or {"type": "qris"}
    size_cls = " btn-lg" if large else ""
    if don.get("type") == "sociabuzz":
        url = e(don.get("url") or "https://sociabuzz.com/rofiqrpk")
        return (
            f'<a class="btn btn-donate{size_cls}" href="{url}" target="_blank" rel="noopener noreferrer">'
            f'{svg_icon("heart")}<span>Donasi via Sociabuzz</span>{svg_icon("external", "icon icon-xs")}</a>'
            f'<button type="button" class="btn btn-outline{size_cls}" data-open-qris="1">{svg_icon("qr")}<span>Donasi via QRIS</span></button>'
        )
    return (
        f'<button type="button" class="btn btn-donate{size_cls}" data-open-qris="1">'
        f'{svg_icon("heart")}<span>Donasi via QRIS</span></button>'
    )


def render_detail(app: dict) -> str:
    app_id = e(app["id"])
    accent = e(app.get("accent") or "#3B82F6")
    name_e = e(app["name"])
    shots = app.get("screenshots") or []

    gallery_html = ""
    if shots:
        items = []
        for idx, s in enumerate(shots):
            src = e(s["src"])
            alt = e(s.get("alt") or f"Pratinjau {app['name']} {idx + 1}")
            items.append(
                f'<button type="button" class="shot-item" data-lightbox-src="{src}" data-lightbox-alt="{alt}" '
                f'data-lightbox-index="{idx}" aria-label="Perbesar gambar {alt}">'
                f'<img src="{src}" alt="{alt}" loading="lazy" decoding="async" width="1280" height="720"></button>'
            )
        nav = ""
        if len(shots) > 1:
            nav = (
                f'<div class="gallery-nav">'
                f'<button type="button" class="icon-btn" data-gallery-prev aria-label="Pratinjau sebelumnya">{svg_icon("chevron-left")}</button>'
                f'<button type="button" class="icon-btn" data-gallery-next aria-label="Pratinjau berikutnya">{svg_icon("chevron-right")}</button>'
                f"</div>"
            )
        gallery_html = f"""
      <div class="gallery" data-gallery>
        <div class="gallery-header">
          <h3 class="block-title">Pratinjau Layar <span class="muted-text">({len(shots)} gambar &mdash; klik untuk memperbesar)</span></h3>
          {nav}
        </div>
        <div class="gallery-track" data-gallery-track>
          {"".join(items)}
        </div>
      </div>"""

    paras = app.get("description") or [app["shortDesc"]]
    desc_html = "\n".join(f"<p>{e(p)}</p>" for p in paras if p)
    feat_html = ""
    if app.get("features"):
        lis = "\n".join(
            f'<li>{svg_icon("check", "icon feat-icon")}<span>{e(feat)}</span></li>'
            for feat in app["features"]
        )
        feat_html = f'<ul class="feature-list">{lis}</ul>'

    rn_html = app.get("releaseNotesHtml") or (
        f"<p>Versi {e(app['version'])} telah dirilis pada {e(app['dateLong'])}. "
        f"Silakan unduh paket resmi terbaru melalui tombol Download di atas.</p>"
    )

    sha = app.get("sha256") or ""
    sha_row = (
        f"""<div class="sha-box">
              <div class="sha-label">{svg_icon('shield')}<span>Checksum SHA-256 (verifikasi file {e(app.get('fileExtLabel') or 'APK')})</span></div>
              <code class="sha-code">{e(sha)}</code>
              <button type="button" class="btn btn-outline btn-sm" data-copy="{e(sha)}">{svg_icon('copy')}<span>Salin SHA-256</span></button>
            </div>"""
        if sha
        else ""
    )

    pkg_row = (
        f'<div class="info-row"><dt>Nama paket</dt><dd><code class="pkg-code">{e(app["packageName"])}</code></dd></div>'
        if app.get("packageName") else ""
    )
    update_note_html = (
        f'<div class="update-note">{svg_icon("info")}<div><strong>Info pembaruan:</strong> {e(app["updateNote"])}</div></div>'
        if app.get("updateNote") else ""
    )
    size_bytes = int(app.get('apkSizeBytes') or app.get('sizeBytes') or 0)
    size_title = f"{size_bytes:,}".replace(",", ".") + " byte" if size_bytes else "-"

    return f"""
    <section class="app-detail" id="app-{app_id}" data-app-id="{app_id}" data-category="{e(app['category'])}" data-search="{e(search_blob(app))}" style="--app-accent:{accent}" aria-labelledby="title-{app_id}">
      <div class="detail-hero">
        <img class="detail-icon" src="{e(app['icon'])}" alt="Ikon {name_e}" width="112" height="112" loading="lazy" decoding="async">
        <div class="detail-hero-main">
          <div class="detail-title-row">
            <h2 id="title-{app_id}">{name_e} <span class="title-os">({e(app.get('osName') or 'Android')})</span></h2>
            <span class="official-badge">{svg_icon('shield')}Rilis resmi Ropick</span>
          </div>
          <p class="detail-tagline">{e(app['tagline'])}</p>
          <div class="detail-quick-meta">
            <span><strong>Versi</strong> {e(app['version'])}</span>
            <span class="meta-sep">&bull;</span>
            <span><strong>Ukuran</strong> {e(app['sizeFormatted'])}</span>
            <span class="meta-sep">&bull;</span>
            <span><strong>{e(app.get('osName') or 'Android')}</strong> {e(app.get('osVerShort') or app['minAndroidShort'])}</span>
            <span class="meta-sep">&bull;</span>
            <span><strong>Diperbarui</strong> {e(app['dateShort'])}</span>
          </div>
          <div class="detail-actions">
            {(
              f'<a class="btn btn-download btn-lg" href="{e(app["apkUrl"])}" rel="noopener" title="Unduh {e(app["apkName"])}">{svg_icon("download")}<span>{e(app.get("downloadLabel") or "Download APK")}</span><span class="btn-size">{e(app["sizeFormatted"])}</span></a>'
              if app.get("apkUrl") else
              f'<span class="btn btn-download btn-lg is-disabled" aria-disabled="true">{svg_icon("download")}<span>Segera hadir</span></span>'
            )}
            {render_donation_buttons(app, large=True)}
          </div>
          <p class="file-caption">{(f"File: <code>{e(app['apkName'])}</code> &middot; Tag {e(app['tag'])} &middot; Gratis tanpa biaya") if app.get('apkUrl') else "Rilis publik sedang disiapkan. Pantau halaman rilis untuk pembaruan."}</p>
        </div>
      </div>
      {gallery_html}
      <div class="detail-grid">
        <div class="detail-main-col">
          <section class="about-block" aria-label="Tentang {name_e}">
            <h3 class="block-title">Tentang aplikasi ini</h3>
            <div class="about-text">{desc_html}</div>
            {feat_html}
          </section>
          <section class="whatsnew-block" aria-label="Catatan rilis {name_e}">
            <div class="whatsnew-head">
              <h3 class="block-title">Yang baru di versi {e(app['version'])}</h3>
              <span class="rn-date">{e(app['dateLong'])}</span>
            </div>
            <div class="release-notes">{rn_html}</div>
            <a class="release-link" href="{e(app['releasePageUrl'])}" target="_blank" rel="noopener noreferrer">
              Lihat rilis ini di GitHub{svg_icon('external', 'icon icon-xs')}
            </a>
          </section>
        </div>
        <aside class="detail-side-col">
          <div class="info-card">
            <h3 class="block-title">Informasi aplikasi</h3>
            <dl class="info-list">
              <div class="info-row"><dt>Versi</dt><dd>{e(app['version'])}</dd></div>
              <div class="info-row"><dt>Ukuran file</dt><dd title="{size_title}">{e(app['sizeFormatted'])}</dd></div>
              <div class="info-row"><dt>Terakhir diperbarui</dt><dd>{e(app['dateLong'])}</dd></div>
              <div class="info-row"><dt>{e(app.get('osRowLabel') or 'Minimum Android')}</dt><dd>{e(app.get('osMin') or app['minAndroid'])}</dd></div>
              {pkg_row}
              <div class="info-row"><dt>Kategori</dt><dd>{e(app['category'])}</dd></div>
              <div class="info-row"><dt>Perangkat</dt><dd>{e(app['devices'])}</dd></div>
              <div class="info-row"><dt>Harga</dt><dd>Gratis (Gratis / Open Donasi)</dd></div>
            </dl>
            {sha_row}
            <a class="all-versions-link" href="{e(app['releasesPage'])}" target="_blank" rel="noopener noreferrer">
              Lihat semua versi di GitHub Releases{svg_icon('external', 'icon icon-xs')}
            </a>
          </div>
          {update_note_html}
          <div class="support-card">
            <h4>{svg_icon('heart')} Dukung Pengembang</h4>
            <p>Semua aplikasi di BC Store gratis. Donasi kecil darimu membantu biaya server &amp; pengembangan rilis berikutnya.</p>
            <div class="support-actions">
              {render_donation_buttons(app)}
            </div>
            <p class="support-hint">QRIS menerima GoPay, DANA, OVO, ShopeePay, dan M-Banking.</p>
          </div>
        </aside>
      </div>
    </section>"""


def main() -> int:
    cfg = json.loads((ROOT / "apps.json").read_text(encoding="utf-8"))
    store = cfg.get("store") or {}
    store_name = store.get("name", "BC Store")
    owner = store.get("owner", "ropick")
    store_url = store.get("url", "https://ropick.github.io/")

    catalog_path = ROOT / "data" / "catalog.json"
    prev_apps: dict[str, dict] = {}
    if catalog_path.exists():
        try:
            prev = json.loads(catalog_path.read_text(encoding="utf-8"))
            prev_apps = {a["id"]: a for a in prev.get("apps", [])}
        except Exception as exc:
            print(f"[warn] data/catalog.json lama tidak terbaca: {exc}")

    final_apps: list[dict] = []
    known_repos: set[str] = set()

    for app_cfg in cfg.get("apps", []):
        app_id = app_cfg["id"]
        chosen_repo = None
        chosen_rel = None
        errors = []
        for repo in app_cfg.get("releaseRepos", []):
            known_repos.add(repo)
            try:
                rel = find_latest_release_with_pkg(repo, app_cfg)
                if rel:
                    fields = build_release_fields(rel, repo, app_cfg, app_cfg.get("releasesPage") or f"https://github.com/{repo}/releases")
                    if fields:
                        chosen_repo = repo
                        chosen_rel = fields
                        break
                print(f"[warn] {app_id}: tidak ada rilis dengan paket yang cocok di {repo}")
            except Exception as exc:
                errors.append(f"{repo}: {exc}")
                print(f"[warn] gagal mengambil rilis {repo} untuk {app_id}: {exc}")

        if chosen_rel:
            app = enrich_app(app_cfg, chosen_rel)
            print(f"[ok] {app['name']} -> v{app['version']} ({app['sizeFormatted']}) dari {chosen_repo}, sha256={'ada' if app['sha256'] else 'KOSONG'}")
            final_apps.append(app)
        elif app_id in prev_apps:
            print(f"[warn] memakai cache rilis sebelumnya untuk {app_id} karena GitHub API tidak merespons.")
            cached = dict(prev_apps[app_id])
            # Perbarui teks kurasi terbaru dari apps.json, pertahankan field rilis lama.
            for key, val in app_cfg.items():
                cached[key] = val
            final_apps.append(enrich_app(cached, {}))
        else:
            print(f"[warn] aplikasi {app_id} belum punya rilis; ditampilkan sebagai Segera hadir.")
            placeholder = {
                "version": "Segera hadir",
                "tag": "-",
                "apkName": "-",
                "apkUrl": "",
                "releasePageUrl": app_cfg.get("releasesPage") or (f"https://github.com/{app_cfg.get('releaseRepos', [''])[0]}/releases" if app_cfg.get('releaseRepos') else "#"),
                "sizeBytes": 0,
                "sizeFormatted": "-",
                "publishedAt": "",
                "publishedTs": 0,
                "dateShort": "Segera hadir",
                "dateLong": "Segera hadir",
                "releaseNotesMd": "Rilis belum tersedia. Pantau halaman rilis untuk pembaruan.",
                "releaseNotesHtml": "<p>Rilis belum tersedia. Pantau halaman rilis untuk pembaruan.</p>",
                "sha256": "",
                "sha256File": "",
            }
            final_apps.append(enrich_app(app_cfg, placeholder))

    # Auto-discovery rilis APK lain milik owner
    ignore = set(cfg.get("ignoreRepos") or [])
    try:
        discovered = discover_new_apps(owner, cfg.get("apps", []), known_repos, ignore)
        final_apps.extend(discovered)
    except Exception as exc:
        print(f"[warn] auto-discovery gagal: {exc}")

    if not final_apps:
        print("Tidak ada aplikasi yang berhasil dimuat. Batalkan penulisan agar situs lama tetap aman.", file=sys.stderr)
        return 1

    # Urutan kategori filter
    cat_order = cfg.get("categoryOrder") or []
    present_cats = {a["category"] for a in final_apps}
    categories = [c for c in cat_order if c in present_cats]
    categories += sorted(c for c in present_cats if c not in categories)

    now_wib = datetime.now(WIB)
    generated_str = format_datetime_wib(now_wib)

    catalog_doc = {
        "store": store_name,
        "url": store_url,
        "generatedAt": now_wib.isoformat(),
        "generatedLabel": generated_str,
        "count": len(final_apps),
        "apps": final_apps,
    }
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(json.dumps(catalog_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    template = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    cards_html = "\n".join(render_card(a) for a in final_apps)
    details_html = "\n".join(render_detail(a) for a in final_apps)

    # Hero mini showcase ("Unduhan Terpopuler") memakai maksimal 3 aplikasi pertama
    def render_hero_pill(a: dict) -> str:
        os_label = a.get("osName") or "Android"
        title_full = f"{a['name']} ({os_label})"
        dl_label = a.get("downloadLabel") or "Download APK"
        ext_label = a.get("fileExtLabel") or ("EXE" if os_label.lower() == "windows" else "APK")
        dl = (
            f'<a class="hero-mini-dl" href="{e(a["apkUrl"])}" title="Unduh {e(title_full)} &mdash; {e(dl_label)}" aria-label="Unduh {e(title_full)} ({e(dl_label)})">{svg_icon("download")}</a>'
            if a.get("apkUrl") else
            f'<span class="hero-mini-dl is-disabled" aria-disabled="true" title="Segera hadir">{svg_icon("download")}</span>'
        )
        sub = f'v{e(a["version"])} &middot; {e(a["sizeFormatted"])} &middot; {e(ext_label)}' if a.get("apkUrl") else 'Segera hadir'
        return (
            f'<div class="hero-app-pill">'
            f'<img src="{e(a["icon"])}" alt="Ikon {e(title_full)}" width="44" height="44">'
            f'<div><strong>{e(a["name"])} <span class="title-os">({e(os_label)})</span></strong>'
            f'<span>{sub}</span></div>'
            f'{dl}'
            f"</div>"
        )

    hero_icons = "\n".join(render_hero_pill(a) for a in final_apps[:3])

    # Schema JSON-LD (tanpa tag penutup script ganda)
    ld = json.loads(json.dumps({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": store_name,
        "url": store_url,
        "numberOfItems": len(final_apps),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "item": {
                    "@type": "SoftwareApplication",
                    "name": a["name"],
                    "operatingSystem": a.get("osShort") or a["minAndroidShort"],
                    "applicationCategory": {"Browser": "BrowserApplication", "VPN": "UtilitiesApplication", "Video": "MultimediaApplication"}.get(a["category"], "UtilitiesApplication"),
                    "softwareVersion": a["version"],
                    "description": a["shortDesc"],
                    "image": a["icon"] if a["icon"].startswith("http") else store_url.rstrip("/") + "/" + a["icon"],
                    "downloadUrl": a["apkUrl"],
                    "offers": {"@type": "Offer", "price": 0, "priceCurrency": "IDR"},
                    "author": {"@type": "Organization", "name": "Ropick", "url": "https://github.com/ropick"},
                },
            }
            for i, a in enumerate(final_apps, 1)
        ],
    }, ensure_ascii=False))

    replacements = {
        "STORE_NAME": e(store_name),
        "STORE_URL": e(store_url),
        "OG_IMAGE": e(store_url.rstrip("/") + "/assets/brand/og-banner.png"),
        "CATEGORY_CHIPS": render_chips(categories, final_apps),
        "APP_CARDS": cards_html,
        "APP_DETAILS": details_html,
        "HERO_APP_PILLS": hero_icons,
        "APP_COUNT": str(len(final_apps)),
        "GENERATED_AT": e(generated_str),
        "QRIS_IMAGE": e(store.get("qrisImage") or "assets/images/qris-donasi.png"),
        "SOCIABUZZ_URL": e(store.get("sociabuzzUrl") or "https://sociabuzz.com/rofiqrpk"),
        "YEAR": str(now_wib.year),
        "JSON_LD": json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"),
    }

    rendered = template
    for key, val in replacements.items():
        rendered = rendered.replace("{{" + key + "}}", val)

    leftover = re.findall(r"\{\{[A-Z_]+\}\}", rendered)
    if leftover:
        print(f"Token template belum terisi: {leftover}", file=sys.stderr)
        return 1

    (ROOT / "index.html").write_text(rendered, encoding="utf-8")
    print(f"index.html berhasil dibuat ({len(rendered):,} karakter), {len(final_apps)} aplikasi, kategori: {', '.join(categories)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
