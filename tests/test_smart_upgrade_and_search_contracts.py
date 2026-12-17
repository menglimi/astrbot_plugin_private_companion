"""Smart Upgrade & Global Search Contract Regression Suite.

Verifies:
- Smart Upgrade <-> Global Search bidirectional parity (aliasMismatches=0, unregisteredTiers=0,
  search badge + single-row preview jump, CEP gentle badge).
- host_options_api.py & _conf_schema.json coverage, allow_reset=True & override_fields
  across all 7 host option groups, background_streaming_policy="inherit" default/recommendation,
  and zero forbidden legacy keys.
- Search coverage audit pass across all active gates.
- Core <-> pc/mc/map bidirectional ?config_path= deep links.
- Optional co-located companion repository cross-checks via environment variables.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE_DIR = REPO_ROOT / "pages" / "陪伴小屋"


def _sibling_repo(env_name: str) -> Path | None:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_dir() else None


def _extract_experience_metadata() -> dict:
    script = r"""
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const pageDir = process.argv[1];
const readPage = name => fs.readFileSync(path.join(pageDir, name), "utf8");
const win = {
  location: { hash: "", search: "", href: "http://localhost/" },
  history: { replaceState() {}, pushState() {} },
  addEventListener() {},
  removeEventListener() {},
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  CompanionProduct: {
    scopeKey: () => "role-a",
    identity: () => ({ installation_id: "i", operator_id: "o" }),
    role: () => ({ reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
    windowRole: () => ({ role_id: "r1", reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
    selection: () => ({ target_id: "t1", bot_id: "b1", role_id: "r1" }),
    target: () => ({ target_id: "t1", bot_id: "b1", scope_kind: "private", participant_id: "u1", display_name: "测试" }),
    relative: v => v,
    request: async () => ({}),
  },
};
const doc = {
  readyState: "complete",
  documentElement: { dataset: {}, style: { setProperty() {} } },
  body: { classList: { toggle() {}, add() {}, remove() {} }, append() {} },
  head: { appendChild() {} },
  addEventListener() {},
  querySelector: () => null,
  querySelectorAll: () => [],
  getElementById: () => null,
  createElement: () => ({ setAttribute() {}, querySelector: () => null, querySelectorAll: () => [], append() {}, remove() {} }),
};
const ctx = vm.createContext({
  window: win, document: doc, globalThis: win, location: win.location, history: win.history,
  console, structuredClone, setTimeout, clearTimeout, requestAnimationFrame: cb => cb(),
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  crypto: { randomUUID: () => "uuid" },
  CSS: { escape: s => String(s) },
  Event: class {}, CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o?.detail; } },
  MutationObserver: class { observe() {} disconnect() {} },
  WeakMap, WeakSet, URLSearchParams, RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, Number, String, Boolean, Promise,
});
ctx.window = win;
win.window = win;

for (const f of [
  "shell.js", "page-guards.js", "search-catalog.generated.js", "search-engine.js",
  "config-tiers.js", "workbench-page.js", "config-editor.js", "reply-page.js",
  "host-options-page.js", "state-maintenance.js", "memory-settings-section.js",
  "perception-native-page.js", "contact-page.js", "appearance-page.js",
  "expression-page.js", "learning-page.js", "quota-workbench.js", "models-page.js",
  "image-materials-page.js", "maintenance-page.js", "laya-control-center.js",
  "decision-page.js", "understanding-page.js", "semantic-page.js",
  "role-profile-transfer.js", "soul-panel.js", "cep-authorization.js", "experience-presets.js",
]) {
  if (fs.existsSync(path.join(pageDir, f))) {
    vm.runInContext(readPage(f), ctx, { filename: f });
  }
}
const appSrc = readPage("app.js");
const cutoff = appSrc.indexOf("document.addEventListener('click'");
vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });

const exp = win.CompanionExperiencePresets;
const fields = Array.from(exp.EXPERIENCE_FIELDS, item => ({
  group: item.group,
  field: item.field,
  label: item.label,
  canonicalPath: item.canonicalPath,
  tier: item.tier,
  optional: Boolean(item.optional),
  natural: item.natural,
  aliasCount: (exp.settingAliases(item.canonicalPath) || []).length,
  resolvedTier: exp.resolveExperienceFieldTier(item.canonicalPath),
  searchResolved: Boolean(vm.runInContext(`searchResultForPath(${JSON.stringify(item.canonicalPath)})`, ctx)),
}));

