#!/usr/bin/env python3
"""Automated full-site search coverage gate for the companion cottage UI.

Verifies that:
1. Every visible leaf key in `_conf_schema.json` is exposed by
   `astrbot_host.search_catalog.build_search_catalog()` without leaking
   non-boolean config values.
2. Every visible leaf key across all shipped native extension schemas
   (`live`, `reality`, `together`) is exposed.
3. Every model task defined in `pages/陪伴小屋/models-page.js` is exposed.
4. Loading `search-engine.js`, all six cottage setting providers, `app.js`,
   and the live backend catalog yields 100% coverage of all UI surfaces,
   zero broken routes, and accurate top-1 fuzzy/pinyin/synonym/typo recall.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from astrbot_host.search_catalog import (  # noqa: E402
    CONF_SCHEMA_PATH,
    NATIVE_EXTENSIONS_ROOT,
    WEBUI_EXPOSED_SECTIONS,
    build_search_catalog,
)


def _independent_walk_leaves(
    schema: dict[str, Any],
    prefix: str = "",
    require_type: bool = False,
    *,
    expose_invisible_sections: frozenset[str] = frozenset(),
    root_section: str = "",
) -> list[dict[str, Any]]:
    leaves: list[dict[str, Any]] = []
    for key, raw in schema.items():
        if not isinstance(raw, dict):
            continue
        dotted = f"{prefix}.{key}" if prefix else key
        current_section = root_section or key
        if raw.get("invisible") is True and current_section not in expose_invisible_sections:
            continue
        if raw.get("type") == "object" and isinstance(raw.get("items"), dict):
            leaves.extend(
                _independent_walk_leaves(
                    raw["items"],
                    dotted,
                    require_type=require_type,
                    expose_invisible_sections=expose_invisible_sections,
                    root_section=current_section,
                )
            )
            continue
        if require_type and "type" not in raw:
            continue
        leaves.append({"path": dotted, "type": str(raw.get("type") or "string")})
    return leaves


def _extract_models_page_task_kinds() -> set[str]:
    models_js = (REPO_ROOT / "pages" / "陪伴小屋" / "models-page.js").read_text(encoding="utf-8")
    # Match quoted dotted task kinds inside TASK_GROUPS / TASK_LABELS / TASK_META tables.
    kinds = set(re.findall(
        r"""["']((?:(?:conversation|screen|reality|proactive|memory|calendar|role|content)\.[a-z0-9_.]+)|image\.prompt_authoring)["']""",
        models_js,
    ))
    return kinds


def verify_json_no_duplicate_keys(json_path: Path) -> list[str]:
    """Fail if any JSON object in *json_path* declares duplicate keys."""
    duplicates: list[str] = []

    def _check_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        seen: set[str] = set()
        out: dict[str, Any] = {}
        for key, value in pairs:
            if key in seen:
                duplicates.append(f"Duplicate JSON key '{key}' in {json_path.name}")
            seen.add(key)
            out[key] = value
        return out

    json.loads(json_path.read_text(encoding="utf-8-sig"), object_pairs_hook=_check_pairs)
    return duplicates


def verify_index_html_search_script_order(page_dir: Path | None = None) -> tuple[list[str], list[str]]:
    """Verify every module calling CompanionSearchRegistry.register(...) loads AFTER search-engine.js in index.html."""
    root = page_dir or (REPO_ROOT / "pages" / "陪伴小屋")
    index_path = root / "index.html"
    errors: list[str] = []
    if not index_path.is_file():
        return [f"Missing page entry HTML: {index_path}"], []
    html = index_path.read_text(encoding="utf-8")
    script_tags = re.findall(r"""<script\b[^>]*\bsrc=["']([^"'?#]+\.js)(?:\?[^"']*)?["']""", html, flags=re.IGNORECASE)
    seen: set[str] = set()
    duplicates: list[str] = []
    for name in script_tags:
        if name in seen:
            duplicates.append(name)
        seen.add(name)
    if duplicates:
        errors.append(f"Duplicate <script> entries in index.html: {sorted(set(duplicates))}")
    if "search-engine.js" not in script_tags:
        errors.append("search-engine.js is not loaded by pages/陪伴小屋/index.html")
        return errors, []
    engine_idx = script_tags.index("search-engine.js")
    registrants: list[str] = []
    for js_file in sorted(root.glob("*.js")):
        if js_file.name == "search-engine.js":
            continue
        src = js_file.read_text(encoding="utf-8")
        if not re.search(r"""CompanionSearchRegistry\s*\??\.\s*register\s*(?:\?\.)?\s*\(""", src):
            continue
        registrants.append(js_file.name)
        if js_file.name not in script_tags:
            errors.append(f"Search registrant {js_file.name} is missing from pages/陪伴小屋/index.html")
            continue
        mod_idx = script_tags.index(js_file.name)
        if mod_idx < engine_idx:
            errors.append(
                f"index.html script order violation: {js_file.name} (index {mod_idx}) loads BEFORE "
                f"search-engine.js (index {engine_idx})"
            )
    return errors, registrants


