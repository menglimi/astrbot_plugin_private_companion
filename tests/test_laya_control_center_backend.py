"""Tests for Laya Control Center v2 backend contracts:

1. ``GET/POST /host-options`` + ``/host-options/laya_runtime`` + read-only ``dsh_tasks``
   plus live-reader propagation into cached private semantic debounce classifiers.
2. ``_conf_schema.json`` registration for ``runtime.post_reply_sticker_min_score`` and
   ``runtime.post_reply_sticker_probability``.
3. ``astrbot_host/laya_manifest.py`` + ``ModelWebAPI.laya_status`` / ``laya_save``
   decorations (``intent_bundle_manifest`` + read-only duck-typed ``memory_companion_laya``).
4. ``astrbot_host/laya_dry_run.py`` zero-side-effect preview modules:
   ``group_view_rhythm``, ``post_reply_sticker``, and ``temporal_recall_scope``.
"""

from __future__ import annotations

import ast
import asyncio
import atexit
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

_previous_astrbot_root = os.environ.get("ASTRBOT_ROOT")
_astrbot_test_root = TemporaryDirectory(prefix="companion-v2-laya-cc-", ignore_cleanup_errors=True)
os.environ["ASTRBOT_ROOT"] = _astrbot_test_root.name


def _cleanup_astrbot_test_root():
    try:
        _astrbot_test_root.cleanup()
    except OSError:
        pass
    if _previous_astrbot_root is None:
        os.environ.pop("ASTRBOT_ROOT", None)
    else:
        os.environ["ASTRBOT_ROOT"] = _previous_astrbot_root


atexit.register(_cleanup_astrbot_test_root)

try:
    from astrbot_host.core_reply_outbound import maybe_select_post_reply_sticker
except ImportError:
    maybe_select_post_reply_sticker = None
from astrbot_host.host_options_api import HostOptionsWebAPI, LAYA_RUNTIME_FIELDS
from astrbot_host.laya_client import LayaDecisionClient
from astrbot_host.laya_dry_run import run_laya_dry_run
from astrbot_host.laya_manifest import (
    GAME_COMPANION_PLUGIN_ID,
    MAP_COMPANION_PLUGIN_ID,
    MEMORY_COMPANION_PLUGIN_ID,
    VIDEO_WATCH_PLUGIN_ID,
    decorate_laya_payload,
    ecosystem_laya_status,
    intent_bundle_manifest,
    memory_companion_laya_status,
)
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.private_semantic_debounce import (
    LayaTurnCompleteness,
    LocalCompleteness,
    apply_semantic_debounce_options,
)
from companion_v2.conversation.forwards.models import ForwardIntakePolicy
from companion_v2.conversation.pokes import PokePolicy
from companion_v2.decision.schemas import TEMPORAL_RECALL_SCOPE_CHOICES
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.decision.turn_intent_bundle import (
    ALL_BUNDLE_HEADS,
    CONDITIONAL_HEADS,
    CORE_HEADS,
)
try:
    from companion_v2.expression.post_reply_sticker import PostReplyStickerMatcher
except ImportError:
    PostReplyStickerMatcher = None


REPO_ROOT = Path(__file__).resolve().parents[1]
CARD_KEYS = (
    "module",
    "label",
    "verdict",
    "tone",
    "summary",
    "confidence",
    "latency_ms",
    "engine",
    "fallback_reason",
    "skipped_reason",
)


class _StubAstrBotContext:
    """Minimal AstrBot context stub returning deterministic Laya answers."""

    def __init__(self, *, override_answers: dict | None = None, raise_on: set[str] | None = None, stars=()):
        self._override = dict(override_answers or {})
        self._raise_on = set(raise_on or ())
        self._stars = tuple(stars)
        provider = NS(
            id="stub-laya",
            provider_config={"id": "stub-laya", "type": "custom_decision", "model": "stub-small"},
            meta=lambda: NS(id="stub-laya", model="stub-small", type="custom_decision"),
        )
        self.provider_manager = NS(
            decision_provider_insts=[provider],
            curr_decision_provider_inst=provider,
            curr_decision_provider_id="stub-laya",
        )
        self.decision = NS(ask=self._ask)

    def get_all_stars(self):
        return self._stars

    async def _ask(self, questions, state, *, provider_id=None, **_kwargs):
        if any(key in self._raise_on for key in questions):
            raise RuntimeError("simulated laya error")
        answers = {}
        for key, spec in questions.items():
            if key in self._override:
                answers[key] = self._override[key]
                continue
            criteria = spec.get("criteria") if isinstance(spec, dict) else None
            first_choice = next(iter(criteria.keys()), "none") if isinstance(criteria, dict) else "none"
            answers[key] = {"choice": first_choice, "confidence": 0.88}
        return answers


