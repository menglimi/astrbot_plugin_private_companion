"""Regression tests for event-loop stall fixes:
- Pricing catalog/settings zero-deepcopy reads on tariff resolution & daily sync check
- SemanticStore metadata-only reads (include_content=False) skipping reaction image disk I/O
- CatalogSearch / ReactionLibrary.search_native / _retrieve_core_reaction_image worker-thread offload
  and single-pass legacy JSON vector decoding
- Cached compiled jsonschema tool validators with off-loop cold compilation
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from jsonschema.exceptions import ValidationError

from astrbot_host import core_reply_reaction_delivery as reaction_delivery_mod
from astrbot_host import core_reply_tools as core_tools_mod
from astrbot_host.pricing_sources import PricingCatalogService
from companion_v2.execution.models import digest
from companion_v2.expression import reaction_lexicon
from companion_v2.expression.reactions import ReactionLibrary
from companion_v2.model_gateway import pricing as pricing_mod
from companion_v2.model_gateway import pricing_catalog as catalog_mod
from companion_v2.model_gateway import semantic_search as search_mod
from companion_v2.model_gateway.pricing import (
    PricingSettingsStore,
    resolve_effective_pricing,
    tariff_resolver_for,
)
from companion_v2.model_gateway.pricing_catalog import (
    CatalogPrice,
    PriceCatalogStore,
    SourceStatus,
)
from companion_v2.model_gateway.semantic_search import CatalogSearch
from companion_v2.storage import semantic as semantic_mod
from companion_v2.storage.semantic import SemanticStore, encode_vector_blob


def _write_sample_catalog(root: Path, *, count: int = 120) -> tuple[PricingSettingsStore, PriceCatalogStore]:
    settings_store = PricingSettingsStore(root)
    catalog_store = PriceCatalogStore(root)
    status = SourceStatus(
        source_id="openrouter",
        kind="public",
        label="OpenRouter",
        url="https://openrouter.ai/api/v1/models",
        enabled=True,
        status="ok",
        model_count=count,
        last_sync_at="2026-12-13T00:00:00+00:00",
        last_ok_at="2026-12-13T00:00:00+00:00",
    )
    prices = [
        CatalogPrice(
            price_key=f"openrouter:vendor/model-{idx}",
            source_id="openrouter",
            source_label="OpenRouter",
            model_id=f"vendor/model-{idx}",
            vendor="vendor",
            display_name=f"Model {idx}",
            rule={
                "mode": "per_token",
                "currency": "USD",
                "input": 1.0 + idx * 0.01,
                "input_cached": 0.25,
                "output": 4.0 + idx * 0.02,
                "multiplier": 1.0,
            },
        )
        for idx in range(count)
    ]
    catalog_store.save_source_result(status, prices, updated_at="2026-12-13T00:00:00+00:00")
    initial = settings_store.read_safe()
    settings_store.update(
        initial["revision"],
        {
            "price_selections": {
                "prov-a": {"vendor/model-42": "openrouter:vendor/model-42"},
            }
        },
    )
    return settings_store, catalog_store


class PricingZeroCopyTests(unittest.TestCase):
    def test_tariff_resolver_avoids_full_catalog_and_settings_deepcopy_and_preserves_cache(self):
        with TemporaryDirectory(prefix="pricing-nocopy-") as tmp:
            root = Path(tmp)
            settings_store, catalog_store = _write_sample_catalog(root, count=150)
            resolver = tariff_resolver_for(root)
            # Warm cache once
            first = resolver("prov-a", "vendor/model-42")
            self.assertTrue(first.configured)
            self.assertEqual(first.input, 1_420_000)
            self.assertEqual(first.output, 4_840_000)

            before_catalog = catalog_store.read_safe(copy=True)
            before_settings = settings_store.read_safe(copy=True)

            catalog_deepcopy_calls = 0
            real_cat_deepcopy = catalog_mod.deepcopy

            def _counting_cat_deepcopy(obj, *args, **kwargs):
                nonlocal catalog_deepcopy_calls
                catalog_deepcopy_calls += 1
                return real_cat_deepcopy(obj, *args, **kwargs)

            with patch.object(catalog_mod, "deepcopy", side_effect=_counting_cat_deepcopy):
                for _ in range(10):
                    resolved = resolver("prov-a", "vendor/model-42")
                    self.assertEqual(resolved, first)

            self.assertEqual(
                catalog_deepcopy_calls,
                0,
                "cached tariff resolution must not deepcopy the multi-MB price catalog",
            )
            self.assertEqual(catalog_store.read_safe(copy=True), before_catalog)
            self.assertEqual(settings_store.read_safe(copy=True), before_settings)

            # Mutating the returned EffectivePricingRule.rule must never poison cached catalog
            eff = resolve_effective_pricing(
                "prov-a",
                "vendor/model-42",
                settings_store.read_safe(copy=False),
                catalog=catalog_store.read_safe(copy=False),
            )
            self.assertIsNotNone(eff)
            eff.rule["input"] = 9999.0
            self.assertEqual(
                catalog_store.read_safe(copy=False)["prices"]["openrouter:vendor/model-42"]["rule"]["input"],
                1.42,
            )

    def test_catalog_cold_read_skips_redundant_deepcopy_while_copy_true_remains_isolated(self):
        with TemporaryDirectory(prefix="pricing-cold-") as tmp:
            root = Path(tmp)
            _, catalog_store = _write_sample_catalog(root, count=30)
            with catalog_mod._CATALOG_LOCK:
                catalog_mod._CATALOG_CACHE.clear()
            fresh_store = PriceCatalogStore(root)

            deepcopy_calls = 0
            real_deepcopy = catalog_mod.deepcopy

            def _counting_deepcopy(obj, *args, **kwargs):
                nonlocal deepcopy_calls
                deepcopy_calls += 1
                return real_deepcopy(obj, *args, **kwargs)

            with patch.object(catalog_mod, "deepcopy", side_effect=_counting_deepcopy):
                cold_view = fresh_store.read_safe(copy=False)
                warm_view = fresh_store.read_safe(copy=False)

            self.assertEqual(deepcopy_calls, 0, "cold and warm read_safe(copy=False) must do 0 deepcopies")
            self.assertIs(cold_view, warm_view)

            isolated = fresh_store.read_safe(copy=True)
            isolated["prices"]["openrouter:vendor/model-0"]["rule"]["input"] = 12345.0
            self.assertEqual(
                fresh_store.read_safe(copy=False)["prices"]["openrouter:vendor/model-0"]["rule"]["input"],
                1.0,
            )

    def test_daily_sync_reads_catalog_with_copy_false_and_zero_arg_settings_read(self):
        with TemporaryDirectory(prefix="pricing-sync-") as tmp:
            root = Path(tmp)
            settings_store, catalog_store = _write_sample_catalog(root, count=5)
            initial = settings_store.read_safe()
            settings_store.update(
                initial["revision"],
                {"price_sync": {"auto_daily": True}},
            )
            settings_store.record_auto_sync_at(datetime.now(timezone.utc).isoformat())
            service = PricingCatalogService(settings_store, catalog_store)
            seen_catalog_copy: list[bool] = []
            seen_settings_kwargs: list[dict] = []
            real_cat_read = catalog_store.read_safe
            real_set_read = settings_store.read_safe

            def _wrapped_cat_read(*, copy: bool = True):
                seen_catalog_copy.append(copy)
                return real_cat_read(copy=copy)

            def _wrapped_set_read(*args, **kwargs):
                seen_settings_kwargs.append(dict(kwargs))
                return real_set_read(*args, **kwargs)

            with patch.object(catalog_store, "read_safe", side_effect=_wrapped_cat_read), patch.object(
                settings_store, "read_safe", side_effect=_wrapped_set_read
            ):
                scheduled = service.maybe_schedule_daily_sync()

            self.assertFalse(scheduled)
            self.assertEqual(seen_catalog_copy, [False])
            self.assertEqual(seen_settings_kwargs, [{}])


class _StubGateway:
    def __init__(self, query_vec, model="stub-embed-v1"):
        self.query_vec = list(query_vec)
        self.model = model
        self.port = NS(binding=lambda _provider, _kind: model)

    async def embed(self, _owner, texts, _provider):
        return self.model, [list(self.query_vec) for _ in texts]

    async def rerank(self, _provider, _query, _docs):
        return None


class SemanticMetadataAndSearchOffloadTests(unittest.IsolatedAsyncioTestCase):
    def _populate_reactions(self, store: SemanticStore, owner: str, model: str, count: int = 8) -> bytes:
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"reaction-image-payload-" * 64
        for idx in range(count):
            item_id = f"react-{idx:02d}"
            payload = {
                "name": f"表情{idx}",
                "description": f"开心安慰微笑表情{idx}",
                "text": f"开心安慰微笑表情{idx}",
                "descriptor": {"mime_type": "image/png"},
            }
            item = store.put(owner, "reaction", item_id, payload, content=png_bytes, enabled=True)
            vec = [1.0, 0.0, 0.0, 0.0] if idx == 0 else [0.5 + idx * 0.03, 0.5, 0.0, 0.0]
            if idx % 2 == 0:
                # Legacy JSON string vector (exact format found in long-lived production DBs)
                raw_vec = json.dumps(vec)
            else:
                raw_vec = encode_vector_blob(vec)
            with store.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO vectors VALUES (?,?,?,?,?,?,?)",
                    (owner, "reaction", item_id, item["revision"], model, digest(item["payload"]), raw_vec),
                )
        return png_bytes

    def test_semantic_store_include_content_false_skips_reaction_disk_reads(self):
        with TemporaryDirectory(prefix="semantic-meta-") as tmp:
            store = SemanticStore(Path(tmp), persistent_reader=True)
            try:
                png_bytes = self._populate_reactions(store, "owner-1", "embed-v1", count=4)
                with patch.object(store, "_load_reaction_bytes", wraps=store._load_reaction_bytes) as loader:
                    meta_page = store.list("owner-1", "reaction", include_content=False)
                    self.assertEqual(len(meta_page), 4)
                    self.assertTrue(all(item["content"] is None for item in meta_page))
                    meta_item = store.get("owner-1", "reaction", "react-00", include_content=False)
                    self.assertIsNone(meta_item["content"])
                    wrote = store.put_vector(meta_item, "embed-v2", [0.25, 0.25, 0.25, 0.25])
                    self.assertTrue(wrote)
                    self.assertEqual(loader.call_count, 0, "metadata reads and put_vector must never read image files")

                    # Default include_content=True preserves exact bytes
                    full_item = store.get("owner-1", "reaction", "react-00")
                    self.assertEqual(full_item["content"], png_bytes)
                    full_page = store.list("owner-1", "reaction")
                    self.assertTrue(all(item["content"] == png_bytes for item in full_page))
                    self.assertEqual(loader.call_count, 5)
            finally:
                store.close()

    async def test_catalog_search_offloads_off_event_loop_skips_disk_and_decodes_legacy_once(self):
        with TemporaryDirectory(prefix="semantic-search-") as tmp:
            store = SemanticStore(Path(tmp), persistent_reader=True)
            try:
                model = "embed-v1"
                self._populate_reactions(store, "owner-1", model, count=8)
                gateway = _StubGateway([1.0, 0.0, 0.0, 0.0], model=model)

                def _validate(item, _ctx):
                    cur = store.get(item["owner"], item["kind"], item["id"], include_content=False)
                    return bool(cur["enabled"]) and cur["revision"] == item["revision"]

                search = CatalogSearch(store, gateway, _validate)
                main_tid = threading.get_ident()
                list_tids: list[int] = []
                dot_tids: list[int] = []
                decode_calls = 0

                real_list = store.list
                real_dots = search_mod.batch_semantic_dots
                real_decode = semantic_mod.decode_vector_f32

                def _tracked_list(*args, **kwargs):
                    list_tids.append(threading.get_ident())
                    return real_list(*args, **kwargs)

                def _tracked_dots(*args, **kwargs):
                    dot_tids.append(threading.get_ident())
                    return real_dots(*args, **kwargs)

                def _tracked_decode(raw):
                    nonlocal decode_calls
                    decode_calls += 1
                    return real_decode(raw)

                prev_router = reaction_lexicon.get_default_reaction_router()
                reaction_lexicon.set_default_reaction_router(None)
                try:
                    with patch.object(store, "_load_reaction_bytes", wraps=store._load_reaction_bytes) as load_spy, \
                         patch.object(store, "list", side_effect=_tracked_list), \
                         patch.object(search_mod, "batch_semantic_dots", side_effect=_tracked_dots), \
                         patch.object(search_mod, "decode_vector_f32", side_effect=_tracked_decode), \
                         patch.object(semantic_mod, "decode_vector_f32", side_effect=_tracked_decode):
                        result = await search.search(
                            "owner-1",
                            "reaction",
                            "开心安慰",
                            limit=3,
                            shared_clusters=reaction_lexicon.shared_clusters,
                            query_terms_fn=reaction_lexicon.query_terms,
                        )
                finally:
                    reaction_lexicon.set_default_reaction_router(prev_router)

                self.assertEqual(load_spy.call_count, 0, "search must never read reaction image bytes from disk")
                self.assertTrue(list_tids and all(tid != main_tid for tid in list_tids))
                self.assertTrue(dot_tids and all(tid != main_tid for tid in dot_tids))
                # 4 legacy JSON vectors decoded once each; 4 F16 blobs take O(1) fast path without decode_vector_f32
                self.assertEqual(decode_calls, 4)
                self.assertEqual(result["eligible"], 8)
                self.assertEqual(result["embedded"], 8)
                self.assertEqual(result["items"][0]["id"], "react-00")
                self.assertAlmostEqual(result["items"][0]["similarity"], 1.0, places=4)
            finally:
                store.close()

    async def test_catalog_search_preserves_custom_shared_clusters_and_concurrent_thread_safety(self):
        with TemporaryDirectory(prefix="semantic-concurrent-") as tmp:
            store = SemanticStore(Path(tmp), persistent_reader=True)
            try:
                model = "embed-v1"
                self._populate_reactions(store, "owner-1", model, count=10)
                gateway = _StubGateway([1.0, 0.0, 0.0, 0.0], model=model)
                search = CatalogSearch(store, gateway, lambda _item, _ctx: True)

                def _custom_clusters(_q, doc):
                    return ("warm",) if "表情0" in doc else ()

                results = await asyncio.gather(
                    *[
                        search.search(
                            "owner-1",
                            "reaction",
                            "安慰",
                            limit=4,
                            shared_clusters=_custom_clusters,
                        )
                        for _ in range(8)
                    ]
                )
                first_ids = [item["id"] for item in results[0]["items"]]
                self.assertEqual(first_ids[0], "react-00")
                self.assertEqual(results[0]["items"][0]["clusters"], ["warm"])
                for res in results[1:]:
                    self.assertEqual([item["id"] for item in res["items"]], first_ids)
            finally:
                store.close()

    async def test_reaction_search_native_and_delivery_offload_sync_io(self):
        main_tid = threading.get_ident()
        observed_tids: dict[str, int] = {}

        async def _fake_select(*_args, **_kwargs):
            return [{"id": "r1", "revision": 1, "review": {"state": "not_requested"}}], {"items": [], "mode": "hybrid"}

        def _fake_available(_ctx, _tid):
            observed_tids["available"] = threading.get_ident()
            return True

        def _fake_offer(*_args, **_kwargs):
            observed_tids["offer"] = threading.get_ident()

        lib = ReactionLibrary.__new__(ReactionLibrary)
        lib.service = NS(
            reaction_available=_fake_available,
            validate_item=lambda *_a, **_kw: True,
            check=lambda *_a, **_kw: None,
            ensure_reaction_catalog=lambda _ctx: "owner-1",
        )
        lib.store = NS(offer=_fake_offer)
        lib._select = _fake_select

        payload = await lib.search_native(NS(), "turn-1", "reply-attachment", "开心", gate_checked=True)
        self.assertEqual(payload["items"][0]["id"], "r1")
        self.assertNotEqual(observed_tids["available"], main_tid)
        self.assertNotEqual(observed_tids["offer"], main_tid)

        # Verify _retrieve_core_reaction_image offloads store.settings and resolve_gate_engine
        delivery_tids: dict[str, int] = {}

        def _fake_settings():
            delivery_tids["settings"] = threading.get_ident()
            return {
                "timeout_seconds": 8,
                "vision_review": False,
                "reactions_image_format": "image",
            }

        def _fake_gate_engine(*_args, **_kwargs):
            delivery_tids["gate_engine"] = threading.get_ident()
            return "rules"

        async def _fake_eval_gate(**_kwargs):
            return NS(allow=False, reason="test_suppressed", tier="low", engine="rules", to_dict=lambda: {"allow": False})

        event = NS(
            get_extra=lambda _k, default=None: {
                "prepared": {"event_ref": "ev-1", "text": "hello"},
            }
        )
        reaction = {
            "semantic": NS(
                store=NS(settings=_fake_settings),
                app=NS(runtime=object()),
                reactions=NS(search_native=lib.search_native),
            ),
            "context": NS(),
            "turn_id": "turn-1",
            "intent": "开心",
        }

        async def _noop_auth():
            return None

        with patch.object(reaction_delivery_mod, "resolve_gate_engine", side_effect=_fake_gate_engine), \
             patch.object(reaction_delivery_mod, "evaluate_sticker_gate", side_effect=_fake_eval_gate):
            img = await reaction_delivery_mod._retrieve_core_reaction_image(
                event, reaction, authorize=_noop_auth, delivery_mode="separate_after"
            )
        self.assertIsNone(img)
        self.assertNotEqual(delivery_tids["settings"], main_tid)
        self.assertNotEqual(delivery_tids["gate_engine"], main_tid)

    async def test_catalog_search_runs_clusters_when_reaction_router_is_active(self):
        with TemporaryDirectory(prefix="semantic-router-") as tmp:
            store = SemanticStore(Path(tmp), persistent_reader=True)
            try:
                model = "embed-v1"
                png_bytes = b"\x89PNG\r\n\x1a\n" + b"router-test-" * 16
                item = store.put(
                    "owner-1",
                    "reaction",
                    "react-warm",
                    {"name": "安慰", "description": "轻轻拍拍", "text": "轻轻拍拍", "descriptor": {"mime_type": "image/png"}},
                    content=png_bytes,
                    enabled=True,
                )
                with store.db() as db:
                    db.execute(
                        "INSERT OR REPLACE INTO vectors VALUES (?,?,?,?,?,?,?)",
                        ("owner-1", "reaction", "react-warm", item["revision"], model, digest(item["payload"]), encode_vector_blob([1.0, 0.0, 0.0, 0.0])),
                    )
                gateway = _StubGateway([1.0, 0.0, 0.0, 0.0], model=model)
                search = CatalogSearch(store, gateway, lambda _item, _ctx: True)

                class _FakeReadyRouter:
                    is_ready = True

                    def top_k_vectors(self, _vec, *, k=2, threshold=0.62):
                        return [("comfort", 0.91)]

                prev_router = reaction_lexicon.get_default_reaction_router()
                reaction_lexicon.set_default_reaction_router(_FakeReadyRouter())
                try:
                    self.assertTrue(reaction_lexicon.shared_clusters.is_active())
                    with patch.object(store, "_load_reaction_bytes", wraps=store._load_reaction_bytes) as load_spy:
                        result = await search.search(
                            "owner-1",
                            "reaction",
                            "别难过",
                            limit=3,
                            shared_clusters=reaction_lexicon.shared_clusters,
                            query_terms_fn=reaction_lexicon.query_terms,
                        )
                finally:
                    reaction_lexicon.set_default_reaction_router(prev_router)

                self.assertEqual(load_spy.call_count, 0)
                self.assertEqual(result["items"][0]["id"], "react-warm")
                self.assertEqual(result["items"][0]["clusters"], ["comfort"])
            finally:
                store.close()


class CoreReplyToolValidatorCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_validator_compiles_off_loop_once_caches_and_preserves_errors(self):
        schema_json = json.dumps(
            {
                "type": "object",
                "properties": {"query": {"type": "string", "minLength": 1}},
                "required": ["query"],
                "additionalProperties": False,
            },
            sort_keys=True,
        )
        with core_tools_mod._COMPILED_TOOL_VALIDATORS_LOCK:
            core_tools_mod._COMPILED_TOOL_VALIDATORS.clear()

        main_tid = threading.get_ident()
        compile_tids: list[int] = []
        real_compile = core_tools_mod._get_or_compile_tool_validator

        def _tracked_compile(raw: str):
            compile_tids.append(threading.get_ident())
            return real_compile(raw)

        with patch.object(core_tools_mod, "_get_or_compile_tool_validator", side_effect=_tracked_compile):
            await core_tools_mod._validate_tool_arguments_async(schema_json, {"query": "hello"})
            await core_tools_mod._validate_tool_arguments_async(schema_json, {"query": "world"})
            with self.assertRaises(ValidationError):
                await core_tools_mod._validate_tool_arguments_async(schema_json, {"query": ""})
            with self.assertRaises(ValidationError):
                await core_tools_mod._validate_tool_arguments_async(schema_json, {"query": "ok", "extra": 1})

        self.assertEqual(len(compile_tids), 1, "tool schema validator must compile only once and hit cache thereafter")
        self.assertNotEqual(compile_tids[0], main_tid, "cold validator compilation must run off the event loop")

        core_tools_mod.clear_core_reply_tool_caches()
        with core_tools_mod._COMPILED_TOOL_VALIDATORS_LOCK:
            self.assertEqual(len(core_tools_mod._COMPILED_TOOL_VALIDATORS), 0)


if __name__ == "__main__":
    unittest.main()