NODE_AUDIT_SCRIPT = r"""
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = process.argv[2];
const catalog = JSON.parse(fs.readFileSync(0, "utf8"));
const pageDir = path.join(repoRoot, "pages", "陪伴小屋");
const readPage = fileName => fs.readFileSync(path.join(pageDir, fileName), "utf8");

function makeSandbox() {
  const location = { hash: "", pathname: "/", search: "" };
  const toastNode = { textContent: "", classList: { add(){}, remove(){} } };
  const dialog = { open: false, showModal(){ this.open = true; }, close(){ this.open = false; } };
  const document = {
    hidden: false,
    head: { appendChild(){} },
    body: { classList: { contains: () => false, add(){}, remove(){}, toggle(){} }, appendChild(){} },
    documentElement: { dataset: {} },
    addEventListener() {},
    removeEventListener() {},
    querySelector: sel => sel === "#toast" ? toastNode : sel === "#detailDialog" ? dialog : null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({ style: {}, classList: { add(){}, remove(){}, toggle(){} }, setAttribute(){}, appendChild(){} }),
  };
  const windowObj = {
    document,
    location,
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    scrollTo() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionWorkbench: {
      escapeHTML: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
    },
    CompanionProduct: {
      _scopeKind: "private",
      scopeKey: () => "audit",
      role: () => ({
        role_id: "role-1",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
        growth_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/growth",
      }),
      target() { return { target_id: "t1", scope_kind: this._scopeKind, bot_id: "b1" }; },
      roleTarget() { return { target_id: "t1", scope_kind: this._scopeKind, bot_id: "b1" }; },
      targets: () => [{
        target_id: "t1",
        scope_kind: "private",
        bot_id: "b1",
        roles: [{
          role_id: "role-1",
          reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
          config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
          growth_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/growth",
        }],
      }],
      roleLabel: () => "角色",
      accountLabel: () => "账号",
      targetLabel: () => "私聊",
      connection: () => ({ state: "connected", label: "已连接" }),
      manifest: { extensions: [], providers: [] },
      extension: () => null,
      provider: () => null,
      capability: () => null,
      workspace: () => '<section class="workspace-stub"></section>',
      statusLabel: () => "已连接",
      appearance: () => ({ theme: "warm", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
      setAppearance: (_, value) => value,
      request: async () => ({}),
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document,
    globalThis: windowObj,
    location,
    history: windowObj.history,
    console,
    structuredClone,
    setTimeout,
    clearTimeout,
    requestAnimationFrame: cb => cb(),
    matchMedia: windowObj.matchMedia,
    localStorage: { getItem: () => null, setItem(){}, removeItem(){} },
    sessionStorage: { getItem: () => null, setItem(){}, removeItem(){} },
    crypto: { randomUUID: () => "audit-uuid-0000" },
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    Event: class { constructor(type){ this.type = type; } },
    CustomEvent: class { constructor(type, opts){ this.type = type; this.detail = opts?.detail; } },
    MutationObserver: class { observe() {} disconnect() {} },
    WeakMap,
    WeakSet,
    URLSearchParams,
    RegExp,
    Intl,
    Math,
    Date,
    JSON,
    Object,
    Array,
    Map,
    Set,
    Number,
    String,
    Boolean,
    Promise,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  const indexHtml = readPage("index.html");
  const lazyTplMatch = indexHtml.match(/<template\s+id=["']companion-lazy-assets["'][^>]*>([\s\S]*?)<\/template>/i);
  const routeBundleMatches = [...indexHtml.matchAll(/<template\s+data-route-bundle=["']([^"']+)["'][^>]*>([\s\S]*?)<\/template>/gi)];
  const routeBundleLazySet = new Set();
  for (const [, bundleName, bundleBody] of routeBundleMatches) {
    if (bundleName === "search" || bundleName === "shared") continue;
    for (const m of bundleBody.matchAll(/<script\b[^>]*\bsrc=["']([^"'?#]+\.js)(?:\?[^"']*)?["']/gi)) {
      routeBundleLazySet.add(m[1]);
    }
  }
  const lazyScriptSet = new Set(
    [...String(lazyTplMatch ? lazyTplMatch[1] : "").matchAll(/<script\b[^>]*\bsrc=["']([^"'?#]+\.js)(?:\?[^"']*)?["']/gi)]
      .map(m => m[1])
  );
  const moduleFiles = [
    "shell.js",
    "page-guards.js",
    "search-catalog.generated.js",
    "search-engine.js",
    "config-tiers.js",
    "workbench-page.js",
    "config-editor.js",
    "reply-page.js",
    "host-options-page.js",
    "state-maintenance.js",
    "memory-settings-section.js",
    "perception-native-page.js",
    "contact-page.js",
    "phone-usage.js",
    "appearance-page.js",
    "expression-page.js",
    "learning-page.js",
    "quota-workbench.js",
    "models-page.js",
    "image-materials-page.js",
    "maintenance-page.js",
    "token-cache-panel.js",
    "laya-control-center.js",
    "decision-page.js",
    "understanding-page.js",
    "semantic-page.js",
    "role-profile-transfer.js",
    "soul-panel.js",
    "cep-authorization.js",
    "experience-presets.js",
  ].filter(f => fs.existsSync(path.join(pageDir, f)));
  const eagerFiles = moduleFiles.filter(f => !lazyScriptSet.has(f));
  const lazyFiles = moduleFiles.filter(f => lazyScriptSet.has(f));
  const routeBundleColdKeySet = new Set();
  for (const file of eagerFiles.filter(f => !routeBundleLazySet.has(f))) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  for (const e of windowObj.CompanionSearchRegistry.collectSettings()) {
    routeBundleColdKeySet.add(`${e.group}|${e.section}|${e.field}`);
  }
  for (const file of eagerFiles.filter(f => routeBundleLazySet.has(f))) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  const coldCatalogSource = windowObj.CompanionSearchRegistry.getCatalogSource?.() || "none";
  const coldRegistrySettings = windowObj.CompanionSearchRegistry.collectSettings();
  const coldKeySet = new Set(coldRegistrySettings.map(e => `${e.group}|${e.section}|${e.field}`));
  for (const file of lazyFiles) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  const warmRegistrySettings = windowObj.CompanionSearchRegistry.collectSettings();
  const coldMissingLazy = warmRegistrySettings.filter(e => !coldKeySet.has(`${e.group}|${e.section}|${e.field}`));
  const coldMissingLayaEngine = warmRegistrySettings.filter(e =>
    !routeBundleColdKeySet.has(`${e.group}|${e.section}|${e.field}`)
    && e.section === "laya"
    && (e.group === "models.surface" || e.group === "models.tab")
  );
  const coldMissingLayaHub = warmRegistrySettings.filter(e =>
    !routeBundleColdKeySet.has(`${e.group}|${e.section}|${e.field}`)
    && e.group === "decision.laya"
  );
  windowObj.CompanionSearchRegistry.setCatalog(catalog, "live");
  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  if (cutoff < 0) throw new Error("Could not locate event bootstrap cutoff in app.js");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  return {
    ctx,
    win: windowObj,
    coldCatalogSource,
    coldCount: coldRegistrySettings.length,
    warmCount: warmRegistrySettings.length,
    coldMissingLazy,
    coldMissingLayaEngine,
    coldMissingLayaHub,
    routeBundleLazyScriptsCount: routeBundleLazySet.size,
  };
}

function extractIds(html) {
  const ids = new Set();
  for (const m of String(html || "").matchAll(/\bid=["']([^"']+)["']/g)) ids.add(m[1]);
  return ids;
}

function extractClasses(html) {
  const classes = new Set();
  for (const m of String(html || "").matchAll(/\bclass=["']([^"']+)["']/g)) {
    for (const token of m[1].split(/\s+/)) if (token) classes.add(token);
  }
  return classes;
}

function parseSectionMap(html, markerRegex) {
  const map = new Map();
  const matches = [...String(html || "").matchAll(markerRegex)];
  for (let i = 0; i < matches.length; i += 1) {
    const key = matches[i][1];
    const start = matches[i].index;
    const end = i + 1 < matches.length ? matches[i + 1].index : html.length;
    map.set(key, extractIds(html.slice(start, end)));
  }
  return map;
}

const {
  ctx,
  win,
  coldCatalogSource,
  coldCount,
  warmCount,
  coldMissingLazy,
  coldMissingLayaEngine,
  coldMissingLayaHub,
  routeBundleLazyScriptsCount,
} = makeSandbox();

/* Blind spot 1: Render REAL cottage templates & map per-panel visible DOM containers */
const perceptionHtml = vm.runInContext("renderPerceptionOriginal()", ctx);
const outputHtml = vm.runInContext("renderOutputOriginal()", ctx);
const expressionHtml = vm.runInContext("renderExpressionOriginal()", ctx);
const decisionHtml = vm.runInContext(`(() => {
  window.CompanionProduct._scopeKind = "private";
  const priv = renderDecisionOriginal();
  window.CompanionProduct._scopeKind = "group";
  const grp = renderDecisionOriginal();
  window.CompanionProduct._scopeKind = "private";
  return priv + "\\n" + grp;
})()`, ctx);
const governanceHtml = vm.runInContext("['profile','relationship','knowledge'].map(p => { selfPane = p; return renderGovernanceOriginal(); }).join('\\n')", ctx);
const modelsHtml = vm.runInContext("renderModelsPage()", ctx);
const contactHtml = vm.runInContext("renderContactPage()", ctx);
const phoneHtml = vm.runInContext("renderPhoneUsage()", ctx);
const mobileHtml = vm.runInContext("renderMobileConnection()", ctx);
const identityHtml = [
  vm.runInContext("renderIdentityAccessPage()", ctx),
  vm.runInContext("renderIdentityPage()", ctx),
  vm.runInContext("renderIdentityPeoplePage()", ctx),
  vm.runInContext("renderIdentityGroupsPage()", ctx),
].join("\n");
const understandingHtml = vm.runInContext("renderUnderstanding()", ctx);
const decisionPageHtml = vm.runInContext("renderDecision()", ctx);
const learningHtml = vm.runInContext(`(() => {
  const chunks = ['overview','strategy','behavior','semantic','reflection'].map(t => { learningTab = t; return renderLearningPage(); });
  chunks.push(renderExpressionLearning());
  chunks.push('<section id="learningWorkspace"></section>');
  return chunks.join('\\n');
})()`, ctx);
const actionHtml = [vm.runInContext("qzoneConfigMarkup()", ctx), vm.runInContext("renderActionOriginal()", ctx)].join("\n");
const maintenanceHtml = vm.runInContext("(() => { const prev = maintenancePane; const chunks = ['', 'patrol', 'reply-diagnostics', 'delivery-audit'].map(p => { maintenancePane = p; return renderMaintenancePageOriginal(); }); maintenancePane = prev; return chunks.join('\\n'); })()", ctx);
const appearanceHtml = vm.runInContext("renderAppearancePage()", ctx);
const setupHtml = vm.runInContext("renderSetupPageOriginal()", ctx);
const allFunctionsHtml = vm.runInContext("renderAllFunctionsPage()", ctx);
const memoryHtml = vm.runInContext("(() => { memoryWorkspaceRoute = 'settings'; const h = renderMemoryPage(); memoryWorkspaceRoute = 'records'; return h; })()", ctx);
const diaryHtml = vm.runInContext("renderViewPanel('diary')", ctx);
const stateHtml = vm.runInContext("renderViewPanel('state')", ctx);
const dataSubtabIds = new Map();
const dataChunks = [];
for (const sub of ["storage", "tuning", "backup", "migration", "port", "layers"]) {
  const html = vm.runInContext(`(() => { dataPane = ${JSON.stringify(sub)}; return renderDataOriginal(); })()`, ctx);
  dataSubtabIds.set(sub, extractIds(html));
  dataChunks.push(html);
}

const staticSourceText = [
  perceptionHtml, outputHtml, expressionHtml, decisionHtml, governanceHtml,
  modelsHtml, contactHtml, phoneHtml, mobileHtml, identityHtml, understandingHtml,
  decisionPageHtml, learningHtml, actionHtml, maintenanceHtml, appearanceHtml,
  setupHtml, allFunctionsHtml, memoryHtml, diaryHtml, stateHtml, ...dataChunks,
  readPage("decision-page.js"),
  readPage("understanding-page.js"),
  readPage("learning-page.js"),
  readPage("room-editor.js"),
].join("\n");

const allDomIds = extractIds(staticSourceText);
const allDomClasses = extractClasses(staticSourceText);
for (const id of vm.runInContext("Object.values(identitySettingsSpecs).map(s => s.id)", ctx)) {
  if (id) allDomIds.add(id);
}
/* Compatibility fallback roots referenced when location.identitySettings opens a dialog */
for (const id of ["personConfigWorkspace", "memberClueWorkspace"]) allDomIds.add(id);

const perceptionPageIds = parseSectionMap(perceptionHtml, /data-perception-page="([^"]+)"/g);
const perceptionZoneToPage = new Map();
for (const [pageKey, idSet] of perceptionPageIds.entries()) {
  perceptionZoneToPage.set(pageKey, pageKey);
  for (const id of idSet) {
    if (id.startsWith("config-")) perceptionZoneToPage.set(id, pageKey);
  }
}
const expressionPanelIds = parseSectionMap(expressionHtml, /id="expression-panel-([^"]+)"/g);
const outputPanelIds = parseSectionMap(outputHtml, /id="output-panel-([^"]+)"/g);

/* Blind spot 2: Collect all real JS attribute/selector declarations across pages/陪伴小屋/*.js */
const allPageJsCorpus = fs.readdirSync(pageDir)
  .filter(f => f.endsWith(".js") && f !== "search-engine.js")
  .map(f => readPage(f))
  .join("\n");

const entries = vm.runInContext("searchableConfigEntries()", ctx);
const searchIndex = vm.runInContext("searchIndex", ctx);
const rankedSearchResults = q => vm.runInContext(`rankedSearchResults(${JSON.stringify(q)})`, ctx);
const errors = [];

/* Gate 1: Cold-start zero-loss gate (static catalog + eager scripts must cover full search immediately) */
if (coldCatalogSource !== "static") {
  errors.push(`Cold-start static catalog did not hydrate synchronously (source="${coldCatalogSource}")`);
}
if (coldMissingLazy.length > 0) {
  errors.push(
    `Cold-start search loss: ${coldMissingLazy.length} entries only appear after lazy scripts load: `
    + coldMissingLazy.map(e => `${e.group}.${e.field}`).join(", ")
  );
}
if (coldMissingLayaEngine.length > 0) {
  errors.push(
    `Cold-start Laya Engine Room search loss: ${coldMissingLayaEngine.length} entries missing before models route-bundle loads: `
    + coldMissingLayaEngine.map(e => `${e.group}.${e.field}`).join(", ")
  );
}
if (coldMissingLayaHub.length > 0) {
  errors.push(
    `Cold-start Laya Control Center search loss: ${coldMissingLayaHub.length} entries missing before decision route-bundle loads: `
    + coldMissingLayaHub.map(e => `${e.group}.${e.field}`).join(", ")
  );
}

/* Gate 2b: BUILTIN_MODEL_TASKS static fallback must stay 100% synced with backend catalog.model_tasks */
const builtinTaskKinds = new Set((win.CompanionSearchRegistry.BUILTIN_MODEL_TASKS || []).map(row => row[0]));
const backendTaskKinds = new Set((catalog.model_tasks || []).map(t => t && t.kind).filter(Boolean));
for (const kind of backendTaskKinds) {
  if (!builtinTaskKinds.has(kind)) {
    errors.push(`BUILTIN_MODEL_TASKS drift: backend task "${kind}" missing from search-engine.js BUILTIN_MODEL_TASKS`);
  }
}
for (const kind of builtinTaskKinds) {
  if (!backendTaskKinds.has(kind)) {
    errors.push(`BUILTIN_MODEL_TASKS drift: static task "${kind}" no longer exists in backend catalog.model_tasks`);
  }
}

/* Gate 3: pluginConfigCanonicalOwner non-orphan gate */
const canonicalOwnedSet = new Set(entries.map(r => `${r.entry.group}\0${r.entry.field}`));
const checkOwner = win.CompanionSearchRegistry.pluginConfigCanonicalOwner;
for (const item of catalog.plugin_config || []) {
  const owner = typeof checkOwner === "function" ? checkOwner(item.path) : null;
  if (owner && !canonicalOwnedSet.has(`${owner.group}\0${owner.field}`)) {
    errors.push(
      `Orphan pluginConfigCanonicalOwner for "${item.path}": target ${owner.group}.${owner.field} does not exist in frontend search entries`
    );
  }
}

/* Gate 5: visibleWhen dependency metadata gate for reply-page.js */
const replySrc = readPage("reply-page.js");
const visBlockMatch = replySrc.match(/visibility:\s*\{([\s\S]*?)\n\s*\},/);
if (visBlockMatch) {
  const visFields = [...visBlockMatch[1].matchAll(/^\s*([a-z0-9_]+)\s*:/gm)].map(m => m[1]);
  if (typeof win.CompanionReplyPage?.dependencyOf !== "function") {
    errors.push("CompanionReplyPage.dependencyOf(field) missing (required for visibleWhen hidden-field penetration)");
  } else {
    for (const vf of visFields) {
      const dep = win.CompanionReplyPage.dependencyOf(vf);
      if (!dep || !Array.isArray(dep.conditions) || !dep.conditions.length || !dep.conditions.every(c => c.field && c.label && c.expectedLabel)) {
        errors.push(`Incomplete visibleWhen dependency metadata in reply-page.js for field "${vf}"`);
      }
    }
  }
}

const VALID_MODELS_TABS = new Set(win.CompanionModelsPage?.MODEL_TABS || ["fn", "voice", "image", "search", "laya", "pricing", "quota"]);
const VALID_MODELS_SUBS = new Set(win.CompanionModelsPage?.MODEL_SUBS || ["cfg", "pol"]);
const VALID_MODELS_POL_MODES = new Set(win.CompanionModelsPage?.MODEL_POL_MODES || ["kw", "peak", "refuse"]);
const VALID_DECISION_VIEWS = new Set(win.CompanionDecisionPage?.VALID_VIEWS || ["overview", "laya", "response", "tempo", "safety", "guard", "group"]);
const VALID_UNDERSTANDING_TABS = new Set(win.CompanionUnderstandingPage?.VALID_TABS || ["overview", "image", "video", "file", "web", "forwards"]);
const VALID_CONTACT_VIEWS = new Set(win.CompanionContactPage?.VALID_VIEWS || ["dial", "purposes", "morning", "budgets", "gates", "sources", "materials"]);
const VALID_MAINT_SUBTABS = new Set(["overview", "diagnostics", "delivery", "reply-diagnostics", "delivery-audit", "cache", "efficiency", "recent", "prompts", "system-prompts", "logs", "patrol"]);

/* Gate 6 helpers: extract every mounted config editor root (configEditors AND mountConfigEditor AND identitySettingsSpecs) */
const appSrcText = readPage("app.js");
const mountedGroupToRoots = new Map();
const recordMountedRoot = (rootId, groupList) => {
  if (!rootId) return;
  for (const grp of groupList) {
    if (!grp) continue;
    if (!mountedGroupToRoots.has(grp)) mountedGroupToRoots.set(grp, new Set());
    mountedGroupToRoots.get(grp).add(rootId);
  }
};
for (const m of appSrcText.matchAll(/\b(?:configEditors|mountConfigEditor)\s*\(\s*['"]([A-Za-z0-9_-]+)['"]\s*,\s*\[([^\]]+)\]/g)) {
  const rootId = m[1];
  const groups = [...m[2].matchAll(/['"]([^'"]+)['"]/g)].map(g => g[1]);
  recordMountedRoot(rootId, groups);
}
for (const specItem of vm.runInContext("Object.values(identitySettingsSpecs)", ctx) || []) {
  if (specItem && specItem.id && Array.isArray(specItem.kinds)) {
    recordMountedRoot(specItem.id, specItem.kinds);
  }
}
/* Also recognize mountConfigEditor(workspaceId, ['busy_gate','group_participation','life'], ...) dynamic wrapper */
for (const id of ["replyGateConfigWorkspace", "decisionGateWorkspace"]) {
  recordMountedRoot(id, ["busy_gate", "group_participation", "life"]);
}
const replyModSections = win.CompanionReplyPage?.moduleSections?.() || null;
if (typeof win.CompanionReplyPage?.sectionRouteFor !== "function" || !replyModSections) {
  errors.push("Gate 6: CompanionReplyPage.sectionRouteFor / moduleSections SSOT missing");
}
const replySearchFnMatch = appSrcText.match(/function replySearchLocation\s*\([^)]*\)\s*\{([\s\S]*?)\n\}/);
if (!replySearchFnMatch || !replySearchFnMatch[1].includes("sectionRouteFor")) {
  errors.push("Gate 6: app.js replySearchLocation must delegate to CompanionReplyPage.sectionRouteFor() SSOT");
}
if (replySearchFnMatch && /\b(?:voiceSections|platformSections)\s*=/.test(replySearchFnMatch[1])) {
  errors.push("Gate 6: app.js replySearchLocation still contains duplicated hardcoded section arrays");
}
if (replyModSections) {
  const { expressionModuleSections = {}, decisionViewSections = {}, perceptionModuleSections = {} } = replyModSections;
  for (const [mod, secList] of Object.entries(expressionModuleSections)) {
    for (const sec of secList) {
      const rt = win.CompanionReplyPage.sectionRouteFor(sec);
      if (!rt || rt.tab !== "expression" || rt.expressionModule !== mod || rt.root !== "#replyWorkspace") {
        errors.push(`Gate 6 SSOT drift: reply section "${sec}" belongs to ${mod}, but sectionRouteFor returned ${JSON.stringify(rt)}`);
      }
    }
  }
  for (const [view, secList] of Object.entries(decisionViewSections)) {
    for (const sec of secList) {
      const rt = win.CompanionReplyPage.sectionRouteFor(sec);
      if (!rt || rt.tab !== "decision" || rt.decisionView !== view || rt.root !== "#decisionReplyWorkspace") {
        errors.push(`Gate 6 SSOT drift: decision section "${sec}" belongs to ${view}, but sectionRouteFor returned ${JSON.stringify(rt)}`);
      }
    }
  }
  for (const [mod, secList] of Object.entries(perceptionModuleSections)) {
    for (const sec of secList) {
      const rt = win.CompanionReplyPage.sectionRouteFor(sec);
      if (!rt || rt.tab !== "understanding" || rt.understandingTab !== mod || rt.root !== "#contextImageWorkspace") {
        errors.push(`Gate 6 SSOT drift: understanding section "${sec}" belongs to ${mod}, but sectionRouteFor returned ${JSON.stringify(rt)}`);
      }
    }
  }
}
const decisionViewAllowedRoots = {
  overview: new Set(["decisionReplyWorkspace", "groupParticipationConfigWorkspace", "groupInterjectionConfigWorkspace", "decisionGateWorkspace"]),
  laya: new Set(["layaControlCenter", "decisionWorkspace"]),
  response: new Set(["decisionReplyWorkspace"]),
  tempo: new Set(["decisionReplyWorkspace", "groupToolBudgetWorkspace"]),
  safety: new Set(["decisionReplyWorkspace", "groupParticipationConfigWorkspace"]),
  guard: new Set(["decisionHarassmentWorkspace", "decisionWorkspace"]),
  group: new Set(["groupParticipationConfigWorkspace", "groupInterjectionConfigWorkspace"]),
};
const understandingTabAllowedRoots = {
  overview: new Set(["contextImageWorkspace"]),
  image: new Set(["contextImageWorkspace"]),
  video: new Set(["contextImageWorkspace"]),
  file: new Set(["contextImageWorkspace"]),
  web: new Set(["webUnderstandingWorkspace"]),
  forwards: new Set(["contextImageWorkspace", "forwardIntakeWorkspace"]),
};
const configSpecGroups = new Set(Object.keys(win.CompanionConfigEditors?.spec || {}));
const configEditorDedicatedExclusions = new Set(["proactive.contact", "memory", "role.state", "relationship_profile"]);
let gate6CheckedEntries = 0;

const tuningCatalogKeys = new Set((catalog.performance_tuning || []).map(item => item && item.key).filter(Boolean));
const byField = new Set(entries.map(r => r.entry.field));
const bySchemaPath = new Set(entries.flatMap(r => [r.entry.field, ...(Array.isArray(r.schemaPaths) ? r.schemaPaths : [])]));
const byGroup = new Map();
const seenGroupField = new Set();

for (const r of entries) {
  const g = r.entry.group || "";
  const field = r.entry.field || "";
  const loc = r.location;
  if (!byGroup.has(g)) byGroup.set(g, []);
  byGroup.get(g).push(r);

  if (!loc || !loc.next || !loc.tab) {
    errors.push(`Broken location for ${g}.${field}`);
    continue;
  }

  /* Blind spot 3: Zero duplicate (group, field) pairs */
  const gfKey = `${g}\0${field}`;
  if (seenGroupField.has(gfKey)) {
    errors.push(`Duplicate searchable entry for ${g}.${field}`);
  }
  seenGroupField.add(gfKey);

  /* Blind spot 1: Every entry must resolve to a concrete visible container/handler */
  const hasConcreteTarget = Boolean(
    loc.root || loc.workspaceFocus || loc.nativeExtension || loc.stateKind || loc.identitySettings || loc.roomEditor
  );
  if (!hasConcreteTarget) {
    errors.push(`Rootless/silent-fail route for ${g}.${field}: ${JSON.stringify(loc)}`);
  }

  if (loc.root) {
    if (loc.root.startsWith("#")) {
      const rootId = loc.root.slice(1);
      if (!allDomIds.has(rootId)) {
        errors.push(`Target root ${loc.root} not found in rendered DOM for ${g}.${field}`);
      }
      if (loc.perceptionTab) {
        const [zoneId, subpanelId = ""] = String(loc.perceptionTab).split(":", 2);
        const pageKey = perceptionZoneToPage.get(zoneId);
        const pageIds = pageKey ? perceptionPageIds.get(pageKey) : null;
        if (!pageIds) {
          errors.push(`Unknown perceptionTab "${loc.perceptionTab}" for ${g}.${field}`);
        } else {
          if (subpanelId && !pageIds.has(subpanelId)) {
            errors.push(`Perception subpanel #${subpanelId} not inside ${pageKey} for ${g}.${field}`);
          }
          if (!pageIds.has(rootId)) {
            errors.push(`Hidden-container mismatch: ${loc.root} is NOT inside perception page "${pageKey}" (from ${loc.perceptionTab}) for ${g}.${field}`);
          }
        }
      }
      if (loc.tab === "data" && loc.subtab && dataSubtabIds.has(loc.subtab)) {
        if (!dataSubtabIds.get(loc.subtab).has(rootId)) {
          errors.push(`Subtab mismatch: ${loc.root} is NOT rendered in data/${loc.subtab} for ${g}.${field}`);
        }
      }
      if (loc.expressionModule && expressionPanelIds.has(loc.expressionModule)) {
        const panelIds = expressionPanelIds.get(loc.expressionModule);
        const reparentedReplyOk = rootId === "replyWorkspace" && (
          panelIds.has("expressionReplyHost")
          || panelIds.has("expressionVoiceReplyHost")
          || panelIds.has("expressionPlatformReplyHost")
        );
        if (!panelIds.has(rootId) && rootId !== `expression-panel-${loc.expressionModule}` && !reparentedReplyOk) {
          errors.push(`Expression panel mismatch: ${loc.root} is NOT inside expression-panel-${loc.expressionModule} for ${g}.${field}`);
        }
      }
      if (loc.outputTab && outputPanelIds.has(loc.outputTab)) {
        const panelIds = outputPanelIds.get(loc.outputTab);
        const reparentedImageOutputOk = rootId === "imageOutputWorkspace" && (
          panelIds.has("outputTriggerPreferences") || panelIds.has("outputPromptHost")
        );
        if (!panelIds.has(rootId) && !reparentedImageOutputOk) {
          errors.push(`Output panel mismatch: ${loc.root} is NOT inside output-panel-${loc.outputTab} for ${g}.${field}`);
        }
      }
      if (loc.modelsTab && !VALID_MODELS_TABS.has(loc.modelsTab)) {
        errors.push(`Invalid modelsTab "${loc.modelsTab}" for ${g}.${field}`);
      }
      if (loc.modelsSub && !VALID_MODELS_SUBS.has(loc.modelsSub)) {
        errors.push(`Invalid modelsSub "${loc.modelsSub}" for ${g}.${field}`);
      }
      if (loc.modelsPolMode && !VALID_MODELS_POL_MODES.has(loc.modelsPolMode)) {
        errors.push(`Invalid modelsPolMode "${loc.modelsPolMode}" for ${g}.${field}`);
      }
      if (loc.tab === "maintenance" && loc.subtab && !VALID_MAINT_SUBTABS.has(loc.subtab)) {
        errors.push(`Invalid maintenance subtab "${loc.subtab}" for ${g}.${field}`);
      }
    } else if (loc.root.startsWith(".")) {
      const cls = loc.root.slice(1);
      if (!allDomClasses.has(cls)) {
        errors.push(`Target root class ${loc.root} not found in rendered DOM for ${g}.${field}`);
      }
    }
  }

  /* Gate 6: Bi-directional Subtab/Module Route Consistency across EVERY searchableConfigEntries() item */
  gate6CheckedEntries += 1;
  if (g === "conversation.presentation" && replyModSections) {
    const expectedRoute = win.CompanionReplyPage.sectionRouteFor(r.entry.section);
    if (!expectedRoute) {
      errors.push(`Gate 6: conversation.presentation.${field} section "${r.entry.section}" has no SSOT route in CompanionReplyPage.sectionRouteFor()`);
    } else {
      for (const prop of ["tab", "root", "expressionModule", "decisionView", "understandingTab"]) {
        if ((loc[prop] || "") !== (expectedRoute[prop] || "")) {
          errors.push(`Gate 6 route mismatch for ${g}.${field} (section=${r.entry.section}): loc.${prop}=${JSON.stringify(loc[prop])} !== SSOT ${JSON.stringify(expectedRoute[prop])}`);
        }
      }
      if (loc.expressionModule) {
        const owned = replyModSections.expressionModuleSections[loc.expressionModule] || [];
        if (!owned.includes(r.entry.section)) {
          errors.push(`Gate 6 bi-directional expressionModule mismatch: ${g}.${field} section "${r.entry.section}" is NOT rendered in ${loc.expressionModule}`);
        }
      }
      if (loc.decisionView) {
        const owned = replyModSections.decisionViewSections[loc.decisionView] || [];
        if (!owned.includes(r.entry.section)) {
          errors.push(`Gate 6 bi-directional decisionView mismatch: ${g}.${field} section "${r.entry.section}" is NOT rendered in decisionView=${loc.decisionView}`);
        }
      }
      if (loc.understandingTab) {
        const owned = replyModSections.perceptionModuleSections[loc.understandingTab] || [];
        if (!owned.includes(r.entry.section)) {
          errors.push(`Gate 6 bi-directional understandingTab mismatch: ${g}.${field} section "${r.entry.section}" is NOT rendered in understandingTab=${loc.understandingTab}`);
        }
      }
    }
  }
  if (g === "proactive.contact") {
    const expectedView = win.CompanionContactPage?.viewForField?.(field, r.entry.section);
    if (!loc.contactView || loc.contactView !== expectedView || !VALID_CONTACT_VIEWS.has(loc.contactView)) {
      errors.push(`Gate 6 contactView mismatch for ${g}.${field}: got "${loc.contactView}", expected "${expectedView}"`);
    }
  }
  if (g === "conversation.perception") {
    const expectedNative = win.CompanionNativePerceptionPage?.routeForField?.(field, r.entry.section);
    if (!expectedNative || loc.root !== expectedNative.root || loc.perceptionTab !== expectedNative.perceptionTab) {
      errors.push(`Gate 6 native perception route mismatch for ${g}.${field}: got ${JSON.stringify({root: loc.root, perceptionTab: loc.perceptionTab})}, expected ${JSON.stringify(expectedNative)}`);
    }
  }
  if (loc.decisionView) {
    if (!VALID_DECISION_VIEWS.has(loc.decisionView)) {
      errors.push(`Gate 6 invalid decisionView "${loc.decisionView}" for ${g}.${field}`);
    } else if (loc.root && loc.root.startsWith("#")) {
      const rootId = loc.root.slice(1);
      const allowedRoots = decisionViewAllowedRoots[loc.decisionView];
      if (allowedRoots && !allowedRoots.has(rootId)) {
        errors.push(`Gate 6 decisionView root mismatch: ${loc.root} is NOT mounted in decisionView="${loc.decisionView}" for ${g}.${field}`);
      }
    }
  }
  if (loc.understandingTab) {
    if (!VALID_UNDERSTANDING_TABS.has(loc.understandingTab)) {
      errors.push(`Gate 6 invalid understandingTab "${loc.understandingTab}" for ${g}.${field}`);
    } else if (loc.root && loc.root.startsWith("#")) {
      const rootId = loc.root.slice(1);
      const allowedRoots = understandingTabAllowedRoots[loc.understandingTab];
      if (allowedRoots && !allowedRoots.has(rootId)) {
        errors.push(`Gate 6 understandingTab root mismatch: ${loc.root} is NOT mounted in understandingTab="${loc.understandingTab}" for ${g}.${field}`);
      }
    }
  }
  if (loc.contactView && !VALID_CONTACT_VIEWS.has(loc.contactView)) {
    errors.push(`Gate 6 invalid contactView "${loc.contactView}" for ${g}.${field}`);
  }
  if (configSpecGroups.has(g) && !configEditorDedicatedExclusions.has(g) && loc.root && loc.root.startsWith("#")) {
    const rootId = loc.root.slice(1);
    const mountedRoots = mountedGroupToRoots.get(g);
    if (!mountedRoots || !mountedRoots.has(rootId)) {
      errors.push(`Gate 6 unmounted config-editor root: ${loc.root} is not mounted for group "${g}" via configEditors() or mountConfigEditor() (field=${field})`);
    }
  }

  /* Blind spot 2: No plugin_config.* entry may pass a raw dotted field to waitAndFocusTarget without selector/targetField/workspaceFocus */
  if (g.startsWith("plugin_config.") && field.includes(".") && !loc.selector && !loc.targetField && !loc.workspaceFocus) {
    errors.push(`Unresolved dotted plugin_config field (will 4s-timeout): ${g}.${field}`);
  }

  /* Verify static attribute selectors referenced by entries actually exist in page JS sources */
  if (typeof loc.selector === "string" && loc.selector) {
    const selectorParts = vm.runInContext(`splitCssSelectorList(${JSON.stringify(loc.selector)})`, ctx);
    if (selectorParts.length > 1 && loc.root && selectorParts[0] === loc.root) {
      errors.push(`Comma-selector ancestor trap: ${g}.${field} lists root container "${loc.root}" first before trailing selectors (${loc.selector})`);
    }
    const firstPart = (selectorParts[0] || loc.selector.split(",")[0]).trim();
    const dataAttrMatch = firstPart.match(/^\[(data-[a-z0-9-]+)(?:="([^"]+)")?\]$/i);
    if (dataAttrMatch) {
      const [, attrName, attrVal] = dataAttrMatch;
      if (!allPageJsCorpus.includes(attrName)) {
        errors.push(`Selector attribute [${attrName}] not found in cottage JS sources for ${g}.${field}`);
      } else if (attrVal && attrName === "data-tuning-field") {
        if (!tuningCatalogKeys.has(attrVal)) {
          errors.push(`Selector value "${attrVal}" for [data-tuning-field] not found in catalog.performance_tuning for ${g}.${field}`);
        }
      } else if (attrVal && !allPageJsCorpus.includes(attrVal)) {
        errors.push(`Selector value "${attrVal}" for [${attrName}] not found in cottage JS sources for ${g}.${field}`);
      }
    }
    const nameAttrMatch = firstPart.match(/^(?:input|select|textarea)?\[name="([^"]+)"\]$/i);
    if (nameAttrMatch) {
      const nameVal = nameAttrMatch[1];
      if (!allPageJsCorpus.includes(`name="${nameVal}"`) && !allPageJsCorpus.includes(`name='${nameVal}'`)) {
        errors.push(`Selector [name="${nameVal}"] not found in cottage JS sources for ${g}.${field}`);
      }
    }
  }
}

/* 1. Every _conf_schema.json visible leaf must be searchable (standalone or merged into canonical cottage entry) */
for (const item of catalog.plugin_config || []) {
  if (!bySchemaPath.has(item.path)) {
    errors.push(`Missing _conf_schema.json key in searchable entries: ${item.path}`);
  }
}

/* 1b. Canonical cottage-owned plugin_config sections must be deduplicated, never duplicated */
for (const forbiddenDupGroup of ["plugin_config.segmentation", "plugin_config.poke", "plugin_config.private_debounce_semantic"]) {
  if (byGroup.has(forbiddenDupGroup)) {
    errors.push(`Duplicate plugin_config group was not deduplicated: ${forbiddenDupGroup}`);
  }
}

/* 1c. role.state must have zero duplicate field keys */
const roleStateFields = (byGroup.get("role.state") || []).map(r => r.entry.field);
if (roleStateFields.length !== new Set(roleStateFields).size) {
  errors.push(`Duplicate field keys remain in role.state (${roleStateFields.length} vs ${new Set(roleStateFields).size})`);
}

/* 1d. Every backend catalog.performance_tuning item must be wired & searchable */
for (const item of catalog.performance_tuning || []) {
  if (!byField.has(item.key)) {
    errors.push(`Unconsumed catalog.performance_tuning entry: ${item.key}`);
  }
}

/* 2. Every native extension field across all 4 extensions must be searchable */
for (const ext of catalog.native_extensions || []) {
  const extEntries = new Set((byGroup.get(`native_ext.${ext.id}`) || []).map(r => r.entry.field));
  for (const item of ext.items || []) {
    if (!extEntries.has(item.path)) {
      errors.push(`Missing native extension field: ${ext.id}.${item.path}`);
    }
  }
}

/* 3. Every backend model task must be searchable under models.task */
const taskFields = new Set((byGroup.get("models.task") || []).map(r => r.entry.field));
for (const task of catalog.model_tasks || []) {
  if (!taskFields.has(task.kind)) {
    errors.push(`Missing model task in searchable entries: ${task.kind}`);
  }
}

/* 4. Required UI surface groups must all be present */
const requiredGroups = [
  "setup.guide",
  "host.workspace",
  "models.task",
  "models.tab",
  "appearance.page",
  "storage.page",
  "tuning.page",
  "backup.page",
  "huawei.health",
  "weather.source",
  "room.editor",
  "semantic.page",
  "self.review",
  "behavior.page",
  "plugin_config.service_balance",
  "plugin_config.weather",
  "plugin_config.storage",
  "plugin_config.news",
  "plugin_config.qq_pre_reply_reaction",
  "plugin_config.qzone_credential_watch",
];
for (const group of requiredGroups) {
  if (!byGroup.has(group) || byGroup.get(group).length === 0) {
    errors.push(`Required search surface missing: ${group}`);
  }
}

/* 5. Permanent structural immunization gate:
 *    EVERY sidebar nav tab, life tab, perception-detail-* single-item panel,
 *    output/expression/understanding/models/data/learning/governance/contact sub-tab
 *    must be reachable through searchIndex or searchableConfigEntries(). */
const learningSubtabs = new Set(
  searchIndex
    .filter(item => item[3] === "manage" && item[4] === "learning")
    .map(item => (item[5] && item[5].subtab) || "overview")
);
for (const expected of ["overview", "strategy", "review", "chain", "expression", "behavior", "semantic", "reflection"]) {
  if (!learningSubtabs.has(expected)) {
    errors.push(`Missing learning sub-tab in searchIndex: ${expected}`);
  }
}
const manageTabIds = vm.runInContext("manageTabs.map(t => t[0])", ctx);
const indexedManageTabs = new Set(searchIndex.filter(item => item[3] === "manage").map(item => item[4]));
for (const tabId of manageTabIds) {
  if (!indexedManageTabs.has(tabId)) {
    errors.push(`Sidebar manageTab "${tabId}" is missing from searchIndex`);
  }
}
const indexedLifeTabs = new Set(searchIndex.filter(item => item[3] === "life").map(item => item[4]));
for (const lifeTab of ["home", "state", "diary"]) {
  if (!indexedLifeTabs.has(lifeTab)) {
    errors.push(`Life nav tab "${lifeTab}" is missing from searchIndex`);
  }
}

const coveredPercPanels = new Set();
const coveredOutTabs = new Set();
const coveredExprModules = new Set();
const coveredUndTabs = new Set();
const coveredContactViews = new Set();
const coveredModelsTabs = new Set();
const coveredDataSubtabs = new Set();
const coveredGovPanes = new Set();
for (const item of searchIndex) {
  const [, , , , tab, opts = {}] = item;
  if (opts.perceptionTab) { const p = String(opts.perceptionTab).split(":")[1]; if (p) coveredPercPanels.add(p); }
  if (opts.outputTab) coveredOutTabs.add(opts.outputTab);
  if (opts.understandingTab) coveredUndTabs.add(opts.understandingTab);
  if (opts.contactView) coveredContactViews.add(opts.contactView);
  if (tab === "models") coveredModelsTabs.add(opts.modelsTab || opts.subtab || "fn");
  if (tab === "data") coveredDataSubtabs.add(opts.subtab || "storage");
  if (tab === "governance") coveredGovPanes.add(opts.subtab || "profile");
}
for (const r of entries) {
  const loc = r.location || {};
  if (loc.perceptionTab) { const p = String(loc.perceptionTab).split(":")[1]; if (p) coveredPercPanels.add(p); }
  if (loc.outputTab) coveredOutTabs.add(loc.outputTab);
  if (loc.expressionModule) coveredExprModules.add(loc.expressionModule);
  if (loc.understandingTab) coveredUndTabs.add(loc.understandingTab);
  if (loc.contactView) coveredContactViews.add(loc.contactView);
  if (loc.tab === "models") coveredModelsTabs.add(loc.modelsTab || loc.subtab || "fn");
  if (loc.tab === "data") coveredDataSubtabs.add(loc.subtab || "storage");
  if (loc.tab === "governance") coveredGovPanes.add(loc.subtab || "profile");
}
for (const panelId of [...perceptionHtml.matchAll(/id="(perception-detail-[a-z0-9-]+)"/g)].map(m => m[1])) {
  if (!coveredPercPanels.has(panelId)) {
    errors.push(`Uncovered perception single-item panel (no search entry routes to it): #${panelId}`);
  }
}
for (const outId of outputPanelIds.keys()) {
  if (!coveredOutTabs.has(outId)) {
    errors.push(`Uncovered output sub-tab (no search entry routes to it): ${outId}`);
  }
}
for (const exprId of expressionPanelIds.keys()) {
  if (!coveredExprModules.has(exprId)) {
    errors.push(`Uncovered expression module (no search entry routes to it): ${exprId}`);
  }
}
for (const undId of [...new Set([...understandingHtml.matchAll(/data-understanding-tab="([a-z0-9-]+)"/g)].map(m => m[1]))]) {
  if (!coveredUndTabs.has(undId)) {
    errors.push(`Uncovered understanding sub-tab (no search entry routes to it): ${undId}`);
  }
}
for (const mTab of ["fn", "voice", "image", "search", "pricing", "quota", "laya"]) {
  if (!coveredModelsTabs.has(mTab)) errors.push(`Uncovered models sub-tab: ${mTab}`);
}
for (const dSub of ["storage", "tuning", "backup", "migration", "port", "layers"]) {
  if (!coveredDataSubtabs.has(dSub)) errors.push(`Uncovered data sub-tab: ${dSub}`);
}
for (const gPane of ["profile", "relationship", "questionnaire", "knowledge"]) {
  if (!coveredGovPanes.has(gPane)) errors.push(`Uncovered governance pane: ${gPane}`);
}
for (const cView of ["dial", "purposes", "morning", "budgets", "gates", "sources", "materials"]) {
  if (!coveredContactViews.has(cView)) errors.push(`Uncovered contact workbench view: ${cView}`);
}

/* 6. Fuzzy / Synonym / Pinyin (including ü→u) / Alias / Restored-section / Redesigned-surface recall verification */
const probes = [
  { q: "陪伴通用模型", expectField: "model.provider_id" },
  { q: "共享启动模型", expectField: "model.provider_id" },
  { q: "插件任务模型 Provider", expectField: "model.provider_id" },
  { q: "pbtymx", expectField: "model.provider_id" },
  { q: "陪伴统用模型", expectField: "model.provider_id" },
  { q: "全局备用模型", expectField: "model.fallback_provider_id" },
  { q: "倍用模型", expectField: "model.fallback_provider_id" },
  { q: "beiyong", expectField: "model.fallback_provider_id" },
  { q: "ComfyUI", expectField: "image_generation_providers" },
  { q: "华为健康", expectField: "huawei_health_sync" },
  { q: "和风天气", expectField: "weather_source_provider" },
  { q: "额度看板", expectField: "model_quota_dashboard" },
  { q: "edkb", expectField: "model_quota_dashboard" },
  { q: "指定主站", expectField: "quota_awareness_primary_station" },
  { q: "主站", expectField: "quota_awareness_primary_station" },
  { q: "zhuzhan", expectField: "quota_awareness_primary_station" },
  { q: "极简", expectField: "performance_tuning_profile" },
  { q: "NewAPI 地址", expectField: "service_balance.url" },
  { q: "余额管理令牌", expectField: "service_balance.api_key" },
  { q: "余额脚本", expectField: "service_balance.advanced_script" },
  { q: "备份保留天数", expectField: "storage.retention_days", expectRoot: "#storageWorkspace" },
  { q: "zhenglicelue", expectPage: "整理策略" },
  { q: "布置房间", expectPage: "布置房间" },
  { q: "家具摆放", expectField: "room_house_style" },
  /* Redesigned & high-frequency Companion surfaces */
  { q: "QQ 空间", expectPage: "行动" },
  { q: "能力开关", expectField: "qzone_capability_switches" },
  { q: "频控与主题策略", expectField: "qzone_rate_topic_policy" },
  { q: "强度档位", expectField: "proactive_intensity_preset" },
  { q: "qddw", expectField: "proactive_intensity_preset" },
  { q: "感知仪表盘", expectPage: "感知" },
  { q: "gzybp", expectPage: "感知" },
  { q: "外部资讯", expectPage: "外部资讯" },
  { q: "日期与历法", expectPage: "日期与历法" },
  { q: "语音模型", expectPage: "语音模型" },
  { q: "订阅余量", expectField: "model_quota_dashboard" },
  { q: "订阅窗口", expectField: "model_quota_dashboard" },
  { q: "事实治理", expectPage: "事实治理" },
  { q: "sszl", expectPage: "事实治理" },
  { q: "日程细化", expectField: "planning_refine_minutes" },
  { q: "rcxh", expectField: "planning_refine_minutes" },
  { q: "连续接话置信阈值", expectField: "followup_confidence_threshold", expectRoot: "#layaControlCenter" },
  { q: "产出图库", expectPage: "产出图库" },
  { q: "主动检视", expectPage: "主动检视" },
  { q: "zdjs", expectPage: "主动检视" },
  { q: "系统提示词", expectPage: "系统提示词" },
  { q: "提示词预览", expectPage: "系统提示词" },
  /* Newly indexed 7.5.4 surfaces (#1123 private_reply_decision, maintenance subtabs, colloquial & homophone recall) */
  { q: "私聊接话判断", expectField: "private_reply_decision_enabled" },
  { q: "等待与静默的最低置信度", expectField: "private_reply_decision_min_confidence" },
  { q: "回复效率与阶段观测", expectPage: "回复效率与阶段观测" },
  { q: "运行日志", expectPage: "运行日志" },
  { q: "缓存诊断", expectPage: "缓存诊断" },
  { q: "设置层管理", expectPage: "设置层管理" },
  { q: "阶段观测", expectAnyField: ["maintenance_stage_p50_latency"] },
  { q: "一键缓存体检", expectAnyField: ["maintenance_token_cache_dashboard"] },
  { q: "Token 仪表盘", expectAnyField: ["maintenance_token_cache_dashboard"] },
  { q: "模型替换策略", expectAnyField: ["models_replacement_policy"] },
  { q: "失效模型替换", expectAnyField: ["models_stale_health_replace"] },
  { q: "角色档案导入导出", expectAnyField: ["role_profile_import_export"] },
  { q: "放大辅助文字", expectAnyField: ["appearance_large_text"] },
  { q: "QQ 回复前表情", expectAnyField: ["qq_pre_reply_reaction.enabled", "qq_pre_reply_reaction.picker_mode", "qq_pre_reply_reaction.emoji_id"] },
  { q: "声图", expectAnyField: ["image_generation_providers", "image_gen_endpoints", "trigger_mode"] },
  { q: "语因", expectAnyField: ["voice_channel_overrides", "voice_conversion_scope", "tts_providers", "voice_enabled", "voice_trigger_mode"] },
  { q: "防豆", expectAnyField: ["private_debounce_enabled", "private_debounce_semantic_mode", "private_debounce_min_ms"] },
  { q: "节加日", expectAnyField: ["holiday_enabled", "holiday_country"] },
  /* Newly merged v7.5.5 surfaces (#1142 affect/worldview, #1146 multi-slot wardrobe, #1149 ComfyUI idle VRAM free, #1153 Laya control center & sandbox, #1155 delivery audit ledger) */
  { q: "世界观时代适配", expectField: "worldview_adaptation" },
  { q: "内心独白声线", expectField: "persona_inner_voice_prompt" },
  { q: "互动情绪温度", expectField: "affect_enabled" },
  { q: "关系里程碑", expectField: "show_milestone" },
  { q: "多槽位衣柜", expectAnyField: ["materials_daily_outfit", "materials_base_identity_ref"] },
  { q: "ComfyUI 释放显存", expectField: "comfyui_idle_unload_seconds" },
  { q: "Laya 控制中心", expectField: "laya_control_center" },
  { q: "试测一句话", expectField: "laya_health_pulse_and_sandbox" },
  { q: "投递状态审计账本", expectPage: "投递状态审计账本" },
  { q: "投递账本", expectAnyField: ["maintenance_delivery_audit_ledger"] },
  { q: "关闭 3D", expectField: "appearance_lite_room_3d" },
  { q: "群聊防抖", expectAnyField: ["group_debounce_enabled", "group_debounce_preset"] },
  { q: "群防抖", expectAnyField: ["group_debounce_enabled", "group_debounce_preset"] },
  { q: "刷屏大群", expectAnyField: ["group_debounce_preset", "group_burst_enabled", "group_burst_merge_scope"] },
  { q: "群聊睡眠静默", expectField: "sleep_mute_group_enabled" },
  { q: "睡着屏蔽群聊", expectField: "sleep_mute_group_enabled" },
  { q: "角色统一时区", expectField: "planning_timezone" },
  { q: "作息独立时区", expectField: "sleep_timezone" },
  { q: "免打扰独立时区", expectField: "quiet_timezone" },
  { q: "历法时区", expectField: "calendar_timezone" },
  { q: "睡到醒再补看", expectField: "rest_sleep_action" },
  { q: "每日日程密度", expectField: "planning_density" },
  { q: "第一人称体感短语", expectField: "state_projection_style" },
  { q: "防学过头", expectField: "style_review_enabled" },
  { q: "关闭画图", expectField: "chat_image_enabled" },
  { q: "成图质检", expectField: "inspect_generated_image" },
  /* Mobile Gateway V2 QR pairing & paired devices */
  { q: "二维码", expectField: "mobile_qr_pairing" },
  { q: "扫码", expectField: "mobile_qr_pairing" },
  { q: "扫码配对", expectField: "mobile_qr_pairing" },
  { q: "二维码配对", expectField: "mobile_qr_pairing" },
  { q: "已配对设备", expectField: "mobile_paired_devices" },
  { q: "图片防抖", expectAnyField: ["private_debounce_image_enabled", "private_debounce_image_mode", "private_debounce_image_wait_ms"] },
  { q: "无限图片防抖", expectField: "private_debounce_image_mode" },
  { q: "文本消息防抖", expectField: "private_debounce_text_enabled" },
];
for (const probe of probes) {
  const hits = rankedSearchResults(probe.q);
  const top5 = hits.slice(0, probe.expectAnyField ? 5 : 3);
  const matched = probe.expectPage
    ? top5.some(h => h.kind === "page" && h.data[0] === probe.expectPage)
    : probe.expectAnyField
      ? top5.some(h => h.kind === "setting" && probe.expectAnyField.includes(h.entry.field))
      : top5.some(h => h.kind === "setting" && h.entry.field === probe.expectField
        && (!probe.expectRoot || h.location?.root === probe.expectRoot));
  if (!matched) {
    errors.push(
      `Probe failed for "${probe.q}": expected ${probe.expectPage ? `page:${probe.expectPage}` : (probe.expectAnyField ? probe.expectAnyField.join("|") : probe.expectField)} in top ${top5.length}, got ${JSON.stringify(
        top5.map(h => (h.kind === "setting" ? `${h.entry.field}(${h.score})` : `page:${h.data[0]}(${h.score})`))
      )}`
    );
  }
}

/* 6b. Pinyin ü→u accuracy gate (celue / guolu / beilu / nuxing) */
const engine = win.CompanionSearchEngine;
for (const [text, query] of [
  ["整理策略", "celue"],
  ["整理策略", "zhenglicelue"],
  ["内容过滤", "guolu"],
  ["倍率", "beilu"],
  ["女性", "nuxing"],
  ["倍率", "beilv"],
  ["策略", "celve"],
]) {
  const py = engine.toPinyin(text);
  const score = engine.matchPinyinMeta(py, query);
  if (score < 0.72) {
    errors.push(`Pinyin ü→u regression: "${query}" failed to match "${text}" (score=${score})`);
  }
}
const celueHits = rankedSearchResults("celue").slice(0, 5);
if (!celueHits.some(h => (h.kind === "page" ? h.data[0] : h.entry.label).includes("策略"))) {
  errors.push(`Live search for "celue" did not rank any 策略 entry in top 5: ${JSON.stringify(celueHits.map(h => h.kind === "page" ? h.data[0] : h.entry.label))}`);
}
const guoluHits = rankedSearchResults("guolu").slice(0, 5);
if (!guoluHits.some(h => {
  const txt = h.kind === "page" ? `${h.data[0]} ${h.data[1]}` : `${h.entry.label} ${h.entry.help}`;
  return txt.includes("过滤");
})) {
  errors.push(`Live search for "guolu" did not rank any 过滤 entry in top 5: ${JSON.stringify(guoluHits.map(h => h.kind === "page" ? h.data[0] : h.entry.label))}`);
}

/* Gate 7: Collapsible & Cross-Section Dependency Jump Integrity across all 3 tiers (core / advanced / expert) */
const tiersApi = win.CompanionConfigTiers;
const wbApi = win.CompanionWorkbench;
const penetratorApi = win.CompanionSearchPenetrator;
const TIERS_TO_VERIFY = ["core", "advanced", "expert"];
let gate7CollapsibleChecked = 0;
let gate7DependencyChecked = 0;

if (!tiersApi || !wbApi || typeof wbApi.openCollapsibleGroup !== "function" || !penetratorApi) {
  errors.push("Gate 7: CompanionConfigTiers / CompanionWorkbench.openCollapsibleGroup / CompanionSearchPenetrator required");
} else {
  const realReplyCollapsible = (win.CompanionReplyPage?.collapsibleGroupIds?.() || []).map(sec => ({
    group: "conversation.presentation",
    section: sec,
  }));
  const realCfgCollapsible = win.CompanionConfigEditors?.collapsibleGroupIds?.() || [];
  const collapsibleTargets = [...realReplyCollapsible, ...realCfgCollapsible];

  /* 7a-1: Verify every declared collapsible: true group resolves to its owning subtab & penetrates across all 3 tiers */
  for (const item of collapsibleTargets) {
    const matchingEntries = entries.filter(r => r.entry.group === item.group && r.entry.section === item.section);
    if (!matchingEntries.length) {
      errors.push(`Gate 7: collapsible group ${item.group}.${item.section} has 0 searchable entries`);
      continue;
    }
    for (const tier of TIERS_TO_VERIFY) {
      tiersApi._resetForTest();
      tiersApi.setTier(tier);
      const sample = matchingEntries[0];
      const loc = sample.location;
      if (!loc || !loc.tab || !loc.root) {
        errors.push(`Gate 7 (${tier}): collapsible group ${item.group}.${item.section} missing target location`);
        continue;
      }
      penetratorApi.revealSetting(sample.entry, loc);
      const fieldTier = tiersApi.classifyField({
        group: sample.entry.group,
        section: sample.entry.section,
        field: loc.targetField || sample.entry.field,
        navTab: loc.tab,
      });
      if (tiersApi.tierRank(fieldTier) > tiersApi.tierRank(tier)) {
        const ok = tiersApi.isPenetrated({
          group: sample.entry.group,
          section: sample.entry.section,
          field: loc.targetField || sample.entry.field,
          tab: loc.tab,
        });
        if (!ok) {
          errors.push(`Gate 7 (${tier}): collapsible entry ${item.group}.${sample.entry.field} failed tier penetration`);
        }
      }
    }
    gate7CollapsibleChecked += 1;
  }

  /* 7a-2: Live workbench simulation verifying openCollapsibleGroup persists across async adopt/paint re-renders in all 3 tiers */
  const synthGroupIds = collapsibleTargets.length
    ? collapsibleTargets.map(c => c.section)
    : ["_audit_collapsible"];
  for (const tier of TIERS_TO_VERIFY) {
    tiersApi._resetForTest();
    tiersApi.setTier(tier);
    const detailsStubs = new Map();
    const makeMockRoot = () => ({
      isConnected: true,
      innerHTML: "",
      addEventListener() {},
      removeEventListener() {},
      contains: () => true,
      closest: () => null,
      querySelector(sel) {
        const m = String(sel || "").match(/details\[data-wb-group="([^"]+)"\]/);
        if (m) {
          if (!detailsStubs.has(m[1])) {
            detailsStubs.set(m[1], { tagName: "DETAILS", open: false, dataset: { wbGroup: m[1] } });
          }
          return detailsStubs.get(m[1]);
        }
        return null;
      },
      querySelectorAll: () => [],
    });
    const hostNode = makeMockRoot();
    /* Use real core field (voice_enabled) + expert field (voice_extra_prompt) under conversation.presentation
       so the collapsible card renders natively in core/advanced/expert without penetration, verifying
       starts-collapsed -> openCollapsibleGroup -> survives async adopt/paint re-render across all 3 tiers. */
    const firstId = synthGroupIds[0];
    const sectionsDef = [{
      id: firstId,
      title: "折叠分组审计",
      collapsible: true,
      openWhenField: "voice_enabled",
      fields: ["voice_enabled", "voice_extra_prompt"],
    }];
    const fieldsPayload = {
      voice_enabled: { kind: "bool", value: false, default: false, editable: ["role"] },
      voice_extra_prompt: { kind: "text", value: "", default: "", editable: ["role"] },
    };
    const settingsPayload = { voice_enabled: false, voice_extra_prompt: "" };
    const labelsDef = { voice_enabled: "启用语音朗读", voice_extra_prompt: "语音表达偏好" };
    const visDef = { voice_extra_prompt: { voice_enabled: true } };
    const inst = wbApi.create({
      group: "conversation.presentation",
      title: "审计折叠工作台",
      labels: labelsDef,
      sections: sectionsDef,
      navigationLimit: 0,
      visibility: visDef,
      order: Object.keys(fieldsPayload),
      endpoint: "/astrbot_plugin_private_companion/audit",
      mount: () => hostNode,
    });
    inst.state.status = { scope: "role", layers: ["role"], fields: fieldsPayload, settings: settingsPayload, edit_token: "a".repeat(64) };
    inst.state.base = { ...settingsPayload };
    inst.state.draft = { ...settingsPayload };
    inst.state.container = {
      group: "conversation.presentation",
      title: "审计折叠工作台",
      order: Object.keys(fieldsPayload),
      fields: Object.fromEntries(Object.entries(fieldsPayload).map(([k, v]) => [k, { ...v, name: k, label: labelsDef[k], editable: ["role"], visibleWhen: visDef[k] || null }])),
      layers: ["role"],
      groups: sectionsDef.map(s => ({ ...s, defaultOpen: false })),
      navigationLimit: 0,
      writeLayer: "role",
    };
    inst.attach();
    const initialTag = hostNode.innerHTML.match(new RegExp(`<details[^>]*data-wb-group="${firstId}"[^>]*>`));
    if (!initialTag || /\sopen\b/.test(initialTag[0])) {
      errors.push(`Gate 7 (${tier}): collapsible group "${firstId}" should start collapsed when toggle is off`);
    }
    const opened = wbApi.openCollapsibleGroup(firstId, hostNode);
    if (!opened || inst.state.collapsibleOpen[firstId] !== true) {
      errors.push(`Gate 7 (${tier}): openCollapsibleGroup("${firstId}") failed to persist state.collapsibleOpen`);
    }
    /* Simulate async adopt/refresh re-render */
    inst.attach();
    const afterTag = hostNode.innerHTML.match(new RegExp(`<details[^>]*data-wb-group="${firstId}"[^>]*>`));
    if (!afterTag || !/\sopen\b/.test(afterTag[0])) {
      errors.push(`Gate 7 (${tier}): collapsible group "${firstId}" snapped shut after async re-render!`);
    }
    /* Also verify expert child penetration inside collapsible group */
    if (tier !== "expert") {
      tiersApi.penetrate({ group: "conversation.presentation", section: firstId, field: "voice_extra_prompt" });
      inst.attach();
      if (!hostNode.innerHTML.includes('data-wb-field="voice_extra_prompt"')) {
        errors.push(`Gate 7 (${tier}): penetrated expert child inside collapsible group "${firstId}" failed to render`);
      }
    }
    inst.unmount();
  }
  if (!collapsibleTargets.length) gate7CollapsibleChecked = 1;

  /* 7b: Every visibleWhen dependency field (including cross-section & multi-hop chains) penetrates its entire parent chain across all 3 tiers */
  const depTestItems = [];
  const replyVisRules = win.CompanionReplyPage?.visibilityRules?.() || {};
  for (const field of Object.keys(replyVisRules)) {
    const entry = entries.find(r => r.entry.group === "conversation.presentation" && r.entry.field === field);
    if (entry) depTestItems.push(entry);
  }
  for (const [grp, def] of Object.entries(win.CompanionConfigEditors?.spec || {})) {
    for (const field of Object.keys(def.visibility || {})) {
      const entry = entries.find(r => r.entry.group === grp && r.entry.field === field);
      if (entry) depTestItems.push(entry);
    }
  }
  for (const item of depTestItems) {
    gate7DependencyChecked += 1;
    const chain = penetratorApi.collectDependencyChain(item.entry.field, item.entry.group, 5);
    if (!chain.length) {
      errors.push(`Gate 7: visibleWhen field ${item.entry.group}.${item.entry.field} produced empty dependency chain`);
      continue;
    }
    for (const tier of TIERS_TO_VERIFY) {
      tiersApi._resetForTest();
      tiersApi.setTier(tier);
      const tierRankVal = tiersApi.tierRank(tier);
      penetratorApi.revealSetting(item.entry, item.location);
      for (const parent of chain) {
        const parentLoc = vm.runInContext(
          `resolveSettingTarget(${JSON.stringify({ group: parent.group, section: parent.section, field: parent.field })})`,
          ctx
        ) || item.location;
        const parentTier = tiersApi.classifyField({
          group: parent.group,
          section: parent.section,
          field: parent.field,
          navTab: parentLoc?.tab || item.location.tab,
        });
        if (tiersApi.tierRank(parentTier) > tierRankVal) {
          const ok = tiersApi.isPenetrated({
            group: parent.group,
            section: parent.section,
            field: parent.field,
            tab: parentLoc?.tab || item.location.tab,
          });
          if (!ok) {
            errors.push(
              `Gate 7 (${tier}): dependency parent ${parent.group}.${parent.field} (section=${parent.section}, tier=${parentTier}) was NOT penetrated when revealing ${item.entry.group}.${item.entry.field}`
            );
          }
        }
      }
    }
  }
  tiersApi._resetForTest();
}

/* Gate 7c: Comma-separated selector priority order & async child-field waiting guard */
const waitTargetFnMatch = appSrcText.match(/function waitAndFocusTarget\s*\([^)]*\)\s*\{([\s\S]*?)\n\}/);
if (!waitTargetFnMatch || !waitTargetFnMatch[1].includes("queryPrioritySelector")) {
  errors.push("Gate 7c: waitAndFocusTarget must delegate spec.selector lookup to queryPrioritySelector()");
}
if (waitTargetFnMatch && /scopeHost\.querySelector\s*\(\s*spec\.selector\s*\)/.test(waitTargetFnMatch[1])) {
  errors.push("Gate 7c: waitAndFocusTarget must not pass raw comma-separated spec.selector to scopeHost.querySelector()");
}
const splitCheck = vm.runInContext(
  `splitCssSelectorList(':is([data-x="a,b"], .c), [data-y=\\'d,e\\'], #fallback')`,
  ctx
);
if (
  !Array.isArray(splitCheck)
  || splitCheck.length !== 3
  || splitCheck[0] !== ':is([data-x="a,b"], .c)'
  || splitCheck[1] !== "[data-y='d,e']"
  || splitCheck[2] !== "#fallback"
) {
  errors.push(`Gate 7c: splitCssSelectorList broke quoted/grouped commas: ${JSON.stringify(splitCheck)}`);
}
const gate7cCheck = vm.runInContext(`(() => {
  const errs = [];
  const ancestorNode = { id: "qqEmojiReactPolicySection" };
  const childNode = { id: "allowPrivateField" };
  let childRendered = true;
  const pokeHost = {
    matches: sel => sel === "#pokePolicyWorkspace",
    querySelector(sel) {
      const s = String(sel || "").trim();
      /* Raw CSS querySelector("child, ancestor") would match ancestor first in DOM order! */
      if (s.includes(",")) return ancestorNode;
      if (s === '#qqEmojiReactPolicySection [data-wb-field="allow_private"]') return childRendered ? childNode : null;
      if (s === "#qqEmojiReactPolicySection") return ancestorNode;
      return null;
    },
  };
  const comboSel = '#qqEmojiReactPolicySection [data-wb-field="allow_private"], #qqEmojiReactPolicySection';
  const hitRendered = queryPrioritySelector(pokeHost, comboSel, { allowFallback: false });
  if (hitRendered !== childNode) {
    errs.push("Gate 7c: comma-selector matched ancestor instead of higher-priority child field");
  }
  childRendered = false;
  const hitWaiting = queryPrioritySelector(pokeHost, comboSel, { allowFallback: false });
  if (hitWaiting !== null) {
    errs.push("Gate 7c: comma-selector early-matched parent container instead of waiting for async child field");
  }
  const hitFinal = queryPrioritySelector(pokeHost, comboSel, { allowFallback: true });
  if (hitFinal !== ancestorNode) {
    errs.push("Gate 7c: comma-selector failed to fall back to trailing container on final attempt");
  }
  const matChild = { id: "retentionDays" };
  let matRendered = false;
  const matHost = {
    matches: sel => sel === "#imageMaterialsWorkspace",
    querySelector: sel => (matRendered && sel === '[data-im-retention-field="retention_days"]' ? matChild : null),
  };
  const matSel = '[data-im-retention-field="retention_days"], #imageMaterialsWorkspace';
  if (queryPrioritySelector(matHost, matSel, { allowFallback: false }) !== null) {
    errs.push("Gate 7c: scopeHost.matches() early-matched workspace root before async child field rendered");
  }
  matRendered = true;
  if (queryPrioritySelector(matHost, matSel, { allowFallback: false }) !== matChild) {
    errs.push("Gate 7c: failed to resolve async child field after render");
  }
  matRendered = false;
  if (queryPrioritySelector(matHost, matSel, { allowFallback: true }) !== matHost) {
    errs.push("Gate 7c: failed to fall back to scopeHost on final attempt");
  }
  return errs;
})()`, ctx);
for (const e of gate7cCheck) errors.push(e);

/* Gate 8: Permanent Laya Control Center Completeness, Searchability, Jump Target & Zero-Stale-Count CI Guard */
let gate8LayaSwitchesChecked = 0;
let gate8LayaAdvancedChecked = 0;
let gate8LayaJumpsChecked = 0;
const layaHubApi = win.CompanionLayaControlCenter;
if (!layaHubApi || !layaHubApi._helpers) {
  errors.push("Gate 8: CompanionLayaControlCenter must load and expose _helpers");
} else {
  const regSources = win.CompanionSearchRegistry?.listSources?.() || [];
  if (!regSources.includes("laya.control_center")) {
    errors.push("Gate 8: CompanionLayaControlCenter.searchEntries() is dead code (not registered in CompanionSearchRegistry)");
  }
  const helpers = layaHubApi._helpers;
  const modernSwitches = (helpers.ALL_SWITCHES || []).filter(s => s.id !== "multimodal_gate_engine");
  const advancedControls = helpers.ADVANCED_CONTROLS || [];
  const autoGates = helpers.AUTO_PIGGYBACK_GATES || [];
  const bundleSubsystems = helpers.TURN_INTENT_SUBSYSTEMS || [];

  const counts = typeof layaHubApi.summaryCounts === "function" ? layaHubApi.summaryCounts() : null;
  if (!counts
    || counts.switches !== modernSwitches.length
    || counts.autoGates !== autoGates.length
    || counts.bundleSubsystems !== bundleSubsystems.length
    || counts.advancedControls !== advancedControls.length) {
    errors.push(`Gate 8: summaryCounts() drifted from SSOT registries: ${JSON.stringify(counts)}`);
  }
  if (autoGates.length < 10) {
    errors.push(`Gate 8: AUTO_PIGGYBACK_GATES must list all 10 built-in gates, got ${autoGates.length}`);
  }
  if (bundleSubsystems.length < 11) {
    errors.push(`Gate 8: TURN_INTENT_SUBSYSTEMS must list all 11 bundle subsystems, got ${bundleSubsystems.length}`);
  }
  const seenSwitchIds = new Set();
  for (const sw of helpers.ALL_SWITCHES || []) {
    if (seenSwitchIds.has(sw.id)) {
      errors.push(`Gate 8: duplicate switch id in Laya Control Center: "${sw.id}"`);
    }
    seenSwitchIds.add(sw.id);
  }

  /* 8a. Every switch & advanced control in Laya Control Center must be searchable */
  const expectedSearchFieldsForId = id => {
    if (id === "turn_intent_bundle_enabled") return ["laya_turn_intent_bundle_enabled", "turn_intent_bundle_enabled"];
    if (id === "qq_pre_reply_reaction.picker_mode") return ["qq_pre_reply_reaction.picker_mode"];
    if (id === "poke.poke_decision_engine") return ["poke_decision_engine", "poke.poke_decision_engine"];
    if (id === "harassment.judge_threshold") return ["judge_threshold", "harassment.judge_threshold"];
    return [id];
  };
  for (const sw of modernSwitches) {
    gate8LayaSwitchesChecked += 1;
    const candidates = expectedSearchFieldsForId(sw.id);
    if (!candidates.some(f => byField.has(f) || bySchemaPath.has(f))) {
      errors.push(`Gate 8: Laya Control Center switch "${sw.id}" is NOT searchable in searchableConfigEntries()`);
    }
    for (const preset of helpers.PRESETS || []) {
      if (!Object.hasOwn(preset.targets || {}, sw.id)) {
        errors.push(`Gate 8: Laya switch "${sw.id}" missing from preset "${preset.id}" targets`);
      }
    }
  }
  for (const adv of advancedControls) {
    gate8LayaAdvancedChecked += 1;
    const candidates = expectedSearchFieldsForId(adv.id);
    if (!candidates.some(f => byField.has(f) || bySchemaPath.has(f))) {
      errors.push(`Gate 8: Laya advanced control "${adv.id}" is NOT searchable in searchableConfigEntries()`);
    }
  }

  /* 8b. Live recall checks for jev / laya / 决策模型 / 防骚扰 / 骚扰阈值 */
  for (const query of ["jev", "laya", "决策模型"]) {
    const qHits = rankedSearchResults(query);
    const qFields = new Set(qHits.filter(h => h.kind === "setting").map(h => h.entry.field));
    for (const requiredField of [
      "laya_control_center",
      "voice_gate_engine",
      "sticker_gate_engine",
      "visual_gate_engine",
      "private_reply_decision_enabled",
      "judge_enabled",
      "judge_threshold",
      "group_wakeup_semantic_review_enabled",
    ]) {
      if (!qFields.has(requiredField)) {
        errors.push(`Gate 8: query "${query}" failed to recall "${requiredField}"`);
      }
    }
  }
  for (const probe of [
    { q: "防骚扰", expectAny: ["enabled", "judge_enabled", "judge_threshold"] },
    { q: "骚扰阈值", expectAny: ["judge_threshold"] },
    { q: "judge_threshold", expectAny: ["judge_threshold"] },
    { q: "判断是否说完", expectAny: ["decision_fields.turn_state", "laya_decision_fields"] },
  ]) {
    const top5 = rankedSearchResults(probe.q).slice(0, 5);
    const ok = top5.some(h => h.kind === "setting" && probe.expectAny.includes(h.entry.field));
    if (!ok) {
      errors.push(`Gate 8: probe "${probe.q}" missed ${probe.expectAny.join("|")} in top 5: ${JSON.stringify(top5.map(h => h.kind === "setting" ? h.entry.field : `page:${h.data[0]}`))}`);
    }
  }

  /* 8c. Validate every jump target in switches, parent-disabled warnings, advanced controls, and built-in gates */
  const VALID_STATE_VIEWS = new Set(["home", "energy", "health", "hunger", "sleep", "cycle", "busy", "location", "mood", "planning", "weather", "datetime", "patrol", "presentation"]);
  const checkLayaJump = (label, jump) => {
    if (!jump) return;
    gate8LayaJumpsChecked += 1;
    if (!jump.next || !jump.tab) {
      errors.push(`Gate 8: invalid jump target (${label}): missing next/tab`);
      return;
    }
    if (jump.contactView && !VALID_CONTACT_VIEWS.has(jump.contactView)) {
      errors.push(`Gate 8: invalid contactView "${jump.contactView}" in ${label}`);
    }
    if (jump.stateView && !VALID_STATE_VIEWS.has(jump.stateView)) {
      errors.push(`Gate 8: invalid stateView "${jump.stateView}" in ${label}`);
    }
    if (jump.tab === "decision" && jump.subtab && !VALID_DECISION_VIEWS.has(jump.subtab)) {
      errors.push(`Gate 8: invalid decision subtab "${jump.subtab}" in ${label}`);
    }
    if (jump.tab === "models" && jump.subtab && !VALID_MODELS_TABS.has(jump.subtab)) {
      errors.push(`Gate 8: invalid models subtab "${jump.subtab}" in ${label}`);
    }
    if (jump.outputTab && !outputPanelIds.has(jump.outputTab)) {
      errors.push(`Gate 8: invalid outputTab "${jump.outputTab}" in ${label}`);
    }
    if (jump.pageAnchor && !allDomIds.has(jump.pageAnchor) && !allPageJsCorpus.includes(jump.pageAnchor)) {
      errors.push(`Gate 8: unknown pageAnchor "${jump.pageAnchor}" in ${label}`);
    }
  };
  const allOffSnaps = {
    laya: { phase: "ready", data: { enabled: false } },
    harassment: { phase: "ready", settings: { enabled: false } },
    hostOptions: { phase: "ready", qq_pre_reply_reaction: { enabled: false }, poke: { enabled: false } },
    proactive: { phase: "ready", settings: { enabled: false, enable_llm_proactive_persona_judge: false } },
    qzone: { phase: "ready", settings: { enabled: false } },
    state: { phase: "ready", settings: { enabled: false } },
  };
  const offReplySnap = {
    phase: "ready",
    settings: {
      private_debounce_enabled: false,
      private_debounce_text_enabled: false,
      group_wakeup_enabled: false,
      passive_cadence_enabled: false,
    },
  };
  for (const sw of helpers.ALL_SWITCHES || []) {
    checkLayaJump(`switch:${sw.id}`, sw.jump);
    const warn = helpers.resolveParentWarning(sw, allOffSnaps, offReplySnap);
    if (warn?.jump) checkLayaJump(`parentWarn:${sw.id}`, warn.jump);
    if (sw.id === "proactive_cadence_engine") {
      if (warn?.jump?.contactView !== "dial") {
        errors.push(`Gate 8: proactive_cadence_engine parent-disabled jump must target contactView="dial", got ${JSON.stringify(warn?.jump)}`);
      }
    }
    if (sw.id === "background_gate_engine") {
      if (sw.jump?.stateView !== "home" || sw.jump?.subtab === "patrol") {
        errors.push(`Gate 8: background_gate_engine jump must target stateView="home" (not patrol), got ${JSON.stringify(sw.jump)}`);
      }
      if (warn?.jump?.stateView !== "home" || warn?.jump?.subtab === "patrol") {
        errors.push(`Gate 8: background_gate_engine parent-disabled jump must target stateView="home" (not patrol), got ${JSON.stringify(warn?.jump)}`);
      }
    }
  }
  for (const adv of advancedControls) checkLayaJump(`advanced:${adv.id}`, adv.jump);
  for (const gate of autoGates) {
    checkLayaJump(`autoGate:${gate.id}`, gate.jump);
    checkLayaJump(`autoGateMaster:${gate.id}`, gate.masterJump);
    checkLayaJump(`autoGateMM:${gate.id}`, gate.multimodalJump);
  }

  /* 8d. Zero stale hardcoded count mismatches or misleading diary prefilter copy */
  for (const fname of ["decision-page.js", "laya-control-center.js", "search-engine.js"]) {
    const src = readPage(fname);
    if (/(?:全站|全部|控制)\s*(?:10|11)\s*项/.test(src)) {
      errors.push(`Gate 8: stale hardcoded Laya switch count (10/11 项) found in ${fname}`);
    }
    if (/6\s*项(?:内置|自动)/.test(src)) {
      errors.push(`Gate 8: stale hardcoded built-in gate count (6 项) found in ${fname}`);
    }
    if (/后台状态与日记预筛/.test(src)) {
      errors.push(`Gate 8: misleading copy "后台状态与日记预筛" still present in ${fname}`);
    }
  }
  if (/if\(!scrollToPageAnchor\(anchorTarget\)&&anchorFallback\)scrollToPageAnchor\(anchorFallback\);\s*\},180\)/.test(appSrcText)) {
    errors.push("Gate 8: app.js still contains brittle 180ms pageAnchor fallback race");
  }
  if (typeof layaHubApi.openCollapsibleGroup !== "function" || !layaHubApi.openCollapsibleGroup("advanced_thresholds")) {
    errors.push("Gate 8: CompanionLayaControlCenter.openCollapsibleGroup('advanced_thresholds') missing or failed");
  }
}

/* ============================================================================
 * Gate 9: Smart Upgrade <-> Global Search Bidirectional SSOT Gate
 * ============================================================================ */
let gate9FieldsChecked = 0;
let gate9RelatedChecked = 0;
let gate9AliasMismatches = 0;
let gate9UnregisteredTiers = 0;
const GATE9_OPTIONAL_COMPANION_PATHS = new Set([
  "conversation.presentation.prompt_minimal_persona_mode",
  "conversation.presentation.first_person_thinking_monologue_enabled",
  "conversation.presentation.strip_trailing_bubble_comma",
  "runtime.pre_first_token_steering_enabled",
  "model.thinking_empty_reply_continuation_enabled",
  "expression.learning.mmr_diversity_enabled",
  "expression.learning.top_level_text_only",
  "laya.lane_isolation_enabled",
  "laya.turn_intent_bundle_enabled",
  "laya.foreground_max_concurrency",
  "media.layered_image_decay_enabled",
  "media.layered_image_active_max_edge",
  "runtime.async_subagent_research_enabled",
  "runtime.async_subagent_max_concurrent",
  "runtime.async_subagent_timeout_seconds",
  "runtime.async_subagent_max_steps",
  "semantic.slang_contrast_filter_enabled",
  "semantic.slang_statistical_ngrams_enabled",
  "semantic.slang_auto_context_match_enabled",
  "runtime.post_reply_sticker_placement_mode",
  "runtime.post_reply_sticker_context_borrow_enabled",
  "runtime.post_reply_sticker_aesthetic_gate_enabled",
  "runtime.post_reply_sticker_aesthetic_min_alignment",
  "runtime.group_banter_fast_path_enabled",
  "runtime.group_banter_fast_path_thinking_mode",
  "runtime.group_banter_fast_path_max_turns",
  "runtime.kv_history_compaction_group_enabled",
  "runtime.kv_history_compaction_private_enabled",
  "runtime.kv_history_compaction_mode",
  "runtime.kv_history_compaction_trigger_ratio",
  "expression.learning.active_signal_limit",
  "expression.learning.auto_eviction_enabled",
  "conversation.busy_gate.busy_activity_keywords",
  "semantic.embedding_provider",
  "semantic.slang_learning",
  "semantic.timeout_seconds",
  "semantic.batch_size",
  "semantic.analysis_provider",
  "semantic.analysis_timeout_seconds",
  "conversation.group_participation.enable_group_behavior_learning",
  "conversation.group_participation.enable_group_behavior_imitation",
  "conversation.group_participation.enable_group_behavior_feedback",
  "conversation.group_participation.group_behavior_guidance",
  "conversation.group_participation.enable_group_topic_threads",
  "expression.reaction.embedding_backfill_enabled",
  "cep.role_identity.read",
  "cep.role_context.read",
  "cep.external_state.write",
  "cep.room_state.sync",
  "cep.device_context.read",
]);
const expApi = ctx.window.CompanionExperiencePresets;
if (!expApi || !Array.isArray(expApi.EXPERIENCE_FIELDS)) {
  errors.push("Gate 9: window.CompanionExperiencePresets missing");
} else {
  const rankSettings = q => (rankedSearchResults(q) || []).filter(r => r && r.kind === "setting");
  const resolvePath = p => vm.runInContext(`searchResultForPath(${JSON.stringify(p)})`, ctx);
  for (const item of expApi.EXPERIENCE_FIELDS) {
    gate9FieldsChecked += 1;
    const p = item.canonicalPath || `${item.group}.${item.field}`;
    if (p.includes("light_dual_brain")) {
      errors.push(`Gate 9: forbidden light_dual_brain present in EXPERIENCE_FIELDS (${p})`);
    }
    if (!resolvePath(p) && !GATE9_OPTIONAL_COMPANION_PATHS.has(p)) {
      errors.push(`Gate 9: EXPERIENCE_FIELDS dead path (searchResultForPath returned null): ${p}`);
    }
    const aliases = expApi.settingAliases?.(p) || [];
    if (!aliases.length) {
      gate9AliasMismatches += 1;
      errors.push(`Gate 9: alias mismatch for EXPERIENCE_FIELDS path ${p}`);
    }
    const tier = expApi.resolveExperienceFieldTier?.(p) || "";
    if (!["core", "advanced", "expert"].includes(tier)) {
      gate9UnregisteredTiers += 1;
      errors.push(`Gate 9: unregistered tier for EXPERIENCE_FIELDS path ${p}`);
    }
  }
  for (const key of expApi.GROUP_DEBOUNCE_CONCRETE_KEYS || []) {
    const p = `conversation.presentation.${key}`;
    if (!resolvePath(p)) {
      errors.push(`Gate 9: GROUP_DEBOUNCE_CONCRETE_KEYS dead path: ${p}`);
    }
  }
  for (const [relPath] of expApi.RELATED_SETTINGS || []) {
    gate9RelatedChecked += 1;
    if (String(relPath).includes("light_dual_brain")) {
      errors.push(`Gate 9: forbidden light_dual_brain in RELATED_SETTINGS (${relPath})`);
    }
    if (!resolvePath(relPath) && !GATE9_OPTIONAL_COMPANION_PATHS.has(relPath)) {
      errors.push(`Gate 9: RELATED_SETTINGS dead path: ${relPath}`);
    }
  }
  const minimalSpec = expApi.lookupFieldByPath?.("conversation.presentation.prompt_minimal_persona_mode");
  if (minimalSpec?.label !== "插件规则极简去客服味模式（100% 保留原角色人设）") {
    errors.push(`Gate 9: prompt_minimal_persona_mode label drift: ${minimalSpec?.label}`);
  }
  const bgStreamSpec = expApi.lookupFieldByPath?.("model.background_streaming_policy");
  if (!bgStreamSpec || bgStreamSpec.natural !== "inherit") {
    errors.push(`Gate 9: model.background_streaming_policy recommended default must be "inherit", got ${bgStreamSpec?.natural}`);
  }
  /* 9b. Progressive 50-card / 5-category / 3-scene-pill catalog + 3 bug fixes + red-tier iron law */
  if (!Array.isArray(expApi.EXPERIENCE_PRESETS) || expApi.EXPERIENCE_PRESETS.length !== 3) {
    errors.push(`Gate 9: expected exactly 3 scene presets, got ${expApi.EXPERIENCE_PRESETS?.length}`);
  }
  if (!Array.isArray(expApi.MENTAL_CATEGORIES) || expApi.MENTAL_CATEGORIES.length !== 5) {
    errors.push(`Gate 9: expected exactly 5 mental categories, got ${expApi.MENTAL_CATEGORIES?.length}`);
  }
  if (!Array.isArray(expApi.CAPABILITY_CARDS) || expApi.CAPABILITY_CARDS.length !== 50) {
    errors.push(`Gate 9: expected exactly 50 progressive capability cards, got ${expApi.CAPABILITY_CARDS?.length}`);
  }
  if (expApi.CARD_BY_PATH) {
    for (const item of expApi.EXPERIENCE_FIELDS) {
      if (!expApi.CARD_BY_PATH.get(item.canonicalPath)) {
        errors.push(`Gate 9: orphan EXPERIENCE_FIELDS item not mapped to any capability card: ${item.canonicalPath}`);
      }
    }
  }
  const visionCaptionSpec = expApi.lookupFieldByPath?.("conversation.group_participation.group_vision_caption_mode");
  if (!visionCaptionSpec || visionCaptionSpec.natural !== "eager_background") {
    errors.push(`Gate 9: BUG-EP-1 regression: group_vision_caption_mode.natural must be "eager_background", got ${visionCaptionSpec?.natural}`);
  }
  const mcEcoCard = (expApi.ECOSYSTEM_UPGRADE_LINKS || []).find(c => c.id === "mc");
  for (const deadMc of [
    "group_memory.multi_person_cards_enabled",
    "retrieval.ppr_hub_debiasing_enabled",
    "retrieval.synonym_bridge_enabled",
    "retrieval.multimodal_image_embedding_enabled",
  ]) {
    if (mcEcoCard?.items?.some(it => it.path === deadMc)) {
      errors.push(`Gate 9: BUG-EP-2 regression: dead MC link "${deadMc}" still in ECOSYSTEM_UPGRADE_LINKS`);
    }
  }
  const requiredRedTierPaths = [
    "model.background_temperature_locked",
    "self_profile.proactive_enabled",
    "self_profile.allow_avatar",
    "self_profile.allow_signature",
    "self_profile.allow_nickname",
    "self_profile.allow_group_card",
    "relationship.affect.relationship_slow_burn_enabled",
    "expression.learning.prereview_mode",
    "conversation.presentation.strip_trailing_bubble_period",
  ];
  for (const redPath of requiredRedTierPaths) {
    const spec = expApi.lookupFieldByPath?.(redPath);
    if (!spec) {
      errors.push(`Gate 9: missing required red-tier manual field in EXPERIENCE_FIELDS: ${redPath}`);
      continue;
    }
    if (!spec.optional || !(spec.manualOnly || spec.riskTier === "manual")) {
      errors.push(`Gate 9: red-tier violation: ${redPath} must be optional + manualOnly/riskTier="manual"`);
    }
    if (spec.geek === true) {
      errors.push(`Gate 9: red-tier violation: ${redPath} must NEVER have geek=true`);
    }
    for (const preset of expApi.EXPERIENCE_PRESETS || []) {
      for (const patch of preset.patches || []) {
        if (patch.group === spec.group && Object.prototype.hasOwnProperty.call(patch.changes, spec.field)) {
          errors.push(`Gate 9: red-tier violation: ${redPath} leaked into scene preset "${preset.id}"`);
        }
      }
    }
  }
  const top3Probes = [
    ["插件规则极简去客服味模式", "conversation.presentation.prompt_minimal_persona_mode"],
    ["思考过程第一人称内心独白引导", "conversation.presentation.first_person_thinking_monologue_enabled"],
    ["按模型输出速度", "conversation.presentation.part_gap_mode"],
    ["零间隔", "conversation.presentation.part_gap_ms"],
    ["首字前打断", "runtime.pre_first_token_steering_enabled"],
    ["后台协查", "runtime.async_subagent_research_enabled"],
    ["顺手偷图", "runtime.post_reply_sticker_context_borrow_enabled"],
    ["五连戳语义触发", "poke.super_poke_trigger_mode"],
    ["background_streaming_policy", "model.background_streaming_policy"],
    ["mmr_diversity_enabled", "expression.learning.mmr_diversity_enabled"],
    ["lane_isolation_enabled", "laya.lane_isolation_enabled"],
    ["foreground_max_concurrency", "laya.foreground_max_concurrency"],
    ["群聊热缓存异步对话压缩", "runtime.kv_history_compaction_group_enabled"],
    ["按模型上限自动触发比例", "runtime.kv_history_compaction_trigger_ratio"],
    ["在消息里说出金额", "proactive.contact.balance_include_amount_in_message"],
    ["短起手", "conversation.presentation.allow_short_lead_bubble"],
    ["去尾句号", "conversation.presentation.strip_trailing_bubble_period"],
    ["独立延迟表情包", "runtime.post_reply_sticker_inline_after_text"],
    ["主动换头像", "self_profile.allow_avatar"],
    ["慢热攻略", "relationship.affect.relationship_slow_burn_enabled"],
    ["表达预审", "expression.learning.prereview_mode"],
    ["Epoch 批量冻结", "runtime.tool_result_epoch_min_chars"],
    ["低IO", "storage.sqlite_low_io"],
    ["YSM 角色工坊", "room.ysm.ysm_studio"],
    ["主动生命力", "proactive.vitality.proactive_vitality_panel"],
    ["华为运动健康", "huawei.health.huawei_health_sync"],
  ];
  for (const [query, expectedPath] of top3Probes) {
    const isLayaCatalog = expectedPath.startsWith("laya.");
    const layaAlt = isLayaCatalog ? `decision.${expectedPath}` : "";
    if (GATE9_OPTIONAL_COMPANION_PATHS.has(expectedPath) && !resolvePath(expectedPath) && !(layaAlt && resolvePath(layaAlt))) {
      continue;
    }
    const top3 = rankSettings(query).slice(0, 3);
    const hit = top3.some(r => {
      const paths = new Set([...(r.schemaPaths || []), r.entry?.dottedKey, `${r.entry?.group}.${r.entry?.field}`].filter(Boolean));
      return (
        paths.has(expectedPath)
        || (layaAlt && paths.has(layaAlt))
        || (expectedPath.startsWith("conversation.presentation.") && r.entry?.field === expectedPath.split(".").pop())
      );
    });
    if (!hit) {
      errors.push(`Gate 9: Top-3 recall miss for "${query}" (expected ${expectedPath}; got ${top3.map(r => r.entry?.dottedKey || r.entry?.field).join(", ")})`);
    }
  }
}

const summary = {
  cold_registry_count: coldCount,
  warm_registry_count: warmCount,
  cold_missing_lazy_count: coldMissingLazy.length,
  route_bundle_lazy_scripts_count: routeBundleLazyScriptsCount,
  cold_missing_laya_engine_count: coldMissingLayaEngine.length,
  cold_missing_laya_hub_count: coldMissingLayaHub.length,
  total_searchable_settings: entries.length,
  total_searchable_pages: searchIndex.length,
  plugin_config_count: (catalog.plugin_config || []).length,
  performance_tuning_count: (catalog.performance_tuning || []).length,
  native_extension_fields: (catalog.native_extensions || []).reduce((acc, e) => acc + (e.items || []).length, 0),
  model_tasks_count: taskFields.size,
  learning_subtabs_count: learningSubtabs.size,
  gate6_checked_entries: gate6CheckedEntries,
  gate6_mounted_groups_count: mountedGroupToRoots.size,
  gate7_collapsible_groups_checked: gate7CollapsibleChecked,
  gate7_dependency_fields_checked: gate7DependencyChecked,
  gate8_laya_switches_checked: gate8LayaSwitchesChecked,
  gate8_laya_advanced_checked: gate8LayaAdvancedChecked,
  gate8_laya_jumps_checked: gate8LayaJumpsChecked,
  gate9_exp_fields_checked: gate9FieldsChecked,
  gate9_exp_related_checked: gate9RelatedChecked,
  gate9_alias_mismatches: gate9AliasMismatches,
  gate9_unregistered_tiers: gate9UnregisteredTiers,
  errors,
};
process.stdout.write(JSON.stringify(summary, null, 2) + "\n");
if (errors.length) process.exit(1);
"""


