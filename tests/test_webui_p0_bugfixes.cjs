"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const readRel = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");
const readPage = name => readRel("pages", "陪伴小屋", name);
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

function hexToRgb(hex) {
  const clean = hex.replace(/^#/, "");
  const full = clean.length === 3 ? clean.split("").map(c => c + c).join("") : clean;
  return [0, 2, 4].map(o => parseInt(full.slice(o, o + 2), 16));
}

function relativeLuminance([r, g, b]) {
  const ch = v => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

function contrastRatio(fgHex, bgHex) {
  const l1 = relativeLuminance(hexToRgb(fgHex));
  const l2 = relativeLuminance(hexToRgb(bgHex));
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function extractThemeMaps(css) {
  const clean = stripComments(css);
  const themes = new Map();
  for (const m of clean.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
    const [, sel, body] = m;
    for (const id of ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"]) {
      if (!sel.includes(`data-theme="${id}"`)) continue;
      if (!themes.has(id)) themes.set(id, {});
      const map = themes.get(id);
      for (const decl of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+)/gi)) {
        map[decl[1]] = decl[2].trim();
      }
    }
  }
  return themes;
}

test("1. pricing-workbench.js converts fallback USD rates to target CNY currency when switching to per_tier", () => {
  const js = readPage("pricing-workbench.js");
  const idx = js.indexOf('if (nextMode === "per_tier")');
  assert.ok(idx > 0, "switchDraftMode per_tier branch missing");
  const block = js.slice(idx, idx + 1200);
  assert.match(block, /convertRateCurrency\(raw,\s*baseCur,\s*prevCurrency,\s*usdCny\)/,
    "per_tier seed must convert fallback rates using convertRateCurrency instead of copying raw USD into CNY");
  assert.match(block, /seedFromFallback\(fbSrc\?\.input\)/);
  assert.match(block, /seedFromFallback\(fbSrc\?\.output\)/);
});

test("2. contact-page.js guards render() re-entrancy, defers scalar redraws, and preserves .ct-rail scrollLeft", () => {
  const js = readPage("contact-page.js");
  assert.match(js, /let isRendering = false, renderQueued = false;/);
  assert.match(js, /function scheduleRender\(\)/);
  assert.match(js, /function syncHeadInPlace\(\)/);
  assert.match(js, /if \(isRendering\) \{ scheduleRender\(\); return; \}/);
  assert.match(js, /if \(useLiveDom\(\) && field\.type !== "checkbox" && field\.tagName !== "SELECT"\)/);
  assert.match(js, /const prevRailScroll = prevRail && Number\.isFinite\(prevRail\.scrollLeft\)/);
});

test("3. maintenance-page.css/js scopes white-on-dark .maint-refresh to board head and gives log refresh AA contrast", () => {
  const css = stripComments(readPage("maintenance-page.css"));
  const js = readPage("maintenance-page.js");
  assert.doesNotMatch(css, /(^|\n)\.maint-refresh\s*\{[^}]*color:\s*var\(--t-text-invert\)/,
    "unscoped .maint-refresh must not apply --t-text-invert on light log-control surfaces");
  assert.match(css, /\.maint-board-head \.maint-refresh\s*\{[^}]*color:\s*var\(--t-text-invert\)/);
  assert.match(css, /\.maint-log-controls \.maint-refresh\s*\{[^}]*color:\s*var\(--t-accent-ink\)[^}]*background:\s*var\(--t-surface\)/);
  assert.match(js, /data-log-refresh aria-label="刷新最近日志"/);
});

test("4. member-editor.js persists <details> disclosure state in state.openDetails across redraws", () => {
  const js = readRel("pages", "关系与权限", "member-editor.js");
  assert.match(js, /openDetails:\s*new Set\(\)/);
  assert.match(js, /function bindDisclosure\(state,\s*details,\s*key\)/);
  assert.match(js, /bindDisclosure\(state,\s*element\("details",\s*undefined,\s*"member-advanced-authority"\),\s*"advanced-authority"\)/);
  assert.match(js, /bindDisclosure\(state,\s*element\("details",\s*undefined,\s*"member-contact-purpose-category"\),\s*"purpose-cat:" \+ title\)/);
  assert.match(js, /bindDisclosure\(state,\s*element\("details",\s*undefined,\s*"member-contact-purpose-tuning"\),\s*"purpose-tuning:" \+ name\)/);
});