class LayaRuntimeSchemaTests(unittest.TestCase):
    def test_post_reply_sticker_thresholds_registered_in_conf_schema(self):
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        runtime_items = schema["runtime"]["items"]
        keys = list(runtime_items.keys())
        self.assertIn("post_reply_sticker_min_score", runtime_items)
        self.assertIn("post_reply_sticker_probability", runtime_items)

        min_idx = keys.index("post_reply_sticker_min_score")
        self.assertEqual(keys[min_idx + 1], "post_reply_sticker_probability")
        if "post_reply_sticker_enabled" in runtime_items:
            enabled_idx = keys.index("post_reply_sticker_enabled")
            self.assertEqual(keys[enabled_idx + 1], "post_reply_sticker_min_score")
            self.assertEqual(keys[enabled_idx + 2], "post_reply_sticker_probability")

        min_score = runtime_items["post_reply_sticker_min_score"]
        self.assertEqual(min_score["description"], "顺手配表情最低契合度")
        self.assertEqual(min_score["type"], "float")
        self.assertEqual(min_score["default"], 0.74)
        self.assertEqual(min_score["min"], 0.0)
        self.assertEqual(min_score["max"], 1.0)
        self.assertTrue(str(min_score.get("hint") or "").strip())

        prob = runtime_items["post_reply_sticker_probability"]
        self.assertEqual(prob["description"], "顺手配表情触发概率")
        self.assertEqual(prob["type"], "float")
        self.assertEqual(prob["default"], 0.38)
        self.assertEqual(prob["min"], 0.0)
        self.assertEqual(prob["max"], 1.0)
        self.assertTrue(str(prob.get("hint") or "").strip())


class LayaRuntimeHostOptionsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = {"voice_reply": {"enabled": False}, "poke": {}, "runtime": {}}
        self.saved = []
        self.refreshed = 0
        self.policy = ForwardIntakePolicy()

        self.laya_debounce = LayaTurnCompleteness(lambda: None, options={"maximum_wait_ms": 15000})
        # Create an unstarted LocalCompleteness stub without spawning background model loading
        self.onnx_debounce = object.__new__(LocalCompleteness)
        self.onnx_debounce.threshold = 0.8
        self.onnx_debounce.wait_seconds = 15.0
        self.onnx_debounce.timeout = 1.5
        self.fake_plugin = NS(
            _private_debounce=NS(laya_semantic=self.laya_debounce, semantic=self.onnx_debounce)
        )

        outer = self

        class _PluginSaver:
            def __init__(self, plugin):
                self._private_debounce = plugin._private_debounce

            def save_plugin_config(self, candidate):
                outer.saved.append(candidate)
                outer.config.clear()
                outer.config.update(candidate)

        self._saver = _PluginSaver(self.fake_plugin)

        def refresh():
            self.refreshed += 1

        self.controller = NS(
            config=self.config,
            runtime=NS(installation_id="laya-cc-installation"),
            _control_lock=asyncio.Lock(),
            _terminated=False,
            now=lambda: None,
            save_plugin_config=self._saver.save_plugin_config,
            refresh_settings=refresh,
            settings_error=None,
            poke_policy=PokePolicy(),
            settings=NS(forward_intake=self.policy),
            session=NS(bridge=NS(forward_intake=self.policy)),
            last_session=None,
        )
        self.api = HostOptionsWebAPI(self.controller)

    async def call(self, name, body=None, *, username="administrator"):
        payload = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
        req = NS(username=username, query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.host_options_api.request", req), \
             patch("astrbot_host.host_options_api.require_management_operator", return_value=object()):
            return await getattr(self.api, name)()

    async def snapshot(self):
        resp = await self.call("status")
        self.assertEqual(resp["status"], "ok", resp)
        return resp["data"]

    async def test_get_defaults_and_read_only_dsh_tasks(self):
        data = await self.snapshot()
        self.assertEqual(set(data["laya_runtime"]), set(LAYA_RUNTIME_FIELDS))
        self.assertEqual(
            data["laya_runtime"],
            {
                "post_reply_sticker_enabled": False,
                "post_reply_sticker_inline_after_text": False,
                "post_reply_sticker_min_score": 0.74,
                "post_reply_sticker_probability": 0.38,
                "post_reply_sticker_placement_mode": "after_text",
                "post_reply_sticker_context_borrow_enabled": False,
                "post_reply_sticker_aesthetic_gate_enabled": True,
                "post_reply_sticker_aesthetic_min_alignment": 0.32,
                "semantic_debounce_maximum_wait_ms": 15000,
                "semantic_debounce_threshold": 0.8,
                "semantic_debounce_inference_timeout_ms": 1500,
                "semantic_debounce_model_dir": "",
            },
        )
        self.assertEqual(data["dsh_tasks"], {"enabled": False})
        self.assertIn("laya_runtime", data["edit_tokens"])
        self.assertEqual(len(data["edit_tokens"]["laya_runtime"]), 64)
        self.assertEqual(data["apply_modes"]["laya_runtime"], "immediate_next_input")

        self.config["dsh_tasks"] = {"enabled": True}
        data_enabled = await self.snapshot()
        self.assertEqual(data_enabled["dsh_tasks"], {"enabled": True})

        # Malformed dsh_tasks never breaks GET host-options
        self.config["dsh_tasks"] = "broken"
        data_malformed = await self.snapshot()
        self.assertEqual(data_malformed["dsh_tasks"], {"enabled": False})

    async def test_round_trip_subset_full_save_and_live_reader_propagation(self):
        current = await self.snapshot()
        token1 = current["edit_tokens"]["laya_runtime"]

        # Partial subset: sticker keys only
        resp = await self.call(
            "laya_runtime",
            {
                "edit_token": token1,
                "changes": {
                    "post_reply_sticker_enabled": True,
                    "post_reply_sticker_min_score": 0.82,
                    "post_reply_sticker_probability": 0.55,
                },
            },
        )
        self.assertEqual(resp["status"], "ok", resp)
        self.assertTrue(resp["data"]["saved"])
        self.assertEqual(resp["data"]["apply_mode"], "immediate_next_input")
        self.assertEqual(self.refreshed, 1)
        self.assertIs(self.config["runtime"]["post_reply_sticker_enabled"], True)
        self.assertEqual(self.config["runtime"]["post_reply_sticker_min_score"], 0.82)
        self.assertEqual(self.config["runtime"]["post_reply_sticker_probability"], 0.55)
        self.assertNotIn("private_debounce_semantic", self.config)

        # Verify live outbound reader picks up the saved runtime keys directly when sibling module is present
        if PostReplyStickerMatcher is not None and maybe_select_post_reply_sticker is not None:
            matcher = PostReplyStickerMatcher()
            decision = maybe_select_post_reply_sticker(
                None,
                {"turn_posture": "casual", "sticker_pref_signal": "none"},
                reply_text="哈哈太棒啦",
                candidates=[{"id": "stk-1", "score": 0.80, "dual_score": 0.80}],
                settings=self.config["runtime"],
                matcher=matcher,
                seed="seed-1",
            )
            # 0.80 < saved min_score 0.82 -> rejected by updated min_score
            self.assertFalse(decision.selected)
            self.assertIn(decision.reason, {"below_min_score", "probability_skip"})

        # Stale edit token rejected with conflict
        conflict = await self.call(
            "laya_runtime",
            {"edit_token": token1, "changes": {"semantic_debounce_maximum_wait_ms": 20000}},
        )
        self.assertEqual(conflict["status"], "error")
        self.assertEqual(conflict["data"]["code"], "host_options_conflict")

        # Save semantic debounce keys with fresh token -> propagates to cached live debounce classifiers
        token2 = resp["data"]["edit_tokens"]["laya_runtime"]
        resp2 = await self.call(
            "laya_runtime",
            {
                "edit_token": token2,
                "changes": {
                    "semantic_debounce_maximum_wait_ms": 24000,
                    "semantic_debounce_threshold": 0.65,
                    "semantic_debounce_inference_timeout_ms": 2200,
                },
            },
        )
        self.assertEqual(resp2["status"], "ok", resp2)
        self.assertEqual(self.refreshed, 2)
        self.assertEqual(self.config["private_debounce_semantic"]["maximum_wait_ms"], 24000)
        self.assertEqual(self.config["private_debounce_semantic"]["threshold"], 0.65)
        self.assertEqual(self.config["private_debounce_semantic"]["inference_timeout_ms"], 2200)
        self.assertAlmostEqual(self.laya_debounce.wait_seconds, 24.0)
        self.assertAlmostEqual(self.onnx_debounce.wait_seconds, 24.0)
        self.assertAlmostEqual(self.onnx_debounce.threshold, 0.65)
        self.assertAlmostEqual(self.onnx_debounce.timeout, 2.2)

    async def test_strict_type_and_range_validation(self):
        invalid_payloads = [
            {"post_reply_sticker_enabled": 1},
            {"post_reply_sticker_enabled": "true"},
            {"post_reply_sticker_min_score": True},
            {"post_reply_sticker_min_score": -0.01},
            {"post_reply_sticker_min_score": 1.01},
            {"post_reply_sticker_probability": -0.1},
            {"post_reply_sticker_probability": 1.5},
            {"post_reply_sticker_placement_mode": "invalid_mode"},
            {"post_reply_sticker_placement_mode": 123},
            {"post_reply_sticker_context_borrow_enabled": "yes"},
            {"post_reply_sticker_context_borrow_enabled": 1},
            {"semantic_debounce_maximum_wait_ms": True},
            {"semantic_debounce_maximum_wait_ms": 9},
            {"semantic_debounce_maximum_wait_ms": 120001},
            {"semantic_debounce_maximum_wait_ms": 15000.0},
            {"semantic_debounce_threshold": 0},
            {"semantic_debounce_threshold": 0.0},
            {"semantic_debounce_threshold": 1.01},
            {"semantic_debounce_threshold": False},
            {"semantic_debounce_inference_timeout_ms": 9},
            {"semantic_debounce_inference_timeout_ms": 10001},
            {"semantic_debounce_inference_timeout_ms": 1500.5},
            {"unknown_field": 1},
            {"dsh_tasks": {"enabled": True}},
        ]
        current = await self.snapshot()
        token = current["edit_tokens"]["laya_runtime"]
        for changes in invalid_payloads:
            with self.subTest(changes=changes):
                resp = await self.call("laya_runtime", {"edit_token": token, "changes": changes})
                self.assertEqual(resp["status"], "error", f"expected rejection for {changes}: {resp}")
                self.assertIn(resp["data"]["code"], {"host_options_invalid", "host_options_request_invalid"})
        self.assertEqual(self.saved, [])

        # Boundary acceptance: exact endpoints work
        ok = await self.call(
            "laya_runtime",
            {
                "edit_token": token,
                "changes": {
                    "post_reply_sticker_min_score": 0.0,
                    "post_reply_sticker_probability": 1.0,
                    "semantic_debounce_maximum_wait_ms": 10,
                    "semantic_debounce_threshold": 1.0,
                    "semantic_debounce_inference_timeout_ms": 10000,
                },
            },
        )
        self.assertEqual(ok["status"], "ok", ok)

    def test_apply_semantic_debounce_options_clamps_extensions_for_short_wait(self):
        laya = LayaTurnCompleteness(lambda: None, options={"maximum_wait_ms": 15000})
        manager = NS(laya_semantic=laya, semantic=None)
        changed = apply_semantic_debounce_options(manager, {"maximum_wait_ms": 500})
        self.assertTrue(changed)
        self.assertAlmostEqual(laya.wait_seconds, 0.5)
        self.assertAlmostEqual(laya.unfinished_extension_seconds, 0.5)
        self.assertAlmostEqual(laya.uncertain_extension_seconds, 0.5)


class LayaManifestAndModelDecorationTests(unittest.IsolatedAsyncioTestCase):
    def test_intent_bundle_manifest_matches_live_registry(self):
        manifest = intent_bundle_manifest()
        self.assertEqual(manifest["core_heads"], list(CORE_HEADS))
        self.assertEqual(manifest["conditional_heads"], list(CONDITIONAL_HEADS))
        self.assertEqual(manifest["head_count"], len(ALL_BUNDLE_HEADS))
        self.assertEqual(manifest["head_count"], 22)

    def test_laya_manifest_never_imports_memory_companion(self):
        src = (REPO_ROOT / "astrbot_host" / "laya_manifest.py").read_text(encoding="utf-8")
        tree = ast.parse(src, filename="laya_manifest.py")
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("memory_companion", alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("memory_companion", node.module)

    def test_memory_companion_laya_absent_config_and_snapshot_paths(self):
        # 1. Absent paths
        for ctx in (
            None,
            NS(),
            NS(get_all_stars=lambda: ()),
            NS(get_all_stars=lambda: (NS(name=MEMORY_COMPANION_PLUGIN_ID, activated=False, star_cls=NS(config={})),)),
            NS(get_all_stars=lambda: (_ for _ in ()).throw(RuntimeError("boom"))),
        ):
            status = memory_companion_laya_status(ctx)
            self.assertEqual(
                status,
                {
                    "detected": False,
                    "source": "absent",
                    "recall_gate_mode": None,
                    "recall_gate_timeout_seconds": None,
                    "write_gate_engine": None,
                    "write_gate_async_timeout_seconds": None,
                    "enable_p5_b1_recall_gate": None,
                    "summary_worthiness_gate_enabled": None,
                    "temporal_llm_fallback_enabled": None,
                    "temporal_llm_provider_id": None,
                    "first_person_verifier_timeout_seconds": None,
                },
            )

        # 2. Config fallback path (direct star.config)
        mc_cfg = {
            "recall_gate": {"mode": "laya_only", "timeout_seconds": 1.5},
            "memory_capture": {"write_gate_engine": "auto_jev", "write_gate_async_timeout_seconds": 4.5},
            "private_companion_bridge": {"enable_p5_b1_recall_gate": True},
            "memory_summary": {"worthiness_gate_enabled": False},
            "retrieval": {"temporal_llm_fallback_enabled": True},
            "memory_assertions": {"first_person_verifier_timeout_seconds": 28.0},
        }
        ctx_cfg = NS(
            get_all_stars=lambda: (
                NS(root_dir_name=MEMORY_COMPANION_PLUGIN_ID, activated=True, star_cls=NS(config=mc_cfg)),
            )
        )
        self.assertEqual(
            memory_companion_laya_status(ctx_cfg),
            {
                "detected": True,
                "source": "config",
                "recall_gate_mode": "laya_only",
                "recall_gate_timeout_seconds": 1.5,
                "write_gate_engine": "auto_jev",
                "write_gate_async_timeout_seconds": 4.5,
                "enable_p5_b1_recall_gate": True,
                "summary_worthiness_gate_enabled": False,
                "temporal_llm_fallback_enabled": True,
                "temporal_llm_provider_id": None,
                "first_person_verifier_timeout_seconds": 28.0,
            },
        )

        # 2b. Real MC shape: star.service.config.raw (ConfigView wrapper)
        ctx_service_cfg = NS(
            get_registered_star=lambda pid: (
                NS(activated=True, star_cls=NS(service=NS(config=NS(raw=mc_cfg))))
                if pid == MEMORY_COMPANION_PLUGIN_ID
                else None
            )
        )
        self.assertEqual(memory_companion_laya_status(ctx_service_cfg)["source"], "config")
        self.assertEqual(memory_companion_laya_status(ctx_service_cfg)["recall_gate_mode"], "laya_only")

        # 3. Snapshot preferred over config (with per-field fallback to config if snapshot omits a key)
        mc_star = NS(
            config=mc_cfg,
            laya_gate_status_snapshot=lambda: {
                "recall_gate_mode": "auto",
                "recall_gate_timeout_seconds": 0.9,
                "write_gate_engine": "rules_only",
                "enable_p5_b1_recall_gate": False,
            },
        )
        ctx_snap = NS(
            get_all_stars=lambda: (NS(name=MEMORY_COMPANION_PLUGIN_ID, activated=True, star_cls=mc_star),)
        )
        self.assertEqual(
            memory_companion_laya_status(ctx_snap),
            {
                "detected": True,
                "source": "snapshot",
                "recall_gate_mode": "auto",
                "recall_gate_timeout_seconds": 0.9,
                "write_gate_engine": "rules_only",
                "enable_p5_b1_recall_gate": False,
                "summary_worthiness_gate_enabled": False,
                "write_gate_async_timeout_seconds": 4.5,
                "temporal_llm_fallback_enabled": True,
                "temporal_llm_provider_id": None,
                "first_person_verifier_timeout_seconds": 28.0,
            },
        )

        # 4. Raising snapshot degrades cleanly to config without raising
        mc_broken_snap = NS(
            config=mc_cfg,
            laya_gate_status_snapshot=lambda: (_ for _ in ()).throw(RuntimeError("snapshot failed")),
        )
        ctx_fallback = NS(
            get_all_stars=lambda: (NS(name=MEMORY_COMPANION_PLUGIN_ID, activated=True, star_cls=mc_broken_snap),)
        )
        fb = memory_companion_laya_status(ctx_fallback)
        self.assertTrue(fb["detected"])
        self.assertEqual(fb["source"], "config")
        self.assertEqual(fb["recall_gate_mode"], "laya_only")

    def test_ecosystem_laya_status_detects_map_video_game_plugins(self):
        map_star = NS(config={"autonomy": {"scene_auto_decision_gate": "laya_auto"}})
        video_star = NS(
            config={"decision": {"provider_id": "laya-v1", "enabled_scenes": ["danmaku", "summary"]}}
        )
        game_star = NS(
            config={
                "decision": {
                    "enabled": True,
                    "adapter": "laya",
                    "provider_id": "laya-game",
                    "model": "qwen-fast",
                    "timeout_seconds": 3.5,
                }
            }
        )
        ctx = NS(
            get_all_stars=lambda: (
                NS(name=MAP_COMPANION_PLUGIN_ID, activated=True, star_cls=map_star),
                NS(name=VIDEO_WATCH_PLUGIN_ID, activated=True, star_cls=video_star),
                NS(name=GAME_COMPANION_PLUGIN_ID, activated=True, star_cls=game_star),
            )
        )
        eco = ecosystem_laya_status(ctx)
        self.assertTrue(eco["map_companion"]["detected"])
        self.assertEqual(eco["map_companion"]["scene_auto_decision_gate"], "laya_auto")
        self.assertTrue(eco["video_watch"]["detected"])
        self.assertEqual(eco["video_watch"]["provider_id"], "laya-v1")
        self.assertEqual(eco["video_watch"]["enabled_scenes"], ["danmaku", "summary"])
        self.assertTrue(eco["game_companion"]["detected"])
        self.assertTrue(eco["game_companion"]["enabled"])
        self.assertEqual(eco["game_companion"]["adapter"], "laya")
        self.assertEqual(eco["game_companion"]["timeout_seconds"], 3.5)

        empty = ecosystem_laya_status(None)
        self.assertFalse(empty["map_companion"]["detected"])
        self.assertFalse(empty["video_watch"]["detected"])
        self.assertFalse(empty["game_companion"]["detected"])

    async def test_model_api_laya_status_and_save_include_manifest_and_mc_laya(self):
        with TemporaryDirectory() as tmp:
            mc_star = NS(
                laya_gate_status_snapshot=lambda: {
                    "recall_gate_mode": "auto",
                    "recall_gate_timeout_seconds": 1.2,
                    "write_gate_engine": "auto_jev",
                    "enable_p5_b1_recall_gate": True,
                    "summary_worthiness_gate_enabled": True,
                }
            )
            ctx = NS(
                get_all_stars=lambda: (NS(name=MEMORY_COMPANION_PLUGIN_ID, activated=True, star_cls=mc_star),)
            )
            controller = NS(
                data_root=Path(tmp),
                context=ctx,
                config={},
                runtime=None,
                session=None,
                last_session=None,
                _control_lock=asyncio.Lock(),
                _terminated=False,
            )
            api = ModelWebAPI(controller)
            api._run_authorized_read = AsyncMock(side_effect=lambda fn, *a, **kw: fn())

            status_resp = await api.laya_status()
            self.assertEqual(status_resp["status"], "ok", status_resp)
            sdata = status_resp["data"]
            self.assertEqual(sdata["intent_bundle_manifest"]["head_count"], len(ALL_BUNDLE_HEADS))
            self.assertTrue(sdata["memory_companion_laya"]["detected"])
            self.assertEqual(sdata["memory_companion_laya"]["source"], "snapshot")
            self.assertEqual(sdata["memory_companion_laya"]["recall_gate_mode"], "auto")

            rev = sdata["revision"]
            req_body = json.dumps({"revision": rev, "changes": {"timeout_seconds": 15}}).encode("utf-8")
            req = NS(username="admin", query={}, body=AsyncMock(return_value=req_body))
            with patch("astrbot_host.model_api.request", req), \
                 patch("astrbot_host.model_api.invalidate_perception_cache"):
                save_resp = await api.laya_save()
            self.assertEqual(save_resp["status"], "ok", save_resp)
            saved_data = save_resp["data"]
            self.assertEqual(saved_data["intent_bundle_manifest"]["head_count"], len(ALL_BUNDLE_HEADS))
            self.assertEqual(saved_data["memory_companion_laya"]["source"], "snapshot")
            self.assertEqual(saved_data["memory_companion_laya"]["summary_worthiness_gate_enabled"], True)

    def test_decorate_laya_payload_ignores_non_dict(self):
        self.assertIsNone(decorate_laya_payload(None))


class LayaDryRunNewModulesTests(unittest.TestCase):
    def _enabled_store(self, tmp_path: Path) -> LayaSettingsStore:
        store = LayaSettingsStore(tmp_path, "private", "dryrun-v2")
        store.update(
            store.raw()["revision"],
            {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "stub-laya"},
        )
        return store

    def test_group_view_rhythm_verdicts(self):
        with TemporaryDirectory() as tmp:
            store = self._enabled_store(Path(tmp))

            # 1. Disabled when talk_value == 0 and wakeup != wait
            ctx_reply = _StubAstrBotContext(override_answers={"action": {"choice": "reply", "confidence": 0.9}})
            res_off = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="今天天气真不错",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_reply,
                    plugin_config={"runtime": {"group_talk_value": 0.0}},
                )
            )
            by_mod = {card["module"]: card for card in res_off["modules"]}
            self.assertIn("group_view_rhythm", by_mod)
            self.assertIn("post_reply_sticker", by_mod)
            self.assertNotIn("temporal_recall_scope", by_mod)
            for key in CARD_KEYS:
                self.assertIn(key, by_mod["group_view_rhythm"])
                self.assertIn(key, by_mod["post_reply_sticker"])
            self.assertEqual(by_mod["group_view_rhythm"]["verdict"], "disabled")
            self.assertEqual(by_mod["group_view_rhythm"]["skipped_reason"], "group_talk_value_disabled")

            # 2. Laya action == "wait" -> wait_observe
            ctx_wait = _StubAstrBotContext(override_answers={"action": {"choice": "wait", "confidence": 0.85}})
            res_wait = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="等一下我想说个事",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_wait,
                    plugin_config={"runtime": {"group_talk_value": 0.35}},
                )
            )
            rhythm_wait = {c["module"]: c for c in res_wait["modules"]}["group_view_rhythm"]
            self.assertEqual(rhythm_wait["verdict"], "wait_observe")
            self.assertEqual(rhythm_wait["tone"], "wait")
            self.assertEqual(rhythm_wait["engine"], "laya")

            # 3. talk_value == 1.0 -> deterministic P_view=1.0 -> natural_view
            res_hit = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="大家中午吃什么呀",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_reply,
                    plugin_config={"runtime": {"group_talk_value": 1.0}},
                )
            )
            rhythm_hit = {c["module"]: c for c in res_hit["modules"]}["group_view_rhythm"]
            self.assertEqual(rhythm_hit["verdict"], "natural_view")
            self.assertEqual(rhythm_hit["tone"], "allow")

            # 4. Very small talk_value -> deterministic miss -> skip_quiet
            res_miss = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="哈哈哈哈",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_reply,
                    plugin_config={"runtime": {"group_talk_value": 0.01}},
                )
            )
            rhythm_miss = {c["module"]: c for c in res_miss["modules"]}["group_view_rhythm"]
            self.assertEqual(rhythm_miss["verdict"], "skip_quiet")
            self.assertEqual(rhythm_miss["tone"], "silence")

    def test_post_reply_sticker_guard_verdicts_zero_side_effects(self):
        with TemporaryDirectory() as tmp:
            store = self._enabled_store(Path(tmp))

            # 1. Disabled by runtime config
            ctx_casual = _StubAstrBotContext(
                override_answers={
                    "turn_posture": {"choice": "casual", "confidence": 0.91},
                    "sticker_pref_signal": {"choice": "none", "confidence": 0.92},
                }
            )
            res_off = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="太开心了哈哈哈",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_casual,
                    plugin_config={"runtime": {"post_reply_sticker_enabled": False}},
                )
            )
            card_off = {c["module"]: c for c in res_off["modules"]}["post_reply_sticker"]
            self.assertEqual(card_off["verdict"], "disabled")
            self.assertEqual(card_off["skipped_reason"], "post_reply_sticker_disabled")

            # 2. Enabled + casual + none -> allow_sticker
            enabled_cfg = {
                "runtime": {
                    "post_reply_sticker_enabled": True,
                    "post_reply_sticker_min_score": 0.74,
                    "post_reply_sticker_probability": 0.38,
                }
            }
            res_allow = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="太开心了哈哈哈",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_casual,
                    plugin_config=enabled_cfg,
                )
            )
            card_allow = {c["module"]: c for c in res_allow["modules"]}["post_reply_sticker"]
            self.assertEqual(card_allow["verdict"], "allow_sticker")
            self.assertEqual(card_allow["tone"], "allow")
            self.assertEqual(card_allow["engine"], "laya")

            # 3. Enabled + sticker_pref_signal == opt_out -> suppress_sticker
            ctx_optout = _StubAstrBotContext(
                override_answers={
                    "turn_posture": {"choice": "casual", "confidence": 0.9},
                    "sticker_pref_signal": {"choice": "opt_out", "confidence": 0.96},
                }
            )
            res_optout = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="别再发表情包了",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_optout,
                    plugin_config=enabled_cfg,
                )
            )
            card_optout = {c["module"]: c for c in res_optout["modules"]}["post_reply_sticker"]
            self.assertEqual(card_optout["verdict"], "suppress_sticker")
            self.assertEqual(card_optout["tone"], "silence")
            self.assertEqual(card_optout["engine"], "laya")

            # 4. Enabled + serious/distressed/hostile turn_posture -> suppress_sticker
            for posture in ("serious", "distressed", "hostile"):
                ctx_sup = _StubAstrBotContext(
                    override_answers={
                        "turn_posture": {"choice": posture, "confidence": 0.93},
                        "sticker_pref_signal": {"choice": "none", "confidence": 0.9},
                    }
                )
                res_sup = asyncio.run(
                    run_laya_dry_run(
                        store,
                        text="家里出事了我很难过",
                        scope_kind="group",
                        client_factory=LayaDecisionClient,
                        astrbot_context=ctx_sup,
                        plugin_config=enabled_cfg,
                    )
                )
                card_sup = {c["module"]: c for c in res_sup["modules"]}["post_reply_sticker"]
                self.assertEqual(card_sup["verdict"], "suppress_sticker")
                self.assertEqual(card_sup["tone"], "silence")

            # 5. Laya disabled -> rules fallback when enabled
            disabled_store = LayaSettingsStore(Path(tmp) / "off", "private", "dryrun-off")
            res_fb = asyncio.run(
                run_laya_dry_run(
                    disabled_store,
                    text="哈哈哈好耶",
                    scope_kind="group",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_casual,
                    plugin_config=enabled_cfg,
                )
            )
            card_fb = {c["module"]: c for c in res_fb["modules"]}["post_reply_sticker"]
            self.assertEqual(card_fb["verdict"], "allow_sticker")
            self.assertEqual(card_fb["engine"], "rules")
            self.assertEqual(card_fb["fallback_reason"], "laya_disabled")

    def test_temporal_recall_scope_private_and_graceful_skip(self):
        with TemporaryDirectory() as tmp:
            store = self._enabled_store(Path(tmp))

            # 1. Valid Laya classification in private scope
            ctx_yest = _StubAstrBotContext(
                override_answers={"temporal_recall_scope": {"choice": "yesterday", "confidence": 0.94}}
            )
            res = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="昨天晚上我推荐的那本书叫啥来着",
                    scope_kind="private",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_yest,
                )
            )
            by_mod = {card["module"]: card for card in res["modules"]}
            self.assertIn("temporal_recall_scope", by_mod)
            self.assertNotIn("group_view_rhythm", by_mod)
            self.assertNotIn("post_reply_sticker", by_mod)
            tcard = by_mod["temporal_recall_scope"]
            for key in CARD_KEYS:
                self.assertIn(key, tcard)
            self.assertEqual(tcard["verdict"], "yesterday")
            self.assertIn(tcard["verdict"], TEMPORAL_RECALL_SCOPE_CHOICES)
            self.assertEqual(tcard["tone"], "allow")
            self.assertEqual(tcard["engine"], "laya")
            self.assertEqual(tcard["confidence"], 0.94)
            self.assertEqual(tcard["skipped_reason"], "")

            # 2. "none" verdict gets neutral tone
            ctx_none = _StubAstrBotContext(
                override_answers={"temporal_recall_scope": {"choice": "none", "confidence": 0.9}}
            )
            res_none = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="明天打算去哪玩",
                    scope_kind="private",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_none,
                )
            )
            ncard = {c["module"]: c for c in res_none["modules"]}["temporal_recall_scope"]
            self.assertEqual(ncard["verdict"], "none")
            self.assertEqual(ncard["tone"], "neutral")

            # 3. Graceful skip when Laya is disabled
            off_store = LayaSettingsStore(Path(tmp) / "off", "private", "dryrun-off")
            res_off = asyncio.run(
                run_laya_dry_run(
                    off_store,
                    text="昨天发生了什么",
                    scope_kind="private",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_yest,
                )
            )
            ocard = {c["module"]: c for c in res_off["modules"]}["temporal_recall_scope"]
            self.assertEqual(ocard["verdict"], "skipped")
            self.assertEqual(ocard["engine"], "skipped")
            self.assertEqual(ocard["skipped_reason"], "laya_disabled")

            # 4. Graceful skip when provider raises on temporal_recall_scope
            ctx_err = _StubAstrBotContext(raise_on={"temporal_recall_scope"})
            res_err = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="上周聊的事",
                    scope_kind="private",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_err,
                )
            )
            ecard = {c["module"]: c for c in res_err["modules"]}["temporal_recall_scope"]
            self.assertEqual(ecard["verdict"], "skipped")
            self.assertEqual(ecard["engine"], "skipped")
            self.assertTrue(bool(ecard["skipped_reason"]))

            # 5. Graceful skip when provider returns out-of-contract choice
            ctx_bad = _StubAstrBotContext(
                override_answers={"temporal_recall_scope": {"choice": "bogus_window", "confidence": 0.5}}
            )
            res_bad = asyncio.run(
                run_laya_dry_run(
                    store,
                    text="很久以前的事",
                    scope_kind="private",
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx_bad,
                )
            )
            bcard = {c["module"]: c for c in res_bad["modules"]}["temporal_recall_scope"]
            self.assertEqual(bcard["verdict"], "skipped")
            self.assertEqual(bcard["skipped_reason"], "laya_contract_invalid")


if __name__ == "__main__":
    unittest.main()
