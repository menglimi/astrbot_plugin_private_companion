"""Build workspace bundles and optionally publish the V2-owned cottage to the preview.

V2 pages/陪伴小屋 is canonical. Standalone workspace sources under pages/<中文名>/
are bundled directly into pages/陪伴小屋/workspace-bundles/<name>.js without
duplicating raw JS/CSS/HTML mirrors under pages/陪伴小屋/workspaces/.
--check compares generated files without writing; --preview is optional.
"""
import argparse
import hashlib
from html import escape
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SOURCE = ROOT / "pages" / "陪伴小屋"
PREVIEW = ROOT.parent / "astrbot_plugin_content_companion" / "design-previews" / "companion-v2"
WORKSPACES = {"host": "宿主管理", "life": "日记与生活", "relationships": "关系与记忆", "identity": "关系与权限",
              # 人格问卷编辑版本化草稿，不写宿主人格；源码仍在既有工作区目录中。
              "persona": "人物设定工坊", "designer": "新的她"}
TEXT = {".js", ".css", ".html", ".md", ".json"}
# Stylesheets required for Home initial paint (boot gate, tokens, shell, 3D stage,
# right sidebar, environment bar, brand icon, dialogs, themes, and motion).
# All remaining stylesheets in css-sources.json are emitted into subpages-bundle.css
# and mounted lazily on demand before navigating to any subpage.
HOME_CSS_SOURCES = frozenset({
    "tokens.css",
    "styles.css",
    "confirmation-dialog.css",
    "entity-picker.css",
    "tokens-bridge.css",
    "workspace-loading.css",
    "home.css",
    "product-page.css",
    "memory-companion-hint.css",
    "navigation.css",
    "entrance.css",
    "shell.css",
    "theme-skins.css",
    "page-motion.css",
    "brand-icon.css",
    "room-animation.css",
})
GENERATED_CSS_BUNDLES = frozenset({"home-bundle.css", "subpages-bundle.css"})
OBSOLETE_CSS_BUNDLES = ("bundle.css",)


def normalized_payload(path, payload):
    """Use the same UTF-8 and newline contract as the release builder."""
    if path.suffix.lower() not in TEXT:
        return payload
    text = payload.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    return (text.rstrip("\n") + "\n").encode("utf-8")


def _extract_workspace_tokens(tokens_css):
    """Extract base scale defaults (before workspace CSS) and palette tokens (after workspace CSS).

    Placing --sp-* / --r-* / --fs-* defaults BEFORE a workspace's own stylesheet keeps
    each workspace's layout dimensions (--gap / --pad / custom radius overrides)
    authoritative while guaranteeing workspace-theme.css always has valid scale tokens.
    """
    clean = re.sub(r"/\*.*?\*/", "", tokens_css, flags=re.S)
    scale_prop = re.compile(
        r"(--(?:sp-[0-9]+|r-(?:2xs|xs|sm|md|lg|xl|pill)|fs-[a-z]+|dur(?:-[a-z]+)?|"
        r"type-scale|density-scale|font-scale|motion|numeric-font|numeric-spacing)\s*:[^;{}]+)"
    )
    alias_prop = re.compile(r"(--(?:t-[a-z0-9-]+|scrim)\s*:[^;{}]+)")
    scale_blocks = []
    palette_blocks = []
    for match in re.finditer(r"([^{}]+)\{([^{}]+)\}", clean):
        selector = match.group(1).strip()
        body = match.group(2)
        if "--t-canvas:" in body:
            palette_blocks.append(f"{selector}{{{body.strip()}}}")
            continue
        if "--scrim:" in body and "data-theme" in selector:
            palette_blocks.append(f"{selector}{{{body.strip()}}}")
            continue
        if selector == ":root":
            scale_decls = [m.group(1).strip() for m in scale_prop.finditer(body)]
            if scale_decls:
                scale_blocks.append(f":root{{{';'.join(scale_decls)};}}")
            alias_decls = [m.group(1).strip() for m in alias_prop.finditer(body)]
            if alias_decls:
                palette_blocks.append(f":root{{{';'.join(alias_decls)};}}")
        elif re.fullmatch(r':root\[data-(?:radius|density|type-scale|motion)="[^"]+"\]', selector):
            scale_decls = [m.group(1).strip() for m in scale_prop.finditer(body)]
            if scale_decls:
                scale_blocks.append(f"{selector}{{{';'.join(scale_decls)};}}")
    return "\n".join(scale_blocks), "\n".join(palette_blocks)