const probeResult =
  vm.runInContext(`searchResultForPath("conversation.presentation.prompt_minimal_persona_mode")`, ctx)
  || vm.runInContext(`searchResultForPath("conversation.presentation.part_gap_mode")`, ctx);
const probeCanonical = probeResult?.entry?.dottedKey || "conversation.presentation.part_gap_mode";
const renderedRow = probeResult
  ? vm.runInContext(`renderSearchRowMarkup(${JSON.stringify(probeResult)}, 0, ["按模型输出速度"], true)`, ctx)
  : "";

const hostProbe = vm.runInContext(`searchResultForPath("model.background_streaming_policy")`, ctx);
const hostRenderedRow = hostProbe
  ? vm.runInContext(`renderSearchRowMarkup(${JSON.stringify(hostProbe)}, 1, ["后台流式"], false)`, ctx)
  : "";

const fakeBadges = [];
const fakeActionBtn = {
  querySelector: () => fakeBadges[0] || null,
  append(node) { fakeBadges.push(node); },
};
doc.querySelectorAll = sel => (sel === '[data-shell-section="action"]' ? [fakeActionBtn] : []);
doc.createElement = tag => ({
  tag,
  className: "",
  textContent: "",
  title: "",
  attrs: {},
  removed: false,
  setAttribute(k, v) { this.attrs[k] = v; },
  remove() { this.removed = true; fakeBadges.length = 0; },
});
vm.runInContext(`applyCepPendingBadge({ pendingCount: 2, label: "2 个扩展待确认" })`, ctx);
const cepBadgeCreated = fakeBadges[0] ? {
  className: fakeBadges[0].className,
  textContent: fakeBadges[0].textContent,
  ariaLabel: fakeBadges[0].attrs["aria-label"],
} : null;
vm.runInContext(`applyCepPendingBadge({ pendingCount: 0 })`, ctx);
const cepBadgeCleared = fakeBadges.length === 0;

const nativePlugins = Array.from(vm.runInContext("NATIVE_CONFIG_PLUGINS", ctx));

