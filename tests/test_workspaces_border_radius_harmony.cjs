"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const ROOT = path.resolve(__dirname, "..");

const WORKSPACE_STYLESHEETS = [
  "pages/新的她/style.css",
  "pages/关系与记忆/style.css",
  "pages/宿主管理/style.css",
  "pages/日记与生活/style.css",
  "pages/人物设定工坊/style.css",
  "pages/关系与权限/style.css",
];

const CANONICAL_FALLBACKS = {
  "--r-micro": "4px",
  "--r-xs": "6px",
  "--r-sm": "8px",
  "--r-md": "12px",
  "--r-lg": "16px",
  "--r-xl": "20px",
  "--r-pill": "999px",
};

const SHARP_SCALE = {
  "--r-micro": "2px",
  "--r-xs": "4px",
  "--r-sm": "6px",
  "--r-md": "8px",
  "--r-lg": "12px",
  "--r-xl": "16px",
};

const ROUND_SCALE = {
  "--r-micro": "6px",
  "--r-xs": "8px",
  "--r-sm": "10px",
  "--r-md": "14px",
  "--r-lg": "20px",
  "--r-xl": "24px",
};

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

function readCleanCss(relPath) {
  const fullPath = path.join(ROOT, relPath);
  return stripComments(fs.readFileSync(fullPath, "utf8"));
}

function parseCustomProperties(blockBody) {
  const map = {};
  for (const m of blockBody.matchAll(/(--r-[a-z]+)\s*:\s*([^;}\s]+)/g)) {
    map[m[1]] = m[2];
  }
  return map;
}

function normalizeBaseSelector(selector) {
  return selector
    .trim()
    .replace(/\[[^\]]+\]/g, "")
    .replace(/:[a-z-]+(?:\([^)]*\))?/gi, "")
    .replace(/\s+/g, " ")
    .trim();
}

test("all 6 canonical workspace stylesheets inherit host radius tokens and align sharp/round presets", () => {
  for (const relPath of WORKSPACE_STYLESHEETS) {
    const css = readCleanCss(relPath);

    const opens = (css.match(/\{/g) || []).length;
    const closes = (css.match(/\}/g) || []).length;
    assert.equal(opens, closes, `${relPath}: unbalanced CSS braces`);

    for (const rootMatch of css.matchAll(/(?<![a-zA-Z0-9_-]):root\s*\{([^}]*)\}/g)) {
      const rootBody = rootMatch[1];
      assert.doesNotMatch(
        rootBody,
        /(--r-(?:micro|xs|sm|md|lg|xl|pill)|--radius)\s*:/,
        `${relPath}: bare :root must not override shared radius tokens`
      );
    }

    const sharpMatch = css.match(/:root\[data-radius="sharp"\]\s*\{([^}]*)\}/);
    const roundMatch = css.match(/:root\[data-radius="round"\]\s*\{([^}]*)\}/);
    assert.ok(sharpMatch, `${relPath}: missing :root[data-radius="sharp"] preset`);
    assert.ok(roundMatch, `${relPath}: missing :root[data-radius="round"] preset`);

    assert.deepEqual(
      parseCustomProperties(sharpMatch[1]),
      SHARP_SCALE,
      `${relPath}: sharp preset tokens must follow the 2/4/6/8/12/16px scale`
    );
    assert.deepEqual(
      parseCustomProperties(roundMatch[1]),
      ROUND_SCALE,
      `${relPath}: round preset tokens must follow the 6/8/10/14/20/24px scale`
    );
    assert.doesNotMatch(
      `${sharpMatch[1]} ${roundMatch[1]}`,
      /--radius\s*:/,
      `${relPath}: data-radius presets must not define legacy --radius`
    );

    assert.doesNotMatch(
      css,
      /:root\[data-radius[^\]]*\]\s+:is\(/,
      `${relPath}: avoid brute-force :root[data-radius] :is(...) selector overrides`
    );
  }
});