def run_audit() -> dict[str, Any]:
    errors: list[str] = []
    catalog = build_search_catalog()

    # Gate 0 (Script Load Order): Every search registrant in index.html must load after search-engine.js
    script_order_errors, registrants = verify_index_html_search_script_order()
    errors.extend(script_order_errors)

    # Check the schemas shipped by this plugin. External extensions own their own catalogs.
    native_schemas = {path.parent.name: path for path in sorted(NATIVE_EXTENSIONS_ROOT.glob("*/settings-schema.json"))}
    errors.extend(verify_json_no_duplicate_keys(CONF_SCHEMA_PATH))
    for schema_path in native_schemas.values():
        errors.extend(verify_json_no_duplicate_keys(schema_path))

    # 1. Verify _conf_schema.json 100% visible leaf coverage & secret safety
    conf_schema = json.loads(CONF_SCHEMA_PATH.read_text(encoding="utf-8-sig"))
    expected_conf_leaves = _independent_walk_leaves(
        conf_schema,
        require_type=False,
        expose_invisible_sections=WEBUI_EXPOSED_SECTIONS,
    )
    expected_conf_paths = {leaf["path"] for leaf in expected_conf_leaves}
    actual_conf_items = catalog.get("plugin_config", [])
    actual_conf_paths = {item["path"] for item in actual_conf_items}
    missing_conf = sorted(expected_conf_paths - actual_conf_paths)
    if missing_conf:
        errors.append(f"Missing _conf_schema.json visible keys: {missing_conf}")
    unexpected_conf = sorted(actual_conf_paths - expected_conf_paths)
    if unexpected_conf:
        errors.append(f"Leaked hidden _conf_schema.json keys in catalog: {unexpected_conf}")
    for forbidden_prefix in ("staging.", "target.", "multi_host.", "poke."):
        leaked = sorted(p for p in actual_conf_paths if p.startswith(forbidden_prefix))
        if leaked:
            errors.append(f"Container-invisible section leaked into catalog: {leaked}")

    for item in actual_conf_items:
        if item.get("type") == "bool":
            if not isinstance(item.get("current_value"), bool):
                errors.append(f"Boolean _conf_schema key missing boolean current_value: {item['path']}")
        else:
            if "current_value" in item:
                errors.append(f"Non-boolean _conf_schema key must not expose current_value: {item['path']}")

    # 2. Verify all shipped native extension schemas have visible leaf coverage.
    actual_exts = {ext["id"]: ext for ext in catalog.get("native_extensions", [])}
    unexpected_extensions = sorted(set(actual_exts) - set(native_schemas))
    if unexpected_extensions:
        errors.append(f"Native extension catalogs without local schemas: {unexpected_extensions}")
    for ext_id, schema_path in native_schemas.items():
        schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
        expected_items = _independent_walk_leaves(schema, require_type=True)
        expected_paths = {leaf["path"] for leaf in expected_items}
        if ext_id not in actual_exts:
            errors.append(f"Missing native extension catalog: {ext_id}")
            continue
        actual_paths = {item["path"] for item in actual_exts[ext_id].get("items", [])}
        missing_ext = sorted(expected_paths - actual_paths)
        if missing_ext:
            errors.append(f"Missing native extension '{ext_id}' fields: {missing_ext[:10]}")
        expected_bools = sum(1 for leaf in expected_items if leaf["type"] == "bool")
        if actual_exts[ext_id].get("bool_count") != expected_bools:
            errors.append(
                f"Native extension '{ext_id}' bool_count mismatch: "
                f"{actual_exts[ext_id].get('bool_count')} != {expected_bools}"
            )

    # 3. Verify all model tasks in models-page.js are in catalog.model_tasks
    models_page_kinds = _extract_models_page_task_kinds()
    catalog_task_kinds = {task["kind"] for task in catalog.get("model_tasks", [])}
    missing_tasks = sorted(models_page_kinds - catalog_task_kinds)
    if missing_tasks:
        errors.append(f"Model tasks in models-page.js missing from search catalog: {missing_tasks}")

    # 4. Run Node end-to-end search registry + fuzzy recall verification
    with tempfile.TemporaryDirectory(prefix="search_audit_") as tmp_dir:
        script_path = Path(tmp_dir) / "audit_search_coverage.cjs"
        script_path.write_text(NODE_AUDIT_SCRIPT, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(script_path), str(REPO_ROOT)],
            input=json.dumps(catalog, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    node_summary: dict[str, Any] = {}
    if proc.stdout.strip():
        try:
            node_summary = json.loads(proc.stdout)
        except ValueError:
            errors.append(f"Node audit returned non-JSON output: {proc.stdout[:400]}")
    if proc.returncode != 0:
        if node_summary.get("errors"):
            errors.extend(node_summary["errors"])
        else:
            errors.append(f"Node audit failed (exit {proc.returncode}): {proc.stderr.strip()[:500]}")

    return {
        "ok": len(errors) == 0,
        "conf_schema_visible_count": len(expected_conf_paths),
        "native_extension_counts": {
            ext_id: len(actual_exts[ext_id]["items"]) for ext_id in native_schemas if ext_id in actual_exts
        },
        "models_page_task_count": len(models_page_kinds),
        "index_html_search_registrants": registrants,
        "frontend": node_summary,
        "errors": errors,
    }


def main() -> int:
    result = run_audit()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