def publish(*, check=False, preview=None):
    changed = []

    def emit(path, payload):
        payload = normalized_payload(path, payload)
        if not path.exists() or path.read_bytes() != payload:
            changed.append(str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path))
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)
        return payload

    projected = {}
    bundles = {}
    # Supply canonical --sp-*/--r-*/--fs-* defaults before workspace CSS (so workspace
    # layout dimensions remain authoritative), and project --t-* palette after it.
    tokens = (SOURCE / "tokens.css").read_text(encoding="utf-8-sig")
    workspace_scale, palette = _extract_workspace_tokens(tokens)
    workspace_theme = (SOURCE / "workspace-theme.css").read_text(encoding="utf-8-sig")
    for name, source in WORKSPACES.items():
        source_root = ROOT / "pages" / source
        html = (source_root / "workspace.html").read_text(encoding="utf-8-sig")
        bridge = (SOURCE / "embedded-bridge.js").read_text(encoding="utf-8-sig")
        js = (source_root / "app.js").read_text(encoding="utf-8-sig")
        extras = (["member-editor.js"] if name == "identity" else
                  ["group-memory.js"] if name == "relationships" else [])
        if extras:
            js = (SOURCE / "assets" / "lucide.min.js").read_text(encoding="utf-8-sig") + "\n" + "\n".join(
                (source_root / filename).read_text(encoding="utf-8-sig") for filename in extras) + "\n" + js
        css = (source_root / "style.css").read_text(encoding="utf-8-sig")
        html = re.sub(r'<script[^>]*src="[^"]+"[^>]*></script>', "", html)
        html = html.replace('<link rel="stylesheet" href="style.css">',
                            "<style>" + workspace_scale + "\n" + css + "\n" + palette + "\n" + workspace_theme + "</style>")
        html = html.replace("</body>", "<script>" + (bridge + "\n" + js).replace("</script", "<\\/script") + "</script></body>")
        bundles[name] = html
        for filename in ("index.html", "app.js", "style.css", *extras):
            stale = SOURCE / "workspaces" / name / filename
            if stale.is_file():
                changed.append(str(stale.relative_to(ROOT)))
                if not check:
                    stale.unlink()

    for name, html in bundles.items():
        payload = ("// Generated by tools/sync_framework_page.py; source workspaces remain editable.\n"
                   "window.CompanionWorkspaceBundle=window.CompanionWorkspaceBundle||{};\n"
                   "window.CompanionWorkspaceBundle[" + json.dumps(name) + "]="
                   + json.dumps(html, ensure_ascii=False) + ";\n").encode("utf-8")
        projected[f"workspace-bundles/{name}.js"] = emit(SOURCE / "workspace-bundles" / f"{name}.js", payload)

    # Build-time static cold-start search catalog eliminates the 395-entry cold-start
    # blackout (including in litePerformanceMode) while staying 100% deterministic & secret-free.
    from astrbot_host.search_catalog import build_static_cold_search_catalog

    static_catalog = build_static_cold_search_catalog()
    static_catalog_payload = (
        "// Generated by tools/sync_framework_page.py from astrbot_host.search_catalog; do not hand-edit.\n"
        "window.CompanionStaticSearchCatalog="
        + json.dumps(static_catalog, ensure_ascii=False, separators=(",", ":"))
        + ";\n"
    ).encode("utf-8")
    projected["search-catalog.generated.js"] = emit(SOURCE / "search-catalog.generated.js", static_catalog_payload)

    # Split deterministic CSS bundles so Home initial paint only transfers and parses
    # Home-critical styles (~380 KB) while subpage styles (~2.1 MB) load lazily on demand.
    # Keep the exact source ordering defined in css-sources.json.
    css_sources = json.loads((SOURCE / "css-sources.json").read_text(encoding="utf-8-sig"))
    missing_home_css = sorted(HOME_CSS_SOURCES - set(css_sources))
    if missing_home_css:
        raise ValueError("HOME_CSS_SOURCES entries missing from css-sources.json: " + ", ".join(missing_home_css))

    def _concat_css(names):
        parts = []
        for name in names:
            css_path = SOURCE / str(name)
            css_text = css_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            css_text = re.sub(r"^\s*@charset\s+[^;]+;\s*\n?", "", css_text, flags=re.IGNORECASE | re.MULTILINE)
            parts.append(f"/* {name} */\n{css_text.strip()}\n")
        return "\n".join(parts).rstrip("\n") + "\n"

    home_css_sources = [name for name in css_sources if name in HOME_CSS_SOURCES]
    subpages_css_sources = [name for name in css_sources if name not in HOME_CSS_SOURCES]
    home_bundle_css = _concat_css(home_css_sources)
    subpages_bundle_css = _concat_css(subpages_css_sources)
    home_bundle_hash = hashlib.sha256(home_bundle_css.encode("utf-8")).hexdigest()[:16]
    subpages_bundle_hash = hashlib.sha256(subpages_bundle_css.encode("utf-8")).hexdigest()[:16]
    projected["home-bundle.css"] = emit(SOURCE / "home-bundle.css", home_bundle_css.encode("utf-8"))
    projected["subpages-bundle.css"] = emit(SOURCE / "subpages-bundle.css", subpages_bundle_css.encode("utf-8"))
    for obsolete in OBSOLETE_CSS_BUNDLES:
        stale = SOURCE / obsolete
        if stale.is_file():
            changed.append(str(stale.relative_to(ROOT)))
            if not check:
                stale.unlink()

    files = {p.relative_to(SOURCE).as_posix(): normalized_payload(p, p.read_bytes())
             for p in sorted(SOURCE.rglob("*"))
             if p.is_file() and p.name not in {"index.html", "page-build.json", "shell-preview.html", "shell-preview-mock.html", *OBSOLETE_CSS_BUNDLES}
             and p.suffix.lower() not in {".bak", ".backup"}
             and "__pycache__" not in p.parts and "node_modules" not in p.parts}
    files.update(projected)
    asset_hashes = {name: hashlib.sha256(payload).hexdigest() for name, payload in sorted(files.items())}

    def _sync_asset_version(match):
        attr, rel = match.group(1), match.group(2)
        digest = asset_hashes.get(rel)
        if not digest or rel in GENERATED_CSS_BUNDLES:
            return match.group(0)
        return f'{attr}="{rel}?v={digest[:12]}"'

    index_path = SOURCE / "index.html"
    index_text = index_path.read_text(encoding="utf-8-sig")
    # Embed this checkout's terms so an installed version never depends on main.
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8-sig").strip()
    index_text, count = re.subn(
        r'<template id="companionLicense">.*?</template>',
        lambda _: '<template id="companionLicense">' + escape(license_text, quote=False) + '</template>',
        index_text, flags=re.DOTALL,
    )
    if count != 1 or not license_text:
        raise ValueError("expected a non-empty LICENSE and one companionLicense template")
    index_text = re.sub(r"home-bundle\.css\?v=[^\"]+", f"home-bundle.css?v={home_bundle_hash}", index_text)
    index_text = re.sub(r"subpages-bundle\.css\?v=[^\"]+", f"subpages-bundle.css?v={subpages_bundle_hash}", index_text)
    index_text = re.sub(r'(src|href)="([^"?#]+\.(?:js|css))\?v=[0-9a-f]{12}"', _sync_asset_version, index_text)
    projected["index.html"] = emit(index_path, index_text.encode("utf-8"))
    files["index.html"] = projected["index.html"]
    hashes = {name: hashlib.sha256(payload).hexdigest() for name, payload in sorted(files.items())}
    manifest = (json.dumps({"source": "astrbot_plugin_private_companion/pages/陪伴小屋",
        "workspaces": WORKSPACES, "files": hashes}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    emit(SOURCE / "page-build.json", manifest)
    if preview is not None:
        preview = Path(preview).resolve()
        for name, payload in files.items():
            destination = (preview / name).resolve()
            if not destination.is_relative_to(preview):
                raise ValueError("preview assets must remain inside the destination")
            if name == "index.html":
                payload = payload.decode("utf-8").replace(
                    '  <meta name="companion-api-host" content="astrbot_plugin_private_companion">\n', "").encode("utf-8")
            emit(destination, payload)
        emit(preview / "page-build.json", manifest)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--preview", nargs="?", type=Path, const=PREVIEW)
    args = parser.parse_args()
    changed = publish(check=args.check, preview=args.preview)
    print(json.dumps({"mode": "check" if args.check else "publish", "changed": changed}, ensure_ascii=False))
    return 1 if args.check and changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
