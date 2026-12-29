"""Unit and integration tests for Media Budget, Expression Intent, SharingGroup, Reaction Eviction, and Storage WAL Probe."""

from __future__ import annotations

import ast
import asyncio
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image as PILImage

from astrbot_host import core_reply_media
from astrbot_host.core_reply_presentation import strip_plaintext_tool_calls
from companion_v2.conversation.humanized_expression import (
    ZONE_C_MICRO_FACET_HEADER,
    AttentionDriftConfig,
    select_zone_c_style_micro_facet,
)
from companion_v2.conversation.reply_settings import (
    GROUP_RHYTHM_DEFAULTS,
    INFLIGHT_BURST_DEFAULTS,
    OUTBOUND_DEFAULTS,
    RICH_SEND_DEFAULTS,
)
from companion_v2.conversation.rich_send_orchestrator import (
    HotPrefixRichSendOrchestrator,
    HotPrefixSnapshot,
    RichSendNode,
    validate_rich_send_plan,
)
from companion_v2.conversation.sharing_group import (
    SharingGroupRegistry,
    SharingGroupStore,
    parse_sharing_groups,
)
from companion_v2.conversation.text_processing import TEXT_DEFAULTS
from companion_v2.decision.turn_intent_bundle import (
    ALL_BUNDLE_HEADS,
    TurnIntentBundle,
    compose_turn_intent_questions,
    derive_expression_intent,
)
from companion_v2.expression.reaction_eviction import enforce_reaction_library_capacity
from companion_v2.expression.style_vector_index import (
    StyleRuleDescriptor,
    StyleVectorIndex,
)
from companion_v2.model_gateway.media_budget import (
    DeferredImageRegistry,
    LayeredImageBudgetPolicy,
    VisualByteCache,
    apply_layered_image_budget,
    strip_redundant_image_captions,
)
from companion_v2.model_gateway.text_tool_call import recover_plaintext_tool_calls
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.semantic import SemanticStore
from companion_v2.storage.tuning_config import (
    TUNING_FIELDS,
    TUNING_GROUPS,
    clear_active_performance_plan,
    resolve_performance_plan,
)
from companion_v2.storage.wal_probe import (
    apply_safe_journal_mode,
    clear_wal_probe_cache,
    probe_sqlite_wal_safety,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _reply_settings_defaults() -> dict:
    return {
        **TEXT_DEFAULTS,
        **OUTBOUND_DEFAULTS,
        **GROUP_RHYTHM_DEFAULTS,
        **INFLIGHT_BURST_DEFAULTS,
        **RICH_SEND_DEFAULTS,
    }


def _make_png_bytes(width: int = 800, height: int = 600, color=(120, 180, 220)) -> bytes:
    buf = BytesIO()
    PILImage.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


class MediaBudgetAndSharingGroupTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        clear_active_performance_plan()
        clear_wal_probe_cache()

    def test_pure_domain_modules_have_zero_astrbot_imports(self):
        pure_modules = (
            "companion_v2/model_gateway/media_budget.py",
            "companion_v2/model_gateway/text_tool_call.py",
            "companion_v2/storage/wal_probe.py",
            "companion_v2/conversation/sharing_group.py",
            "companion_v2/expression/reaction_eviction.py",
            "companion_v2/conversation/rich_send_orchestrator.py",
            "companion_v2/conversation/humanized_expression.py",
            "companion_v2/conversation/text_processing.py",
            "companion_v2/conversation/style_context.py",
            "companion_v2/conversation/reply_settings.py",
            "companion_v2/memory/group/slang.py",
            "companion_v2/decision/schemas.py",
            "companion_v2/decision/turn_intent_bundle.py",
            "companion_v2/expression/reactions.py",
            "companion_v2/expression/style_vector_index.py",
            "companion_v2/storage/semantic.py",
            "companion_v2/storage/sqlite_tuning.py",
            "companion_v2/storage/runtime.py",
            "companion_v2/storage/tuning_config.py",
        )
        for rel in pure_modules:
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{rel} imports {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{rel} imports from {node.module}",
                    )

    def test_media_budget_lazy_encoding_vlm_caption_strip_and_tuning(self):
        self.assertIs(core_reply_media.VisualByteCache, VisualByteCache)

        cleaned, stripped = strip_redundant_image_captions(
            "看这张图 [图像描述: 一只橘猫躺在窗台晒太阳，画面温馨] 你觉得可爱吗 [Image caption: orange cat]"
        )
        self.assertEqual(stripped, 2)
        self.assertIn("看这张图", cleaned)
        self.assertIn("你觉得可爱吗", cleaned)
        self.assertNotIn("橘猫", cleaned)

        raw_png = _make_png_bytes(1200, 900)
        load_calls: list[str] = []

        def _make_loader(tag: str):
            def _load():
                load_calls.append(tag)
                return raw_png

            return _load

        registry = DeferredImageRegistry()
        contexts = []
        for idx in range(5):
            uri = registry.register(
                _make_loader(f"img-{idx}"),
                image_id=f"k-{idx}",
                description=f"旧图摘要{idx}",
            )
            contexts.append({
                "role": "user",
                "content": [
                    {"type": "text", "text": f"消息{idx} [图片: 一段很长的视觉转述内容{idx}]"},
                    {"type": "image_url", "image_url": {"url": uri}},
                ],
            })

        policy = LayeredImageBudgetPolicy(
            enabled=True,
            active_image_limit=1,
            thumbnail_image_limit=1,
            active_max_edge=640,
            thumbnail_max_edge=128,
            strip_redundant_vlm_captions=True,
        )
        cache = VisualByteCache(max_bytes=16 * 1024 * 1024)
        new_ctx, stats = apply_layered_image_budget(
            contexts,
            policy=policy,
            registry=registry,
            cache=cache,
        )
        self.assertEqual(stats.hd_images, 1)
        self.assertEqual(stats.thumbnail_images, 1)
        self.assertEqual(stats.evicted_images, 3)
        self.assertEqual(stats.evicted_pil_encode_calls, 0)
        self.assertEqual(sorted(load_calls), ["img-3", "img-4"])
        self.assertGreaterEqual(stats.captions_stripped, 2)
        newest_texts = [p["text"] for p in new_ctx[-1]["content"] if p.get("type") == "text"]
        self.assertFalse(any("一段很长的视觉转述内容4" in t for t in newest_texts))
        evicted_texts = [p["text"] for p in new_ctx[0]["content"] if p.get("type") == "text"]
        self.assertTrue(any("旧图摘要0" in t or "一段很长的视觉转述内容0" in t for t in evicted_texts))

        group_ids = [g.id for g in TUNING_GROUPS]
        self.assertIn("context_media", group_ids)
        field_keys = {f.key for f in TUNING_FIELDS}
        self.assertTrue(
            {"visual_byte_cache_mb", "layered_image_active_limit", "layered_image_active_max_edge", "layered_image_thumbnail_limit", "journal_mode"}
            <= field_keys
        )
        plan = resolve_performance_plan({"profile": "turbo"}, total_memory_bytes=32 * 1024**3, cpu_count=16)
        self.assertGreaterEqual(plan.values["layered_image_active_limit"], 8)
        self.assertEqual(plan.values["layered_image_active_max_edge"], 1024)

    async def test_expression_intent_centroid_smoothing_reaction_style_and_micro_facet(self):
        self.assertEqual(len(ALL_BUNDLE_HEADS), 22)
        self.assertIn("expression_intent", ALL_BUNDLE_HEADS)
        qs = compose_turn_intent_questions(
            scope_kind="group",
            narrow_style_rules_present=True,
        )
        self.assertIn("expression_intent", qs)

        bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            expression_intent="tease_banter",
            turn_posture="casual",
            turn_tone="warm",
            group_mood="playful_tease",
            evaluated_heads=("expression_intent", "turn_posture", "turn_tone", "group_mood"),
        )
        profile = derive_expression_intent(bundle=bundle)
        self.assertEqual(profile.intent_key, "tease_banter")
        self.assertTrue(profile.to_query_text())

        idx = StyleVectorIndex()
        rules = (
            StyleRuleDescriptor("r1", "run1", "玩梗吐槽", "s1"),
            StyleRuleDescriptor("r2", "run1", "轻松调侃", "s2"),
            StyleRuleDescriptor("r3", "run1", "严肃说明", "s3"),
        )
        fake_vecs = {
            "玩梗吐槽": [1.0, 0.0],
            "轻松调侃": [0.98, 0.2],
            "严肃说明": [0.0, 1.0],
        }

        class _FakeGateway:
            class _Port:
                @staticmethod
                def binding(_pid, _kind):
                    return "mock-bind"

            port = _Port()

            async def embed(self, _task, texts, provider_id=""):
                return "mock-bind", [fake_vecs[t] for t in texts]

        ok = await idx.ensure_indexed("owner-1", rules, gateway=_FakeGateway())
        self.assertTrue(ok)
        ranked_raw = idx.rank_candidates("owner-1", (0.95, 0.31), top_k=3, min_similarity=0.0, centroid_weight=0.0)
        ranked_smooth = idx.rank_candidates("owner-1", (0.95, 0.31), top_k=3, min_similarity=0.0, centroid_weight=0.125)
        self.assertEqual(ranked_smooth[0].signal_id, "r2")
        self.assertNotEqual(ranked_raw[0].similarity, ranked_smooth[0].similarity)

        cfg_legacy = AttentionDriftConfig(drift_level="subtle", anchor_policy="balanced")
        cfg_off = AttentionDriftConfig(drift_level="subtle", anchor_policy="balanced", reaction_style="off")
        self.assertEqual(cfg_legacy.instruction(), cfg_off.instruction())

        cfg_reserved = AttentionDriftConfig(drift_level="subtle", anchor_policy="balanced", reaction_style="reserved")
        out_reserved = cfg_reserved.instruction()
        self.assertNotEqual(out_reserved, cfg_off.instruction())
        self.assertIn("克制", out_reserved)

        facet = select_zone_c_style_micro_facet(
            enabled=True,
            probability=1.0,
            turn_posture="casual",
            seed_key="turn-42",
        )
        self.assertTrue(facet.startswith(ZONE_C_MICRO_FACET_HEADER))
        self.assertEqual(
            select_zone_c_style_micro_facet(enabled=True, probability=1.0, turn_posture="distressed", seed_key="turn-42"),
            "",
        )
        self.assertEqual(
            select_zone_c_style_micro_facet(enabled=True, probability=1.0, turn_posture="serious", seed_key="turn-42"),
            "",
        )

    def test_sharing_group_and_sticker_soft_eviction_with_lock_and_migration(self):
        groups = parse_sharing_groups([
            {
                "group_id": "friends_circle",
                "name": "老友小圈子",
                "capabilities": {"expression": True, "slang": True, "memory": False},
                "members": [
                    {"platform": "onebot", "scope_kind": "group", "scope_id": "g100"},
                    {"platform": "onebot", "scope_kind": "group", "scope_id": "g200"},
                    {"platform": "onebot", "scope_kind": "private", "scope_id": "*"},
                    {"platform": "onebot", "scope_kind": "private", "scope_id": "p_alice"},
                ],
            }
        ])
        reg = SharingGroupRegistry(groups)
        self.assertEqual(
            reg.peer_scope_ids(platform="onebot", scope_kind="group", scope_id="g100", capability="expression"),
            ("g200", "p_alice"),
        )
        self.assertEqual(
            reg.peer_scope_ids(platform="onebot", scope_kind="group", scope_id="g100", capability="memory"),
            (),
        )
        self.assertEqual(
            reg.peer_scope_ids(platform="onebot", scope_kind="private", scope_id="p_bob", capability="expression"),
            (),
        )

        with TemporaryDirectory(prefix="pc-share-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="share-test",
        ) as runtime:
            store = SharingGroupStore(runtime)
            store.save(groups)
            reloaded = store.load()
            self.assertEqual(
                reloaded.peer_scope_ids(platform="onebot", scope_kind="group", scope_id="g100", capability="slang"),
                ("g200", "p_alice"),
            )

        with TemporaryDirectory(prefix="pc-sem-") as tmp:
            sem_root = Path(tmp)
            s1 = SemanticStore(sem_root)
            with s1.db() as db:
                db.execute("DROP TABLE IF EXISTS reaction_lifecycle")
                db.execute("PRAGMA user_version = 9")
            s2 = SemanticStore(sem_root)
            with s2.db(read_only=True) as db:
                ver = db.execute("PRAGMA user_version").fetchone()[0]
                self.assertEqual(ver, 9)
                tbl = db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='reaction_lifecycle'"
                ).fetchone()
                self.assertIsNotNone(tbl)

            owner = "role-1"
            old_ts = 1_000_000.0
            now_ts = old_ts + 30 * 86400.0
            for idx in range(5):
                item_id = f"stk-{idx}"
                s2.put(owner, "reaction", item_id, {"caption": f"sticker {idx}", "source": "private_capture"}, enabled=True)
                with s2.db() as db:
                    db.execute(
                        """INSERT INTO reaction_lifecycle(owner, id, locked, created_at, updated_at)
                           VALUES (?, ?, 0, ?, ?)
                           ON CONFLICT(owner, id) DO UPDATE SET created_at=excluded.created_at""",
                        (owner, item_id, old_ts + idx * 10, old_ts),
                    )
            s2.set_reaction_locked(owner, "stk-0", locked=True, now=old_ts)
            self.assertTrue(s2.is_reaction_locked(owner, "stk-0"))

            res = enforce_reaction_library_capacity(
                s2, owner, max_active=3, grace_days=14, now=now_ts,
            )
            self.assertEqual(res.evicted_count, 2)
            self.assertNotIn("stk-0", res.evicted_ids)
            self.assertTrue(s2.get(owner, "reaction", "stk-0")["enabled"])
            archived_id = res.evicted_ids[0]
            self.assertFalse(s2.get(owner, "reaction", archived_id)["enabled"])
            s2.restore_archived_reaction(owner, archived_id, now=now_ts + 10)
            self.assertTrue(s2.get(owner, "reaction", archived_id)["enabled"])

    async def test_rich_send_orchestrator_text_tool_recovery_and_wal_probe(self):
        defaults = _reply_settings_defaults()
        self.assertFalse(defaults["rich_send_orchestrator_enabled"])

        snap = HotPrefixSnapshot.capture(
            system_prompt="你是测试角色",
            messages=[{"role": "user", "content": "哈哈笑死"}],
            model_id="test-model",
        )
        raw_plan_json = json.dumps({
            "quote_alias": "m1",
            "attach_voice": False,
            "nodes": [
                {"kind": "reply", "text": "试图改写正文"},
                {"kind": "emoji", "ref": "m1:0"},
                {"kind": "emoji", "ref": "m99:0"},
            ],
        })
        validated = validate_rich_send_plan(
            raw_plan_json,
            valid_aliases=("m1",),
            valid_emoji_refs=("m1:0",),
            prefix_hash=snap.prefix_hash,
        )
        self.assertEqual(validated.quote_alias, "m1")
        self.assertEqual(len(validated.nodes), 2)
        self.assertEqual(validated.nodes[0].kind, "reply")
        self.assertEqual(validated.nodes[0].ref, "")
        self.assertEqual(validated.nodes[1].ref, "m1:0")

        async def _slow_invoker(_snap, _payload):
            await asyncio.sleep(0.35)
            return raw_plan_json

        orch = HotPrefixRichSendOrchestrator(enabled=True, timeout_seconds=0.2)
        fallback_plan = await orch.plan_parallel(
            snapshot=snap,
            invoker=_slow_invoker,
            valid_aliases=("m1",),
            valid_emoji_refs=("m1:0",),
        )
        self.assertEqual(fallback_plan.fallback_reason, "timeout_fail_open")
        self.assertEqual(fallback_plan.nodes, (RichSendNode("reply"),))

        schemas = {
            "get_weather": {
                "type": "object",
                "properties": {"city": {"type": "string", "minLength": 1}},
                "required": ["city"],
                "additionalProperties": False,
            }
        }
        code_reply = '示例写法：\n```xml\n<tool_call>{"name": "get_weather", "arguments": {"city": "Tokyo"}}</tool_call>\n```'
        rec_code = recover_plaintext_tool_calls(code_reply, schemas)
        self.assertEqual(rec_code.recovered_calls, ())
        self.assertIn("<tool_call>", rec_code.cleaned_text)

        raw_reply = '好的我查一下<tool_call>{"name": "get_weather", "arguments": {"city": "Tokyo"}}</tool_call>'
        rec = recover_plaintext_tool_calls(raw_reply, schemas)
        self.assertEqual(len(rec.recovered_calls), 1)
        self.assertEqual(rec.recovered_calls[0].name, "get_weather")
        self.assertEqual(rec.recovered_calls[0].arguments, {"city": "Tokyo"})
        self.assertEqual(rec.cleaned_text.strip(), "好的我查一下")

        bad_reply = '<invoke name="get_weather"><parameter name="wrong">1</parameter></invoke>'
        rec_bad = recover_plaintext_tool_calls(bad_reply, schemas)
        self.assertEqual(rec_bad.recovered_calls, ())
        self.assertEqual(len(rec_bad.rejected_diagnostics), 1)
        self.assertIn("schema", rec_bad.rejected_diagnostics[0].reason)

        stripped_text, stripped_names = strip_plaintext_tool_calls(raw_reply, {"get_weather"})
        self.assertEqual(stripped_text.strip(), "好的我查一下")
        self.assertEqual(stripped_names, ("get_weather",))
        code_text, code_names = strip_plaintext_tool_calls(code_reply, {"get_weather"})
        self.assertIn("<tool_call>", code_text)
        self.assertEqual(code_names, ())

        with TemporaryDirectory(prefix="pc-wal-") as tmp:
            local_db = Path(tmp) / "test.sqlite3"
            clear_wal_probe_cache()
            local_res = probe_sqlite_wal_safety(local_db, requested_mode="AUTO")
            self.assertEqual(local_res.effective_mode, "WAL")
            self.assertFalse(local_res.fallback_triggered)

            clear_wal_probe_cache()
            with patch(
                "companion_v2.storage.wal_probe.detect_filesystem_hint",
                return_value="network:nfs4",
            ):
                nfs_res = probe_sqlite_wal_safety(local_db, requested_mode="AUTO")
                self.assertEqual(nfs_res.effective_mode, "DELETE")
                self.assertTrue(nfs_res.fallback_triggered)
                self.assertEqual(nfs_res.to_dict()["badge"], "已自动降级 DELETE")
                conn = sqlite3.connect(str(local_db))
                try:
                    applied = apply_safe_journal_mode(conn, db_path=local_db, requested_mode="AUTO")
                    self.assertEqual(applied.effective_mode, "DELETE")
                finally:
                    conn.close()

            plan = resolve_performance_plan({"profile": "balanced"}, total_memory_bytes=8 * 1024**3, cpu_count=8)
            payload = plan.to_payload()
            self.assertIn("wal_diagnostic", payload)
            self.assertIn("journal_mode", payload["values"])

    def test_backward_compatible_defaults_preserve_existing_behavior(self):
        rs = _reply_settings_defaults()
        self.assertEqual(rs["reply_length_preference"], "balanced")
        self.assertFalse(rs["rich_send_orchestrator_enabled"])
        self.assertEqual(rs["attention_reaction_style"], "off")
        self.assertFalse(rs["style_micro_facet_enabled"])
        self.assertAlmostEqual(rs["style_micro_facet_probability"], 0.15)

    def test_style_micro_facet_in_output_fields_and_json_word_list_parsing(self):
        from companion_v2.conversation.humanized_expression import (
            DEFAULT_STYLE_MICRO_FACETS,
            parse_style_micro_facets,
        )
        from companion_v2.conversation.text_processing import OUTPUT_TEXT_FIELDS

        self.assertIn("style_micro_facet_enabled", OUTPUT_TEXT_FIELDS)
        self.assertIn("style_micro_facet_probability", OUTPUT_TEXT_FIELDS)
        self.assertIn("style_micro_facets", OUTPUT_TEXT_FIELDS)

        self.assertEqual(parse_style_micro_facets(""), ())
        self.assertEqual(parse_style_micro_facets("[]"), ())
        self.assertEqual(parse_style_micro_facets('["切面A", "切面B"]'), ("切面A", "切面B"))
        self.assertEqual(parse_style_micro_facets("切面A\n切面B\n"), ("切面A", "切面B"))

        # Saving empty word-list "[]" must fall back to defaults and NEVER inject literal "[]"
        facet_empty = select_zone_c_style_micro_facet(
            enabled=True,
            probability=1.0,
            custom_facets="[]",
            turn_posture="casual",
            seed_key="seed-empty-list",
        )
        self.assertTrue(facet_empty.startswith(ZONE_C_MICRO_FACET_HEADER))
        body = facet_empty.removeprefix(ZONE_C_MICRO_FACET_HEADER)
        self.assertNotEqual(body, "[]")
        self.assertIn(body, DEFAULT_STYLE_MICRO_FACETS)

        facet_custom = select_zone_c_style_micro_facet(
            enabled=True,
            probability=1.0,
            custom_facets='["轻轻吐槽一句", "顺手补一个生活细节"]',
            turn_posture="casual",
            seed_key="seed-custom-json",
        )
        body_custom = facet_custom.removeprefix(ZONE_C_MICRO_FACET_HEADER)
        self.assertIn(body_custom, ("轻轻吐槽一句", "顺手补一个生活细节"))

    async def test_rich_send_orchestrator_end_to_end_producer_and_consumer(self):
        from types import SimpleNamespace
        from astrbot.core.message.components import At, Image, Plain, Reply
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_outbound import (
            _resolve_rich_send_image,
            await_core_reply_rich_send_plan,
            group_sticker_borrow_buffer,
            prepare_core_reply_outbound_message,
            start_core_reply_rich_send_orchestrator,
        )
        from companion_v2.expression.post_reply_sticker import ContextBorrowedSticker

        class _Ev:
            def __init__(self, umo: str = "onebot:group:g1"):
                self._extras: dict = {}
                self.unified_msg_origin = umo

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

        # Default OFF: producer returns None and does nothing
        ev_off = _Ev()
        ev_off.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "prepared": {
                "channel": "group",
                "outbound_settings": dict(OUTBOUND_DEFAULTS),
                "presentation_settings": {"rich_send_orchestrator_enabled": False},
            }
        })
        self.assertIsNone(start_core_reply_rich_send_orchestrator(ev_off, req=SimpleNamespace(system_prompt="s", contexts=[])))

        # Enabled: producer -> await -> consumer applies quote_alias, attach_voice, before(at+emoji), after(pic)
        img_emoji = Image.fromURL("https://example.com/emoji.png")
        img_pic = Image.fromURL("https://example.com/pic.png")
        invoker_calls: list[dict] = []

        async def _fake_invoker(snapshot, payload):
            invoker_calls.append({"prefix_hash": snapshot.prefix_hash, "payload": payload})
            return {
                "quote_alias": "m1",
                "attach_voice": True,
                "nodes": [
                    {"kind": "at", "ref": "u200"},
                    {"kind": "emoji", "ref": "m1:0"},
                    {"kind": "reply"},
                    {"kind": "pic", "ref": "tool_result:auto_send:0"},
                ],
            }

        ev_on = _Ev()
        prepared = {
            "channel": "group",
            "event_id": "evt-1",
            "message_alias_map": {"m1": "msg-orig-1"},
            "message_alias_meta": {"m1": {"speaker_id": "u200", "distance_from_latest": 0}},
            "outbound_settings": {**OUTBOUND_DEFAULTS, "rich_send_orchestrator_enabled": True},
            "presentation_settings": {"rich_send_orchestrator_enabled": True},
            "native_input": SimpleNamespace(principal=SimpleNamespace(native_account_id="u100")),
        }
        core = {
            "prepared": prepared,
            "_rich_send_emoji_map": {"m1:0": img_emoji},
            "_pending_auto_send_images": [img_pic],
        }
        ev_on.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        req = SimpleNamespace(system_prompt="system", contexts=[{"role": "user", "content": "hi"}], model="m")
        task = start_core_reply_rich_send_orchestrator(ev_on, req, invoker=_fake_invoker)
        self.assertIsNotNone(task)
        plan = await await_core_reply_rich_send_plan(ev_on, core=core, timeout_seconds=1.0)
        self.assertIsNotNone(plan)
        self.assertEqual(len(invoker_calls), 1)
        self.assertEqual(plan.quote_alias, "m1")
        self.assertTrue(plan.attach_voice)

        out = prepare_core_reply_outbound_message(ev_on, prepared, "正文回复")
        chain = out.chain
        self.assertTrue(isinstance(chain[0], Reply) and str(chain[0].id) == "msg-orig-1")
        self.assertTrue(any(isinstance(c, At) and str(c.qq) == "u200" for c in chain))
        self.assertEqual(sum(1 for c in chain if c is img_emoji), 1)
        self.assertEqual(sum(1 for c in chain if c is img_pic), 1)
        plain_idx = next(i for i, c in enumerate(chain) if isinstance(c, Plain))
        emoji_idx = next(i for i, c in enumerate(chain) if c is img_emoji)
        pic_idx = next(i for i, c in enumerate(chain) if c is img_pic)
        self.assertLess(emoji_idx, plain_idx)
        self.assertGreater(pic_idx, plain_idx)
        self.assertTrue(core.get("_pending_auto_send_bundled"))
        self.assertNotIn("_pending_auto_send_images", core)
        self.assertTrue(core.get("_rich_send_attach_voice"))

        # before_reply_nodes pic placement emits placed image ONCE before reply and appends only unplaced remainder after reply
        img_before = Image.fromURL("https://example.com/before.png")
        img_unplaced = Image.fromURL("https://example.com/unplaced.png")

        async def _before_pic_invoker(_snapshot, _payload):
            return {
                "quote_alias": "",
                "attach_voice": False,
                "nodes": [
                    {"kind": "pic", "ref": "tool_result:auto_send:0"},
                    {"kind": "reply"},
                    {"kind": "pic", "ref": "tool_result:auto_send:0"},
                ],
            }

        ev_before = _Ev("onebot:group:g_before")
        prepared_before = {
            "channel": "group",
            "event_id": "evt-before",
            "outbound_settings": {**OUTBOUND_DEFAULTS, "rich_send_orchestrator_enabled": True},
            "presentation_settings": {"rich_send_orchestrator_enabled": True},
            "native_input": SimpleNamespace(principal=SimpleNamespace(native_account_id="u100")),
        }
        core_before = {
            "prepared": prepared_before,
            "_pending_auto_send_images": [img_before, img_unplaced],
        }
        ev_before.set_extra(CORE_REPLY_CONTEXT_EXTRA, core_before)
        task_before = start_core_reply_rich_send_orchestrator(ev_before, req, invoker=_before_pic_invoker)
        self.assertIsNotNone(task_before)
        await await_core_reply_rich_send_plan(ev_before, core=core_before, timeout_seconds=1.0)
        out_before = prepare_core_reply_outbound_message(ev_before, prepared_before, "先发图再配文")
        chain_before = out_before.chain
        self.assertEqual(sum(1 for c in chain_before if c is img_before), 1)
        self.assertEqual(sum(1 for c in chain_before if c is img_unplaced), 1)
        plain_before_idx = next(i for i, c in enumerate(chain_before) if isinstance(c, Plain))
        img_before_idx = next(i for i, c in enumerate(chain_before) if c is img_before)
        img_unplaced_idx = next(i for i, c in enumerate(chain_before) if c is img_unplaced)
        self.assertLess(img_before_idx, plain_before_idx)
        self.assertGreater(img_unplaced_idx, plain_before_idx)
        self.assertTrue(core_before.get("_pending_auto_send_bundled"))
        self.assertNotIn("_pending_auto_send_images", core_before)

        # Real ContextBorrowedSticker (file_path / url) resolution both directly and via GroupStickerBorrowBuffer
        with TemporaryDirectory(prefix="pc-rich-borrow-") as tmp:
            local_sticker = Path(tmp) / "borrowed_local.png"
            local_sticker.write_bytes(_make_png_bytes(64, 64))
            stk_local = ContextBorrowedSticker(
                item_id="borrow-local",
                observed_at=100.0,
                sender_id="u200",
                file_path=str(local_sticker),
                url="https://example.com/fallback-ignored.png",
            )
            stk_url = ContextBorrowedSticker(
                item_id="borrow-url",
                observed_at=101.0,
                sender_id="u201",
                file_path="",
                url="https://example.com/borrowed-remote.gif",
            )
            resolved_local = _resolve_rich_send_image("s0", {"s0": stk_local})
            resolved_url = _resolve_rich_send_image("s1", {"s1": stk_url})
            self.assertIsInstance(resolved_local, Image)
            self.assertEqual(Path(getattr(resolved_local, "path", "")).resolve(strict=False), local_sticker.resolve(strict=False))
            self.assertIsInstance(resolved_url, Image)
            self.assertEqual(getattr(resolved_url, "file", ""), "https://example.com/borrowed-remote.gif")

            borrow_scope = "onebot:group:g_borrow_rich_send"
            buf = group_sticker_borrow_buffer()
            buf.clear(borrow_scope)
            try:
                buf.observe(
                    borrow_scope,
                    item_id="borrow-local",
                    file_path=str(local_sticker),
                    url="https://example.com/fallback-ignored.png",
                    sender_id="u200",
                )
                buf.observe(
                    borrow_scope,
                    item_id="borrow-url",
                    url="https://example.com/borrowed-remote.gif",
                    sender_id="u201",
                )
                borrow_payloads: list[dict] = []

                async def _borrow_invoker(_snapshot, payload):
                    borrow_payloads.append(payload)
                    return {
                        "quote_alias": "",
                        "attach_voice": False,
                        "nodes": [
                            {"kind": "emoji", "ref": "sticker:borrow_0"},
                            {"kind": "reply"},
                            {"kind": "emoji", "ref": "sticker:borrow_1"},
                        ],
                    }

                ev_borrow = _Ev(borrow_scope)
                prepared_borrow = {
                    "channel": "group",
                    "event_id": "evt-borrow",
                    "group_scroll_key": borrow_scope,
                    "outbound_settings": {**OUTBOUND_DEFAULTS, "rich_send_orchestrator_enabled": True},
                    "presentation_settings": {"rich_send_orchestrator_enabled": True},
                    "native_input": SimpleNamespace(principal=SimpleNamespace(native_account_id="u100")),
                }
                core_borrow = {"prepared": prepared_borrow}
                ev_borrow.set_extra(CORE_REPLY_CONTEXT_EXTRA, core_borrow)
                task_borrow = start_core_reply_rich_send_orchestrator(ev_borrow, req, invoker=_borrow_invoker)
                self.assertIsNotNone(task_borrow)
                await await_core_reply_rich_send_plan(ev_borrow, core=core_borrow, timeout_seconds=1.0)
                self.assertEqual(len(borrow_payloads), 1)
                self.assertIn("sticker:borrow_0", borrow_payloads[0]["allowed_emoji_refs"])
                self.assertIn("sticker:borrow_1", borrow_payloads[0]["allowed_emoji_refs"])

                out_borrow = prepare_core_reply_outbound_message(ev_borrow, prepared_borrow, "顺手借两个群表情")
                chain_borrow = out_borrow.chain
                imgs_borrow = [(i, c) for i, c in enumerate(chain_borrow) if isinstance(c, Image)]
                self.assertEqual(len(imgs_borrow), 2)
                plain_borrow_idx = next(i for i, c in enumerate(chain_borrow) if isinstance(c, Plain))
                self.assertLess(imgs_borrow[0][0], plain_borrow_idx)
                self.assertGreater(imgs_borrow[1][0], plain_borrow_idx)
                self.assertEqual(
                    Path(getattr(imgs_borrow[0][1], "path", "")).resolve(strict=False),
                    local_sticker.resolve(strict=False),
                )
                self.assertEqual(getattr(imgs_borrow[1][1], "file", ""), "https://example.com/borrowed-remote.gif")
            finally:
                buf.clear(borrow_scope)

    async def test_sharing_group_typed_peers_wildcards_and_slang_cross_group_recall(self):
        from types import SimpleNamespace
        from companion_v2.conversation.scope_family import group_identity_key
        from companion_v2.conversation.style_context import ConversationExpressionStyleContext
        from companion_v2.execution.models import digest
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.memory.group.access import owner_key as group_mem_owner_key
        from companion_v2.memory.group.slang import GroupSlang

        role = SubjectRef("inst-s", SubjectKind.BOT, "role-1")
        scope_g1 = ScopeRef("inst-s", "onebot", ScopeKind.GROUP, "g1", "bot-1", "acc-1", "g1", "g1")
        scope_g2 = ScopeRef("inst-s", "onebot", ScopeKind.GROUP, "g2", "bot-1", "acc-1", "g2", "g2")
        scope_g3 = ScopeRef("inst-s", "onebot", ScopeKind.GROUP, "g3", "bot-1", "acc-1", "g3", "g3")
        scope_priv = ScopeRef("inst-s", "onebot", ScopeKind.PRIVATE, "p_alice", "bot-1", "acc-1", "p_alice", "p_alice")

        def _make_ctx(scope: ScopeRef):
            return SimpleNamespace(
                scope=scope,
                key=scope.key,
                role_binding=SimpleNamespace(scope=scope, role=role, revision=1),
            )

        ctx_g1 = _make_ctx(scope_g1)
        ctx_g2 = _make_ctx(scope_g2)
        ctx_g3 = _make_ctx(scope_g3)
        ctx_priv = _make_ctx(scope_priv)

        with TemporaryDirectory(prefix="pc-share-e2e-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="inst-s",
        ) as runtime:
            store = SharingGroupStore(runtime)
            store.save([
                {
                    "group_id": "mixed_circle",
                    "name": "混合相通组",
                    "capabilities": {"expression": True, "slang": True, "memory": False},
                    "members": [
                        {"platform": "onebot", "scope_kind": "group", "scope_id": "g1"},
                        {"platform": "onebot", "scope_kind": "group", "scope_id": "g2"},
                        {"platform": "onebot", "scope_kind": "private", "scope_id": "p_alice"},
                    ],
                }
            ])

            # Style context _family: group peer gets group digest, private peer gets private digest (NEVER raw id, NEVER group-wrapped!)
            style_ctx = ConversationExpressionStyleContext(SimpleNamespace(runtime=runtime))
            fam_g1 = set(style_ctx._family(ctx_g1))
            self.assertIn(digest(scope_g2), fam_g1)
            self.assertIn(group_identity_key(scope_g2), fam_g1)
            self.assertIn(digest(scope_priv), fam_g1)
            wrong_wrapped_priv = ScopeRef("inst-s", "onebot", ScopeKind.GROUP, "p_alice", "bot-1", "acc-1", "p_alice", "p_alice")
            self.assertNotIn(digest(wrong_wrapped_priv), fam_g1)

            fam_priv = set(style_ctx._family(ctx_priv))
            self.assertIn(digest(scope_g1), fam_priv)
            self.assertIn(group_identity_key(scope_g1), fam_priv)
            self.assertNotIn("g1", fam_priv)

            # GroupSlang cross-group recall: Group 2 recalls Group 1's slang; Group 3 does NOT
            sem_dir = Path(tmp) / "sem"
            sem_dir.mkdir(parents=True, exist_ok=True)
            sem_store = SemanticStore(sem_dir)

            class _FakeAccess:
                @staticmethod
                def check(_ctx, _cap):
                    return True

                @staticmethod
                def _input_for_owner(_owner, _ref):
                    return {"ok": True}

            class _FakeSearch:
                @staticmethod
                async def search(_owner, _kind, _intent, *, context=None, limit=5, persist_vectors=True):
                    return {
                        "items": [],
                        "mode": "exact_term",
                        "embedded": 0,
                        "ranking": "exact_term_first",
                        "eligible": 0,
                        "complete": True,
                        "fallback_reason": None,
                    }

            class _FakeService:
                store = sem_store
                search = _FakeSearch()
                app = SimpleNamespace(
                    messages=SimpleNamespace(
                        group_memory=SimpleNamespace(runtime=runtime, access=_FakeAccess())
                    )
                )

                @staticmethod
                def check(_ctx):
                    return True

                @staticmethod
                def owner(ctx):
                    s = ctx.scope
                    return digest([
                        "semantic-owner.v1", s.installation_id, s.platform, s.bot_id, s.account_id,
                        s.kind, s.native_scope_id, s.session_id if s.kind is ScopeKind.GROUP else "",
                        ctx.role_binding.role,
                    ])

                def validate_item(self, item, ctx):
                    return slang.validate(item, ctx)

            slang = GroupSlang(_FakeService())
            slang.save(
                ctx_g1,
                term="星轨茶会",
                meaning="群里每周五晚上的摸鱼聊天时间",
                usage="今晚星轨茶会开吗",
                evidence=[{"kind": "input", "id": "ev-1"}],
                source="conversation",
            )
            self.assertEqual(slang.shared_peer_group_ids(ctx_g2), ("g1",))
            res_g2 = await slang.search(ctx_g2, "今晚星轨茶会几点开始")
            self.assertEqual(len(res_g2["items"]), 1)
            self.assertEqual(res_g2["items"][0]["payload"]["term"], "星轨茶会")
            self.assertEqual(res_g2["items"][0]["payload"]["group_owner"], group_mem_owner_key(ctx_g1))

            matched_g2 = slang.match_context(ctx_g2, "明天还有星轨茶会吗")
            self.assertEqual(len(matched_g2), 1)
            self.assertEqual(matched_g2[0]["term"], "星轨茶会")

            # Group 3 is NOT in mixed_circle -> 0 shared slang leaked
            res_g3 = await slang.search(ctx_g3, "今晚星轨茶会几点开始")
            self.assertEqual(res_g3["items"], [])
            self.assertEqual(slang.match_context(ctx_g3, "明天还有星轨茶会吗"), [])

            # Wildcard group sharing: g3 matches "*" group rule when candidate scopes are provided
            reg_wild = SharingGroupRegistry(parse_sharing_groups([
                {
                    "group_id": "all_groups",
                    "name": "全群共享",
                    "capabilities": {"expression": True, "slang": True, "memory": False},
                    "members": [{"platform": "onebot", "scope_kind": "group", "scope_id": "*"}],
                }
            ]))
            wild_peers = reg_wild.peer_descriptors(
                platform="onebot",
                scope_kind="group",
                scope_id="g1",
                capability="expression",
                candidate_scopes=(("onebot", "group", "g1"), ("onebot", "group", "g2"), ("onebot", "private", "p_alice")),
            )
            self.assertEqual([(p.scope_kind, p.scope_id) for p in wild_peers], [("group", "g2")])

    def test_edge_caps_raw_json_guard_delete_cleanup_eviction_and_wal_delete(self):
        from companion_v2.expression.reaction_eviction import select_soft_eviction_candidates
        from companion_v2.model_gateway.media_budget import MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE

        # Consistent 1024 active max edge across media_budget, core_reply_media, tuning_config
        self.assertEqual(MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE, 1024)
        self.assertEqual(core_reply_media.MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE, 1024)
        edge_field = next(f for f in TUNING_FIELDS if f.key == "layered_image_active_max_edge")
        self.assertEqual(edge_field.maximum, 1024)

        # Benign prose JSON mentioning a tool name without arguments/parameters is NEVER stripped
        benign = '示例配置：{"name": "get_weather", "status": "ok"} 请确认。'
        stripped_text, stripped_names = strip_plaintext_tool_calls(benign, {"get_weather"})
        self.assertEqual(stripped_names, ())
        self.assertEqual(stripped_text, benign)

        rec_benign = recover_plaintext_tool_calls(benign, {"get_weather": {"type": "object"}}, allow_raw_json=True)
        self.assertEqual(rec_benign.recovered_calls, ())
        self.assertEqual(rec_benign.cleaned_text, benign)

        real_raw = '查一下 {"name": "get_weather", "arguments": {"city": "Osaka"}} 马上好'
        stripped_real, real_names = strip_plaintext_tool_calls(real_raw, {"get_weather"})
        self.assertEqual(real_names, ("get_weather",))
        self.assertNotIn("Osaka", stripped_real)

        # SemanticStore.delete cleans up reaction_lifecycle so recreated ID has fresh state
        with TemporaryDirectory(prefix="pc-sem-del-") as tmp:
            store = SemanticStore(Path(tmp))
            owner = "role-del"
            old_ts = 1_000_000.0
            put_res = store.put(owner, "reaction", "stk-recreate", {"caption": "old", "source": "private_capture"}, enabled=True)
            store.set_reaction_locked(owner, "stk-recreate", locked=True, now=old_ts)
            with store.db() as db:
                db.execute(
                    "UPDATE reaction_lifecycle SET created_at=?, archived_reason='old_archive' WHERE owner=? AND id=?",
                    (old_ts, owner, "stk-recreate"),
                )
            self.assertTrue(store.is_reaction_locked(owner, "stk-recreate"))
            store.delete(owner, "reaction", "stk-recreate", expected=put_res["revision"])
            with store.db(read_only=True) as db:
                row = db.execute(
                    "SELECT * FROM reaction_lifecycle WHERE owner=? AND id=?",
                    (owner, "stk-recreate"),
                ).fetchone()
            self.assertIsNone(row)
            store.put(owner, "reaction", "stk-recreate", {"caption": "new", "source": "private_capture"}, enabled=True)
            self.assertFalse(store.is_reaction_locked(owner, "stk-recreate"))

        # Disliked stickers (affinity_score < 0) evict BEFORE neutral (0) and liked (> 0)
        chosen, _, _ = select_soft_eviction_candidates(
            [
                {"id": "stk-neutral", "use_count": 0, "last_used_at": 100.0, "created_at": 100.0, "affinity_score": 0, "locked": False},
                {"id": "stk-disliked", "use_count": 5, "last_used_at": 500.0, "created_at": 200.0, "affinity_score": -3, "locked": False},
                {"id": "stk-liked", "use_count": 0, "last_used_at": 50.0, "created_at": 50.0, "affinity_score": 4, "locked": False},
            ],
            max_active=2,
            now=10_000_000.0,
            grace_days=14,
        )
        self.assertEqual(chosen, ("stk-disliked",))

        # Explicit DELETE mode does not falsely claim wal_safe=True without probing
        with TemporaryDirectory(prefix="pc-wal-del-") as tmp:
            db_path = Path(tmp) / "delete_mode.sqlite3"
            clear_wal_probe_cache()
            del_probe = probe_sqlite_wal_safety(db_path, requested_mode="DELETE")
            self.assertEqual(del_probe.effective_mode, "DELETE")
            self.assertFalse(del_probe.wal_safe)
            self.assertFalse(del_probe.fallback_triggered)


if __name__ == "__main__":
    unittest.main()