test("5. Embedded diary modal centers on host viewport via embedded-bridge.js + product-page.js + workspace-theme.css", () => {
  const diaryJs = readRel("pages", "日记与生活", "app.js");
  const diaryCss = stripComments(readRel("pages", "日记与生活", "style.css"));
  const bridgeJs = readPage("embedded-bridge.js");
  const productJs = readPage("product-page.js");
  const wsThemeCss = stripComments(readPage("workspace-theme.css"));

  assert.match(diaryJs, /function positionEditorDialog\(/);
  assert.match(diaryJs, /bridge\?\.requestHostViewport\?\.\(\)/);
  assert.match(diaryJs, /document\.addEventListener\?\.\("companion-viewport-change"/);
  assert.match(diaryCss, /:root\[data-embedded="true"\] dialog\.is-positioned\s*\{[^}]*inset-block:\s*var\(--dialog-top/s);
  assert.match(bridgeJs, /applyHostViewport/);
  assert.match(bridgeJs, /getHostViewport:\(\)=>hostViewport/);
  assert.match(bridgeJs, /requestHostViewport:\(\)=>\{send\(\{kind:"viewport-request"\}\)/);
  assert.match(productJs, /function decorateWorkspaceSrcdoc\(html\)/);
  assert.match(productJs, /function measureWorkspaceViewport\(owner\)/);
  assert.match(productJs, /if\(message\.kind==="viewport-request"\)\{sendWorkspaceViewport\(owner\);return;\}/);
  assert.match(wsThemeCss, /--host-vh,\s*100dvh/);
  assert.doesNotMatch(wsThemeCss, /body:has\(dialog\[open\]\)/);
});

test("6. output-page.js/css pre-decodes HD lightbox images, patches in-place without flash, and enables mobile swipe + nav arrows", () => {
  const js = readPage("output-page.js");
  const css = stripComments(readPage("output-page.css"));
  assert.match(js, /typeof pre\.decode==="function"[\s\S]{0,80}await pre\.decode\(\)/);
  assert.match(js, /host\.dataset\?\.lightboxImageId===item\.image_id/);
  assert.match(js, /function startLightboxSwipe\(/);
  assert.match(js, /function finishLightboxSwipe\(/);
  assert.match(js, /root\.addEventListener\("touchstart",onLightboxTouchStart/);
  assert.match(css, /\.output-album-lightbox-stage:not\(\.is-zoomed\)\{touch-action:pan-y\}/);
  assert.match(css, /@media\(max-width:760px\)\{[^\n]*\.output-album-nav\{position:absolute;/);
});

test("7. tokens.css WCAG AA contrast >= 4.7:1 across all 6 themes and zero-blackout View Transition atomic theme switch", () => {
  const tokensCss = stripComments(readPage("tokens.css"));
  const productJs = readPage("product-page.js");
  const themeJs = readPage("theme.js");

  assert.doesNotMatch(tokensCss, /\.theme-crossfade\b/, "opaque .theme-crossfade curtain must be removed");
  assert.doesNotMatch(productJs, /theme-crossfade/, "product-page.js must not inject opaque .theme-crossfade slab");
  assert.match(tokensCss, /:root\.is-theme-switching\s+\*,\s*:root\.is-theme-switching\s+\*::before,\s*:root\.is-theme-switching\s+\*::after\s*\{\s*transition:\s*none\s*!important;/s);
  assert.match(tokensCss, /::view-transition-old\(root\),\s*::view-transition-new\(root\)\s*\{[^}]*animation-duration:\s*160ms/s);
  assert.match(productJs, /document\.startViewTransition/);
  assert.match(themeJs, /function freezeTransitions\(rootEl\)/);
  assert.match(themeJs, /MutationObserver/);

  const themes = extractThemeMaps(readPage("tokens.css"));
  const checks = [
    ["courtyard", ["--t-surface", "--t-surface-soft", "--t-surface-sunken", "--t-accent-quiet", "--t-ok-quiet"]],
    ["dawn", ["--t-surface", "--t-surface-soft", "--t-surface-sunken", "--t-accent-quiet", "--t-ok-quiet"]],
    ["dusk", ["--t-surface", "--t-surface-soft", "--t-surface-sunken", "--t-accent-quiet", "--t-ok-quiet"]],
    ["night", ["--t-surface", "--t-surface-raised", "--t-accent-quiet", "--t-ok-quiet"]],
    ["walnut", ["--t-surface", "--t-surface-raised", "--t-accent-quiet", "--t-ok-quiet"]],
    ["contrast", ["--t-surface", "--t-surface-sunken", "--t-accent-quiet", "--t-ok-quiet"]],
  ];
  for (const [id, surfaces] of checks) {
    const map = themes.get(id);
    assert.ok(map, `missing theme ${id}`);
    for (const bg of surfaces) {
      for (const fg of ["--t-text-faint", "--t-text-soft"]) {
        const cr = contrastRatio(map[fg], map[bg]);
        assert.ok(cr >= 4.7, `${id}: ${fg} (${map[fg]}) on ${bg} (${map[bg]}) contrast ${cr.toFixed(2)}:1 < 4.7:1`);
      }
    }
  }
});

test("8. models-page.js normalizes conversation_temperature -1 to null and discardChanges() keeps workspace mounted", () => {
  const js = readPage("models-page.js");
  const tdIdx = js.indexOf("const temperatureDraft =");
  const gdIdx = js.indexOf("function globalDefaultsInfo(");
  assert.ok(tdIdx > 0 && gdIdx > tdIdx, "temperatureDraft must be hoisted before globalDefaultsInfo");
  assert.match(js, /conversation_temperature:\s*temperatureDraft\(raw\.conversation_temperature\)/,
    "globalDefaultsInfo must normalize conversation_temperature through temperatureDraft so -1 matches null");
  const dcIdx = js.indexOf("function discardChanges()");
  const dcEnd = js.indexOf("const isBusy", dcIdx);
  assert.ok(dcIdx > 0 && dcEnd > dcIdx);
  const dcBlock = js.slice(dcIdx, dcEnd);
  assert.match(dcBlock, /syncGlobalDraft\(s,\s*true\)/);
  assert.match(dcBlock, /if \(root && s\) render\(\);/);
  assert.doesNotMatch(dcBlock, /\bunmount\(\);/, "discardChanges must reset drafts in-place without calling unmount()");
});

test("9. Concentric radii, zero-specificity control base, avatar contrast, and mobile touch/wrap fixes", () => {
  const casl = stripComments(readPage("auto-scroll-loader.css"));
  const skins = stripComments(readPage("theme-skins.css"));
  const styles = stripComments(readPage("styles.css"));
  const pricing = stripComments(readPage("pricing-workbench.css"));
  const rel = stripComments(readRel("pages", "关系与权限", "style.css"));

  assert.match(casl, /\.casl-btn\s*\{[^}]*border-radius:\s*var\(--r-2xs\)/s);
  assert.match(casl, /\.casl-toggle\s*\{[^}]*border-radius:\s*var\(--r-2xs\)/s);
  assert.match(skins, /:where\(input:not\(\[type="checkbox"\]\):not\(\[type="radio"\]\):not\(\[type="range"\]\),textarea,select\)\s*\{/);
  assert.match(styles, /\.all-feature-extensions\s*\{[^}]*border-radius:\s*var\(--r-lg\)/);
  assert.match(pricing, /\.pw-period-card input:not\(\[type="checkbox"\]\):not\(\[type="radio"\]\):not\(\[type="range"\]\),\s*\.pw-period-card select\s*\{\s*border-radius:\s*var\(--r-xs\);/s);
  assert.match(rel, /--gold:\s*var\(--t-accent-ink,\s*#8a6540\);/);
  assert.match(rel, /\.member-avatar\s*\{[^}]*color:\s*color-mix\(in srgb,\s*hsl\(var\(--hue,\s*180\)\s*48%\s*45%\)\s*38%,\s*var\(--ink\)\)/);
  assert.match(rel, /#stranger-count\s*\{[^}]*white-space:\s*nowrap;\s*flex-shrink:\s*0;/);
  assert.match(rel, /\.member-scope-hint summary\s*\{\s*min-width:\s*36px;\s*min-height:\s*36px;/);
});