process.stdout.write(JSON.stringify({
  fields,
  related: Array.from(exp.RELATED_SETTINGS, r => r[0]),
  ecosystem: JSON.parse(JSON.stringify(exp.ECOSYSTEM_UPGRADE_LINKS)),
  probeCanonical,
  renderedRow,
  hostRenderedRow,
  cepBadgeCreated,
  cepBadgeCleared,
  nativePlugins,
}));
"""
    proc = subprocess.run(
        ["node", "-e", script, str(PAGE_DIR)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(proc.stdout)


def _walk_schema_paths(schema_obj: dict, prefix: str = "") -> set[str]:
    paths: set[str] = set()
    for key, spec in schema_obj.items():
        if not isinstance(spec, dict):
            continue
        full = f"{prefix}.{key}" if prefix else key
        if spec.get("type") == "object" and isinstance(spec.get("items"), dict):
            paths.update(_walk_schema_paths(spec["items"], full))
        else:
            paths.add(full)
    return paths


class SmartUpgradeAndSearchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.meta = _extract_experience_metadata()
        cls.schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))

    def test_smart_upgrade_search_bidirectional_badges_and_cep_indicator(self) -> None:
        fields = self.meta["fields"]
        self.assertGreaterEqual(len(fields), 65)

        alias_mismatches = [f["canonicalPath"] for f in fields if f["aliasCount"] <= 0]
        unregistered_tiers = [f["canonicalPath"] for f in fields if f["resolvedTier"] not in {"core", "advanced", "expert"}]

        self.assertEqual(alias_mismatches, [], f"aliasMismatches must be 0: {alias_mismatches}")
        self.assertEqual(unregistered_tiers, [], f"unregisteredTiers must be 0: {unregistered_tiers}")

        self.assertIn("search-exp-badge", self.meta["renderedRow"])
        self.assertIn(f'data-search-exp-preview="{self.meta["probeCanonical"]}"', self.meta["renderedRow"])
        self.assertIn("✨ 灵动升级", self.meta["renderedRow"])
        self.assertIn('data-search-exp-preview="model.background_streaming_policy"', self.meta["hostRenderedRow"])

        self.assertIsNotNone(self.meta["cepBadgeCreated"])
        self.assertEqual(self.meta["cepBadgeCreated"]["className"], "shell-cep-badge")
        self.assertEqual(self.meta["cepBadgeCreated"]["textContent"], "2")
        self.assertEqual(self.meta["cepBadgeCreated"]["ariaLabel"], "2 个扩展待确认")
        self.assertTrue(self.meta["cepBadgeCleared"])

    def test_upgrade_items_host_options_reset_and_defaults(self) -> None:
        from astrbot_host.host_options_api import (
            MODEL_RUNTIME_SPECS,
            POKE_FIELDS,
            RESETTABLE_HOST_GROUPS,
        )

        self.assertTrue(
            {"voice", "poke", "qq_pre_reply_reaction", "qq_emoji_react", "group_tool_budget", "laya_runtime", "model_runtime"}
            <= set(RESETTABLE_HOST_GROUPS)
        )
        for poke_key in (
            "super_poke_trigger_mode",
            "tool_max_times",
            "tool_rate_limit_per_min",
            "poke_pacing_min_ms",
            "poke_pacing_max_ms",
        ):
            self.assertIn(poke_key, POKE_FIELDS)
            self.assertIn(poke_key, self.schema["poke"]["items"])

        exp_paths = {f["canonicalPath"] for f in self.meta["fields"]}
        for name, (section, key, *_) in MODEL_RUNTIME_SPECS.items():
            expected_path = key if section is None else f"{section}.{key}"
            self.assertIn(expected_path, exp_paths, f"MODEL_RUNTIME_SPECS knob {name} missing from Smart Upgrade")

        bg_stream = next(f for f in self.meta["fields"] if f["canonicalPath"] == "model.background_streaming_policy")
        self.assertEqual(bg_stream["natural"], "inherit")
        if "background_streaming_policy" in self.schema.get("model", {}).get("items", {}):
            self.assertEqual(self.schema["model"]["items"]["background_streaming_policy"]["default"], "inherit")

        minimal = next(f for f in self.meta["fields"] if f["canonicalPath"] == "conversation.presentation.prompt_minimal_persona_mode")
        self.assertEqual(minimal["label"], "插件规则极简去客服味模式（100% 保留原角色人设）")
        self.assertFalse(minimal["optional"])

        required_paths = {
            "conversation.presentation.prompt_minimal_persona_mode",
            "conversation.presentation.first_person_thinking_monologue_enabled",
            "conversation.presentation.strip_trailing_bubble_comma",
            "conversation.presentation.part_gap_mode",
            "conversation.presentation.part_gap_ms",
            "conversation.presentation.group_talk_value",
            "runtime.pre_first_token_steering_enabled",
            "laya.lane_isolation_enabled",
            "laya.foreground_max_concurrency",
            "expression.learning.mmr_diversity_enabled",
            "expression.learning.top_level_text_only",
            "runtime.tool_result_compaction_preset",
            "runtime.tool_result_compaction_enabled",
            "model.thinking_empty_reply_continuation_enabled",
            "media.layered_image_decay_enabled",
            "model.background_streaming_policy",
            "model.background_temperature_locked",
            "poke.super_poke_trigger_mode",
            "poke.tool_max_times",
            "qq_pre_reply_reaction.enabled",
            "qq_emoji_react.max_per_message",
            "runtime.post_reply_sticker_context_borrow_enabled",
            "runtime.post_reply_sticker_placement_mode",
            "runtime.async_subagent_research_enabled",
            "runtime.async_subagent_timeout_seconds",
            "runtime.async_subagent_max_concurrent",
        }
        missing_required = sorted(required_paths - exp_paths)
        self.assertEqual(missing_required, [], f"Missing Smart Upgrade paths: {missing_required}")

        related_set = set(self.meta["related"])
        for cep_path in (
            "cep.role_identity.read",
            "cep.role_context.read",
            "cep.external_state.write",
            "cep.room_state.sync",
            "cep.device_context.read",
        ):
            self.assertIn(cep_path, related_set)

        blob = json.dumps(self.meta, ensure_ascii=False)
        self.assertNotIn("light_dual_brain", blob)
        self.assertNotIn("light_dual_brain", json.dumps(self.schema, ensure_ascii=False))

    def test_search_coverage_audit_passes(self) -> None:
        from tools.audit_search_coverage import run_audit

        report = run_audit()
        self.assertTrue(report["ok"], report.get("errors"))
        self.assertEqual(report["frontend"]["gate9_alias_mismatches"], 0)
        self.assertEqual(report["frontend"]["gate9_unregistered_tiers"], 0)

    def test_bidirectional_config_path_deep_links(self) -> None:
        self.assertTrue(
            {"astrbot_plugin_private_companion", "astrbot_plugin_memory_companion", "astrbot_plugin_map_companion"}
            <= set(self.meta["nativePlugins"])
        )
        app_src = (PAGE_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("config_path", app_src)
        self.assertIn("navigatePluginConfig", app_src)
        self.assertIn("openPluginConfig", app_src)

        core_repo = _sibling_repo("COMPANION_CORE_REPO")
        if core_repo is not None:
            core_test = core_repo / "dashboard" / "tests" / "pluginConfigSearch.test.mjs"
            if core_test.is_file():
                proc = subprocess.run(["node", "--test", str(core_test)], capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        map_repo = _sibling_repo("COMPANION_MAP_REPO")
        if map_repo is not None:
            map_test = map_repo / "tests" / "test_map_settings_search_ssot.mjs"
            if map_test.is_file():
                proc = subprocess.run(["node", "--test", str(map_test)], capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_l4_ecosystem_links_are_readonly_and_valid(self) -> None:
        eco_by_id = {card["id"]: card for card in self.meta["ecosystem"]}
        self.assertEqual(set(eco_by_id), {"mc", "map", "core", "android"})

        exp_src = (PAGE_DIR / "experience-presets.js").read_text(encoding="utf-8")
        self.assertNotIn("memory_companion/config", exp_src)
        self.assertNotIn("map_companion/config", exp_src)

        mc_repo = _sibling_repo("COMPANION_MC_REPO")
        if mc_repo is not None and (mc_repo / "_conf_schema.json").is_file():
            mc_paths = _walk_schema_paths(json.loads((mc_repo / "_conf_schema.json").read_text(encoding="utf-8-sig")))
            for item in eco_by_id["mc"]["items"]:
                self.assertIn(item["path"], mc_paths, f"Dead MC path: {item['path']}")

        map_repo = _sibling_repo("COMPANION_MAP_REPO")
        if map_repo is not None and (map_repo / "_conf_schema.json").is_file():
            map_paths = _walk_schema_paths(json.loads((map_repo / "_conf_schema.json").read_text(encoding="utf-8-sig")))
            for item in eco_by_id["map"]["items"]:
                self.assertIn(item["path"], map_paths, f"Dead Map path: {item['path']}")

        core_repo = _sibling_repo("COMPANION_CORE_REPO")
        if core_repo is not None and (core_repo / "astrbot" / "core" / "config" / "default.py").is_file():
            core_src = (core_repo / "astrbot" / "core" / "config" / "default.py").read_text(encoding="utf-8")
            for item in eco_by_id["core"]["items"]:
                self.assertRegex(core_src, rf'["\']{re.escape(item["path"])}["\']\s*:')

        android_repo = _sibling_repo("COMPANION_ANDROID_REPO")
        if android_repo is not None:
            reg_path = (
                android_repo / "app" / "src" / "main" / "java" / "com" / "companion" / "space"
                / "core" / "search" / "SettingSearchRegistry.kt"
            )
            if reg_path.is_file():
                reg_src = reg_path.read_text(encoding="utf-8")
                for item in eco_by_id["android"]["items"]:
                    self.assertIn(item["path"], reg_src)
                    if item.get("anchorKey"):
                        self.assertIn(item["anchorKey"], reg_src)


if __name__ == "__main__":
    unittest.main()