test("all 6 canonical workspace stylesheets use semantic radius tokens with canonical fallbacks and zero bare pixel radii", () => {
  let totalDeclarations = 0;

  for (const relPath of WORKSPACE_STYLESHEETS) {
    const css = readCleanCss(relPath);
    const matches = [
      ...css.matchAll(/(border(?:-(?:top|bottom)-(?:left|right))?-radius)\s*:\s*([^;{}]+)/g),
    ];
    assert.ok(matches.length > 0, `${relPath}: expected border-radius declarations`);

    for (const m of matches) {
      totalDeclarations += 1;
      const prop = m[1];
      const val = m[2].trim();

      assert.doesNotMatch(
        val,
        /\b(?:min|max|clamp|calc)\s*\(/,
        `${relPath}: avoid math expressions in ${prop}: ${val}`
      );
      assert.doesNotMatch(
        val,
        /var\(--radius\b/,
        `${relPath}: replace legacy var(--radius) in ${prop}: ${val}`
      );

      for (const vm of val.matchAll(/var\(\s*(--r-[a-z]+)\s*(?:,\s*([^)]+))?\)/g)) {
        const token = vm[1];
        const fallback = (vm[2] || "").trim();
        assert.ok(
          Object.prototype.hasOwnProperty.call(CANONICAL_FALLBACKS, token),
          `${relPath}: unknown radius token ${token} in ${prop}: ${val}`
        );
        assert.equal(
          fallback,
          CANONICAL_FALLBACKS[token],
          `${relPath}: ${token} fallback must be ${CANONICAL_FALLBACKS[token]} in ${prop}: ${val}`
        );
      }

      const withoutCanonicalVars = val.replace(/var\(\s*--r-[a-z]+\s*,\s*\d+px\s*\)/g, "");
      assert.doesNotMatch(
        withoutCanonicalVars,
        /\d+(?:\.\d+)?(?:px|rem|em)\b/,
        `${relPath}: bare length unit forbidden in ${prop}: ${val}`
      );
    }
  }

  assert.ok(totalDeclarations >= 300, `expected >= 300 checked declarations, got ${totalDeclarations}`);
});

function hasNonZeroRadius(body) {
  for (const m of body.matchAll(/border(?:-[a-z]+)*-radius\s*:\s*([^;{}]+)/g)) {
    const val = m[1].trim();
    if (val && val !== "0" && val !== "0px" && val !== "inherit") {
      return true;
    }
  }
  return false;
}

test("no rounded container uses corner-clipping thick border-left or inset left stripe shadows", () => {
  for (const relPath of WORKSPACE_STYLESHEETS) {
    const css = readCleanCss(relPath);
    const rules = [...css.matchAll(/([^{}@]+)\{([^{}]+)\}/g)];

    const roundedBases = new Set();
    for (const [, rawSelector, body] of rules) {
      if (!hasNonZeroRadius(body)) continue;
      for (const part of rawSelector.split(",")) {
        const base = normalizeBaseSelector(part);
        if (base) roundedBases.add(base);
      }
    }

    for (const [, rawSelector, body] of rules) {
      const thickLeftBorder = body.match(/border-left\s*:\s*([2-9](?:\.\d+)?|\d{2,})px\s+solid/);
      const insetLeftShadow = body.match(/box-shadow\s*:[^;]*inset\s+[2-9](?:\.\d+)?px\s+0/);
      if (!thickLeftBorder && !insetLeftShadow) continue;

      const sameBlockRounded = hasNonZeroRadius(body);
      const selectors = rawSelector.split(",").map((s) => s.trim());
      const anyBaseRounded = selectors.some((s) => roundedBases.has(normalizeBaseSelector(s)));

      assert.equal(
        sameBlockRounded || anyBaseRounded,
        false,
        `${relPath}: rounded selector [${rawSelector.trim()}] must use an inset ::before bar instead of ${(thickLeftBorder || insetLeftShadow)[0]}`
      );
    }
  }
});

test("segmented control tracks and inner buttons maintain strictly concentric radius hierarchy", () => {
  const tokenOrder = {
    "--r-micro": 4,
    "--r-xs": 6,
    "--r-sm": 8,
    "--r-md": 12,
    "--r-lg": 16,
    "--r-xl": 20,
  };

  function getLastRadiusTokenPx(css, exactSelector) {
    let found = null;
    for (const [, rawSelector, body] of css.matchAll(/([^{}@]+)\{([^{}]+)\}/g)) {
      const parts = rawSelector.split(",").map((s) => s.trim().replace(/\s+/g, " "));
      if (!parts.includes(exactSelector)) continue;
      const m = body.match(/border-radius\s*:\s*var\(\s*(--r-[a-z]+)\s*,/);
      if (m && tokenOrder[m[1]] !== undefined) {
        found = tokenOrder[m[1]];
      }
    }
    return found;
  }

  const pairs = [
    ["pages/新的她/style.css", ".mode-switch", ".mode-switch button"],
    ["pages/日记与生活/style.css", ".tabs", ".tabs button"],
    ["pages/人物设定工坊/style.css", ".flow-line", ".flow-line .seg-btn"],
    ["pages/关系与权限/style.css", ".graph-controls", ".graph-filter"],
    ["pages/关系与权限/style.css", ".group-filter-row", ".group-status-filter"],
    ["pages/关系与权限/style.css", ".member-tabs", ".member-tabs button"],
    ["pages/关系与权限/style.css", ".view-tabs", ".tab"],
  ];

  for (const [relPath, trackSel, btnSel] of pairs) {
    const css = readCleanCss(relPath);
    const outerPx = getLastRadiusTokenPx(css, trackSel);
    const innerPx = getLastRadiusTokenPx(css, btnSel);
    assert.ok(outerPx !== null, `${relPath}: missing token radius on ${trackSel}`);
    assert.ok(innerPx !== null, `${relPath}: missing token radius on ${btnSel}`);
    assert.ok(
      outerPx > innerPx,
      `${relPath}: expected concentric ${trackSel} (${outerPx}px) > ${btnSel} (${innerPx}px)`
    );
  }
});
