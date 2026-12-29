"""Tier 1 CI Contract for Companion Cottage Config Search SSOT.

Verifies:
1. AST / FieldRegistry Parity Gate: every non-allowlisted user-facing config
   field in `companion_v2` FieldRegistry, `_conf_schema.json`, shipped native
   extensions, `AlbumRetentionPolicy`, and `model.streaming_policies` is
   searchable from the cold-start static search catalog.
2. Zero Non-CJK Label Gate & Zero Dead `cap-game` / 4-Extension Remnant Gate.
3. SSOT Route Accuracy & Zero Wrong-Domain Toast Gate (including runtime/voice/drift
   config keys and declarative prefix routing).
4. Static Cold-Start Bundle Freshness & Secret-Safety Gate.
5. `model_api.py` `background_streaming_policy` read/save validation roundtrip.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace
import unittest

from astrbot_host.model_api import TaskError, read_global_model_defaults, save_global_model_defaults
from astrbot_host.search_catalog import (
    CONF_SCHEMA_PATH,
    NATIVE_EXTENSIONS_ROOT,
    WEBUI_EXPOSED_SECTIONS,
    build_search_catalog,
    build_static_cold_search_catalog,
    resolve_plugin_config_meta,
)
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.host import application as app_mod
from companion_v2.memory.models import MemoryPolicy
from tools import sync_framework_page

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE_DIR = REPO_ROOT / "pages" / "陪伴小屋"
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# Explicitly documented allowlist of strictly deprecated, legacy compatibility,
# or internal machine-managed cache FieldRegistry keys (NEVER user-editable).
DEPRECATED_OR_CACHE_ALLOWLIST: frozenset[str] = frozenset({
    # Legacy compatibility flags superseded by modern multi-mode selects
    "conversation.presentation.private_debounce_semantic_enabled",
    "conversation.presentation.file_understanding_formats",
    # Deprecated flag: rule-based fallback segmentation is always enabled
    "conversation.presentation.rules_enabled",
    # Internal machine-managed translation cache blob (not a user setting)
    "conversation.image_output.translated_prompt_cache_json",
})

# Backend FieldRegistry group -> frontend search group mappings where the UI
# exposes the exact same field under a different canonical group name.
GROUP_EQUIVALENTS: dict[str, tuple[str, ...]] = {
    "role.profile": ("role_profile",),
    "relationship.profile": ("relationship_profile",),
    "conversation.busy_gate": ("busy_gate",),
    "conversation.image_output": ("image.output",),
    "conversation.image_review": ("image_review",),
    "conversation.media_quota": ("quota",),
    "conversation.perception": ("huawei.health",),
    "expression.reaction": ("reaction",),
    "model.budget": ("budget",),
    "conversation.recall": ("recall",),
    "conversation.relay": ("relay",),
    "conversation.web": ("web_understanding",),
    "conversation.screen": ("screen",),
    "conversation.group_participation": ("group_participation",),
    "role.life": ("life",),
    "role.library": ("library",),
    "role.wardrobe": ("wardrobe",),
    "role.qzone": ("qzone",),
    "role.knowledge": ("knowledge",),
    "private_access": ("private_access_installation",),
    "private.access": ("private_access", "private_access_installation"),
    "person.profile": ("person",),
}

# Exact cross-surface equivalents where a FieldRegistry field is canonically
# indexed under `_conf_schema.json` (`plugin_config.*`).
FIELD_ID_EQUIVALENTS: dict[str, str] = {
    "conversation.presentation.voice_fallback_provider_ids": "voice_reply.fallback_provider_ids",
    "conversation.presentation.voice_zh_fallback_provider_ids": "voice_reply.zh_fallback_provider_ids",
    "conversation.presentation.voice_ja_fallback_provider_ids": "voice_reply.ja_fallback_provider_ids",
    "conversation.presentation.voice_en_fallback_provider_ids": "voice_reply.en_fallback_provider_ids",
}


def _build_full_field_registry() -> FieldRegistry:
    registry = app_mod.extend_registry(
        FieldRegistry(version="ci-contract", fields=tuple(app_mod.life_configuration_fields())),
        MemoryPolicy(),
    )
    extra = tuple(
        f
        for f in (
            *app_mod.life_configuration_fields(),
            *app_mod.growth_configuration_fields(),
            *app_mod.skill_configuration_fields(),
            *app_mod.role_profile_configuration_fields(),
            *app_mod.relationship_profile_configuration_fields(),
            *app_mod.state_configuration_fields(),
            *app_mod.soul_configuration_fields(),
            *app_mod.reply_configuration_fields(SegmentationPolicy(), False, 0.0, VoiceReplyPolicy()),
            *app_mod.perception_configuration_fields(),
            *app_mod.person_configuration_fields(),
            *app_mod.person_learning_configuration_fields(),
            *app_mod.image_quota_configuration_fields(),
            *app_mod.image_review_configuration_fields(),
            *app_mod.image_output_configuration_fields(),
            *app_mod.expression_configuration_fields(),
            *app_mod.expression_private_configuration_fields(),
            *app_mod.expression_group_configuration_fields(),
            *app_mod.reaction_configuration_fields(),
            *app_mod.busy_gate_configuration_fields(),
            *app_mod.group_participation_configuration_fields(),
            *app_mod.knowledge_configuration_fields(),
            *app_mod.budget_configuration_fields(),
            *app_mod.screen_configuration_fields(),
            *app_mod.recall_configuration_fields(),
            *app_mod.web_configuration_fields(),
            *app_mod.library_configuration_fields(),
            *app_mod.reference_configuration_fields(),
            *app_mod.wardrobe_configuration_fields(),
            *app_mod.qzone_configuration_fields(),
            *app_mod.phone_configuration_fields(),
            *app_mod.private_access_configuration_fields(),
            *app_mod.group_access_configuration_fields(),
            *app_mod.relay_configuration_fields(),
            *app_mod.system_prompt_configuration_fields(),
            *app_mod.content_authoring_configuration_fields(),
            *app_mod.content_cover_configuration_fields(),
        )
        if f.field_id not in registry.fields
    )
    registry = FieldRegistry(version="ci-contract", fields=tuple(registry.fields.values()) + extra)
    return app_mod.with_contact_fields(registry)


def _collect_cold_start_frontend_entries() -> list[dict]:
    node_script = r"""
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const pageDir = path.join(process.argv[1], "pages", "陪伴小屋");
const readPage = f => fs.readFileSync(path.join(pageDir, f), "utf8");
const doc = {
  hidden: false,
  head: { appendChild() {} },
  body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} }, appendChild() {} },
  documentElement: { dataset: {} },
  addEventListener() {},
  removeEventListener() {},
  querySelector: () => null,
  querySelectorAll: () => [],
  getElementById: () => null,
  createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, appendChild() {} }),
};
const win = {
  document: doc,
  location: { hash: "", pathname: "/", search: "" },
  history: { replaceState() {}, pushState() {} },
  addEventListener() {},
  removeEventListener() {},
  scrollTo() {},
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  CompanionWorkbench: { escapeHTML: s => String(s ?? "") },
  CompanionProduct: {
    _scopeKind: "private",
    scopeKey: () => "audit",
    role: () => ({
      role_id: "r1",
      reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
      config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
      growth_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/growth",
    }),
    target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
    roleTarget: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
    targets: () => [],
    roleLabel: () => "角色",
    accountLabel: () => "账号",
    targetLabel: () => "私聊",
    connection: () => ({ state: "connected", label: "已连接" }),
    manifest: { extensions: [], providers: [] },
    extension: () => null,
    provider: () => null,
    capability: () => null,
    workspace: () => "",
    statusLabel: () => "",
    appearance: () => ({}),
    followLight: () => false,
    setAppearance: (_, v) => v,
    request: async () => ({}),
  },
};
const ctx = vm.createContext({
  window: win, document: doc, globalThis: win, location: win.location, history: win.history,
  console, structuredClone, setTimeout, clearTimeout, requestAnimationFrame: cb => cb(),
  matchMedia: win.matchMedia,
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  crypto: { randomUUID: () => "contract-uuid" },
  CSS: { escape: s => String(s) },
  Event: class {}, CustomEvent: class {}, MutationObserver: class { observe() {} disconnect() {} },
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
  "decision-page.js", "understanding-page.js", "role-profile-transfer.js", "soul-panel.js",
]) {
  vm.runInContext(readPage(f), ctx, { filename: f });
}
const appSrc = readPage("app.js");
const cutoff = appSrc.indexOf("document.addEventListener('click'");
vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
const entries = vm.runInContext("searchableConfigEntries()", ctx);
const out = entries.map(r => ({
  group: r.entry.group || "",
  field: r.entry.field || "",
  label: r.entry.label || "",
  aliases: Array.isArray(r.entry.aliases) ? r.entry.aliases : [],
  schemaPaths: Array.isArray(r.schemaPaths) ? r.schemaPaths : [],
  location: r.location || null,
}));
process.stdout.write(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "-e", node_script, str(REPO_ROOT)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(proc.stdout)


class ConfigSearchSSOTContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fe_entries = _collect_cold_start_frontend_entries()

    def test_tier1_field_registry_100_percent_searchable(self) -> None:
        registry = _build_full_field_registry()
        fe_pairs: set[tuple[str, str]] = set()
        fe_all_keys: set[str] = set()
        for item in self.fe_entries:
            g, f = item["group"], item["field"]
            fe_pairs.add((g, f))
            fe_all_keys.add(f)
            if g:
                fe_all_keys.add(f"{g}.{f}")
            for alias in item["aliases"]:
                fe_all_keys.add(alias)
            for sp in item["schemaPaths"]:
                fe_all_keys.add(sp)

        missing: list[str] = []
        for field_id, defn in sorted(registry.fields.items()):
            if field_id in DEPRECATED_OR_CACHE_ALLOWLIST:
                continue
            if field_id in fe_all_keys:
                continue
            equiv_id = FIELD_ID_EQUIVALENTS.get(field_id)
            if equiv_id and equiv_id in fe_all_keys:
                continue
            group = getattr(defn, "group", "") or (field_id.rsplit(".", 1)[0] if "." in field_id else "")
            short = field_id[len(group) + 1 :] if group and field_id.startswith(group + ".") else field_id
            candidate_groups = (group, *GROUP_EQUIVALENTS.get(group, ()))
            if any((cg, short) in fe_pairs for cg in candidate_groups):
                continue
            missing.append(field_id)

        self.assertEqual(
            missing,
            [],
            f"Unsearchable backend FieldRegistry keys ({len(missing)}): {missing[:25]}",
        )

        # Also assert non-FieldRegistry runtime/voice/drift user configs are indexed on cold start
        for required_key in (
            "album.retention.enabled",
            "album.retention.max_age_days",
            "album.retention.max_images",
            "album.retention.orphans",
            "models.surface.streaming_policies",
            "models.surface.background_streaming_policy",
            "models.surface.conversation_temperature",
            "models.surface.background_temperature_locked",
            "models.surface.network.download_proxy",
            "models.surface.network.use_environment_proxy",
            "models.surface.network.proxy_api_requests",
            "models.surface.content_policy_fallback",
            "models.surface.timeout_failover",
            "output.postprocess.mode",
            "output.postprocess.model",
            "output.postprocess.target_long_edge",
            "output.postprocess.timeout_seconds",
            "output.postprocess.executable",
            "output.postprocess.models_dir",
            "person.learning.acquaintance_learning_enabled",
            "poke.super_poke_enabled",
            "role.growth.read_enabled",
            "role.growth.proposals_enabled",
            "expression.learning.private.private_learning_enabled",
            "expression.learning.group.group_learning_enabled",
            "expression.learning.group.group_member_mode",
            "expression.learning.group.group_member_ids",
            "proactive.contact.important_dates",
        ):
            self.assertIn(required_key, fe_all_keys, f"Missing required SSOT key: {required_key}")

    def test_tier1_zero_non_cjk_labels_and_zero_dead_game_remnants(self) -> None:
        catalog = build_static_cold_search_catalog()
        non_cjk: list[str] = []
        for item in catalog["plugin_config"]:
            label = str(item.get("label") or "")
            if not CJK_RE.search(label):
                non_cjk.append(f"plugin_config:{item['path']}={label!r}")
        for ext in catalog["native_extensions"]:
            for item in ext["items"]:
                label = str(item.get("label") or "")
                if not CJK_RE.search(label):
                    non_cjk.append(f"native_ext.{ext['id']}:{item['path']}={label!r}")
        self.assertEqual(non_cjk, [], f"Non-CJK user-facing labels found: {non_cjk}")

        # Verify zero dead game / 4-extension remnants
        app_js = (PAGE_DIR / "app.js").read_text(encoding="utf-8")
        search_js = (PAGE_DIR / "search-engine.js").read_text(encoding="utf-8")
        self.assertNotIn("4 项原生扩展", app_js)
        self.assertNotIn("4 项扩展", app_js)
        self.assertNotIn("'棋桌'", app_js)
        self.assertNotIn('"棋桌"', search_js)
        self.assertIsNone(re.search(r"""["']cap-game["']""", app_js))
        self.assertIsNone(re.search(r"""["']cap-game["']""", search_js))

    def test_tier1_ssot_route_accuracy_and_zero_wrong_domain_toasts(self) -> None:
        catalog = build_static_cold_search_catalog()
        by_path = {item["path"]: item for item in catalog["plugin_config"]}
        wrong_toasts = ("运行期等待超时与任务槽位上限", "输入估算上限与输出限制参数")

        # Live cottage controls must NEVER carry hostConfigHint or point to .model-tabs
        for path, field, required_in_schema in (
            ("model.conversation_temperature", "conversation_temperature", True),
            ("model.background_temperature_locked", "background_temperature_locked", True),
            ("model.background_reasoning_policy", "background_reasoning_policy", True),
            ("model.background_streaming_policy", "background_streaming_policy", False),
        ):
            meta = resolve_plugin_config_meta(path)
            self.assertIsNotNone(meta, path)
            self.assertEqual(meta.ui_surface, "cottage_control", path)
            self.assertEqual(meta.route.tab, "models", path)
            self.assertEqual(meta.route.models_tab, "fn", path)
            self.assertIn(f'data-global-default-field="{field}"', meta.route.selector, path)
            self.assertFalse(meta.host_hint_override, path)
            if required_in_schema or path in by_path:
                item = by_path[path]
                self.assertEqual(item.get("ui_surface"), "cottage_control", path)
                loc = item.get("location") or {}
                self.assertEqual(loc.get("tab"), "models", path)
                self.assertEqual(loc.get("modelsTab"), "fn", path)
                self.assertIn(f'data-global-default-field="{field}"', loc.get("selector", ""), path)
                self.assertNotIn("hostConfigHint", loc, path)

        # Runtime config keys must route to their real semantic domains without wrong-domain toasts
        # (verify both declarative SSOT meta and generated catalog entry whenever present in schema)
        runtime_expectations = (
            ("runtime.group_talk_value", "decision", None, None),
            ("runtime.group_auto_quote_policy", "expression", None, None),
            ("runtime.post_reply_sticker_enabled", "decision", "laya", None),
            ("runtime.tool_result_compaction_preset", "maintenance", "cache", None),
            ("runtime.group_tool_discovery_enabled", "decision", None, None),
        )
        for path, exp_tab, exp_subtab, exp_expr_mod in runtime_expectations:
            meta = resolve_plugin_config_meta(path)
            self.assertIsNotNone(meta, path)
            self.assertEqual(meta.route.tab, exp_tab, path)
            if exp_subtab is not None:
                self.assertEqual(meta.route.subtab, exp_subtab, path)
            if exp_expr_mod is not None:
                self.assertEqual(meta.route.expression_module, exp_expr_mod, path)
            for bad in wrong_toasts:
                self.assertNotIn(bad, str(meta.host_hint_override or ""), f"Wrong-domain toast on {path}")
            if path in by_path:
                loc = by_path[path]["location"]
                self.assertEqual(loc["tab"], exp_tab, path)
                if exp_subtab is not None:
                    self.assertEqual(loc["subtab"], exp_subtab, path)
                if exp_expr_mod is not None:
                    self.assertEqual(loc["expressionModule"], exp_expr_mod, path)

        for path in (
            "model.conversation_temperature",
            "model.background_temperature_locked",
            "model.background_streaming_policy",
            "runtime.group_talk_value",
            "runtime.group_auto_quote_policy",
            "runtime.tool_result_compaction_preset",
            "runtime.post_reply_sticker_enabled",
            "runtime.group_tool_discovery_enabled",
        ):
            if path in by_path:
                hint = str((by_path[path].get("location") or {}).get("hostConfigHint") or "")
                for bad in wrong_toasts:
                    self.assertNotIn(bad, hint, f"Wrong-domain toast on {path}: {hint}")

        # Declarative runtime/voice/drift prefix auto-discovery (future-proof across sibling branches)
        voice_drift_meta = resolve_plugin_config_meta("voice_reply.voice_drift_bridge_mode")
        self.assertIsNotNone(voice_drift_meta)
        self.assertEqual(voice_drift_meta.route.tab, "expression")
        self.assertEqual(voice_drift_meta.route.expression_module, "expression-voice")
        voice_ambient_meta = resolve_plugin_config_meta("voice_reply.voice_group_ambient_max_stale_seconds")
        self.assertIsNotNone(voice_ambient_meta)
        self.assertEqual(voice_ambient_meta.route.expression_module, "expression-voice")
        sticker_score_meta = resolve_plugin_config_meta("runtime.post_reply_sticker_min_score")
        self.assertIsNotNone(sticker_score_meta)
        self.assertEqual(sticker_score_meta.ui_surface, "cottage_control")
        self.assertEqual(sticker_score_meta.route.tab, "decision")
        self.assertEqual(sticker_score_meta.route.decision_view, "laya")
        self.assertIn("data-search-key=\"runtime.post_reply_sticker_min_score\"", sticker_score_meta.route.selector)
        kv_meta = resolve_plugin_config_meta("runtime.kv_history_compaction_enabled")
        self.assertIsNotNone(kv_meta)
        self.assertEqual(kv_meta.route.subtab, "cache")

    def test_template_list_children_are_searchable_in_the_static_catalog(self):
        catalog = build_static_cold_search_catalog()
        aliases = {item["path"]: item.get("aliases", []) for item in catalog["plugin_config"]}
        fields = {"extension_id", "role_id", "user_id", "window_id"}
        self.assertTrue(fields.issubset(aliases["cep_v2_activity_grants"]))
        live = next(item for item in catalog["native_extensions"] if item["id"] == "live")
        hotkeys = next(item for item in live["items"] if item["path"] == "l2d_hotkeys")
        self.assertIn("hotkey_id", hotkeys["aliases"])

    def test_tier1_static_cold_catalog_fresh_and_secret_free(self) -> None:
        # Must stay in sync with tools/sync_framework_page.py --check
        changed = sync_framework_page.publish(check=True)
        self.assertEqual(changed, [], f"Generated bundles/catalog out of sync: {changed}")

        cold_catalog = build_static_cold_search_catalog()
        for item in cold_catalog["plugin_config"]:
            self.assertNotIn("current_value", item, f"Static bundle must not embed runtime current_value: {item['path']}")

        generated_text = (PAGE_DIR / "search-catalog.generated.js").read_text(encoding="utf-8")
        self.assertIn("window.CompanionStaticSearchCatalog=", generated_text)
        self.assertNotIn('"current_value"', generated_text)
        # Ensure live catalog with a secret value does not leak secrets into static bundle
        fake_ctrl = SimpleNamespace(config={"service_balance": {"api_key": "sk-secret-do-not-leak"}})
        live = build_search_catalog(fake_ctrl)
        self.assertNotIn("sk-secret-do-not-leak", json.dumps(live, ensure_ascii=False))
        self.assertNotIn("sk-secret-do-not-leak", generated_text)

    def test_tier1_model_api_background_streaming_policy_roundtrip(self) -> None:
        config = {"model": {"provider_id": "p1", "background_streaming_policy": "inherit"}}
        providers = [
            SimpleNamespace(provider_config={"id": "p1", "name": "Primary"}, meta=lambda: SimpleNamespace(id="p1", provider_type="chat_completion")),
        ]
        ctx = SimpleNamespace(
            get_all_providers=lambda: list(providers),
            get_provider_by_id=lambda pid: next((p for p in providers if p.meta().id == pid), None),
        )

        def save_plugin_config(candidate):
            config.clear()
            config.update(candidate)

        controller = SimpleNamespace(
            config=config,
            context=ctx,
            settings_error=None,
            save_plugin_config=save_plugin_config,
            status=lambda: {"state": "running", "accepting": True},
        )

        defaults = read_global_model_defaults(controller)
        self.assertEqual(defaults["background_streaming_policy"], "inherit")

        for mode in ("off", "on", "inherit"):
            result = asyncio.run(
                save_global_model_defaults(
                    controller,
                    {
                        "provider_id": "p1",
                        "fallback_provider_id": "",
                        "background_streaming_policy": mode,
                    },
                )
            )
            self.assertTrue(result["saved"])
            self.assertEqual(result["global_defaults"]["background_streaming_policy"], mode)
            self.assertEqual(read_global_model_defaults(controller)["background_streaming_policy"], mode)

        with self.assertRaises(TaskError):
            asyncio.run(
                save_global_model_defaults(
                    controller,
                    {
                        "provider_id": "p1",
                        "fallback_provider_id": "",
                        "background_streaming_policy": "invalid_mode",
                    },
                )
            )


if __name__ == "__main__":
    unittest.main()
