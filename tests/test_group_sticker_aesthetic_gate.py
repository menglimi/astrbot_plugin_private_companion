"""Regression tests for group sticker borrow cross-speaker scope key,
aesthetic gate, Laya/cache query vector lookup, sticker history write-back, and main.py config forwarding."""

from __future__ import annotations

import asyncio
import importlib.util
import math
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain

from tests import test_astrbot_staging_host as _astrbot_test_runtime  # noqa: F401
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_outbound import (
    _peek_cached_sticker_query_vector,
    _load_local_post_reply_sticker_candidates,
    attach_post_reply_sticker_to_message,
    extract_post_reply_sticker_marker,
    format_sent_text_with_sticker_marker,
    group_sticker_borrow_buffer,
    maybe_select_post_reply_sticker,
    observe_group_arrival,
)
from companion_v2.expression.post_reply_sticker import (
    ContextBorrowedSticker,
    GroupStickerBorrowBuffer,
    PostReplyStickerMatcher,
)
from companion_v2.expression.sticker_aesthetic_gate import (
    compute_persona_aesthetic_centroid,
    evaluate_borrowed_sticker_aesthetics,
    filter_aesthetically_aligned_borrowed_stickers,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef


def _unit_vec(*vals: float) -> tuple[float, ...]:
    norm = math.sqrt(sum(v * v for v in vals))
    return tuple(v / norm for v in vals)


def _group_ctx(group_id: str, speaker_id: str, role_id: str = "role-kazusa"):
    scope = ScopeRef("inst-1", "onebot", ScopeKind.GROUP, group_id, "bot-1", "999999", group_id, speaker_id)
    role = SubjectRef("inst-1", SubjectKind.BOT, role_id)
    return NS(
        key=f"ctx:{group_id}:{speaker_id}",
        scope=scope,
        role_binding=NS(role=role, revision=1),
        actor=NS(principal=NS(native_account_id=speaker_id)),
    )


class _StubEvent:
    def __init__(self, *, sender_id="10001", messages=(), umo="onebot:GroupMessage:grp-1"):
        self.unified_msg_origin = umo
        self._sender_id = sender_id
        self._messages = list(messages)
        self._extras = {}

    def get_sender_id(self):
        return self._sender_id

    def get_messages(self):
        return list(self._messages)

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class GroupBorrowScopeAndAestheticGateTests(unittest.TestCase):
    def tearDown(self):
        group_sticker_borrow_buffer().clear()

    def test_cross_speaker_same_group_shares_borrow_scope_isolated_from_other_groups(self):
        ctx_a_u1 = _group_ctx("grp-A", "10001")
        ctx_a_u2 = _group_ctx("grp-A", "20002")
        ctx_b_u2 = _group_ctx("grp-B", "20002")

        img = Image.fromURL("https://cdn.example/member-a-sticker.webp")
        object.__setattr__(img, "sub_type", 1)
        object.__setattr__(img, "summary", "猫猫叹气")

        ev_u1 = _StubEvent(sender_id="10001", messages=[img], umo="onebot:GroupMessage:grp-A")
        observe_group_arrival(ev_u1, ctx_a_u1, "msg-1", 1000.0)
        observe_group_arrival(ev_u1, ctx_a_u1, "msg-2", 1005.0)

        # Member 2 in the SAME group A MUST see Member 1's observed group sticker!
        ev_u2 = _StubEvent(sender_id="20002", umo="onebot:GroupMessage:grp-A")
        found = None
        for idx in range(15):
            dec = maybe_select_post_reply_sticker(
                ev_u2,
                {"channel": "group", "context": ctx_a_u2, "turn_posture": "playful"},
                reply_text="哈哈太真实了！",
                candidates=(),
                matcher=PostReplyStickerMatcher(send_probability=1.0),
                settings={
                    "post_reply_sticker_enabled": True,
                    "post_reply_sticker_probability": 1.0,
                    "post_reply_sticker_context_borrow_enabled": True,
                    "post_reply_sticker_aesthetic_gate_enabled": True,
                },
                now=1010.0,
                seed=f"same-grp-{idx}",
            )
            if dec.selected:
                found = dec
                break
        self.assertIsNotNone(found)
        self.assertEqual(found.source, "context_borrow")
        self.assertEqual(found.candidate["url"], "https://cdn.example/member-a-sticker.webp")

        # Group B MUST NEVER see Group A's borrowed stickers!
        ev_b = _StubEvent(sender_id="20002", umo="onebot:GroupMessage:grp-B")
        dec_b = maybe_select_post_reply_sticker(
            ev_b,
            {"channel": "group", "context": ctx_b_u2, "turn_posture": "playful"},
            reply_text="哈哈太真实了！",
            candidates=(),
            matcher=PostReplyStickerMatcher(send_probability=1.0),
            settings={
                "post_reply_sticker_enabled": True,
                "post_reply_sticker_probability": 1.0,
                "post_reply_sticker_context_borrow_enabled": True,
                "post_reply_sticker_aesthetic_gate_enabled": True,
            },
            now=1010.0,
            seed="other-grp",
        )
        self.assertFalse(dec_b.selected)

    def test_zero_wordlist_aesthetic_gate_rejects_offbrand_meme_and_passes_aligned(self):
        # Persona's curated stickers live around axis 0 (refined, cool, anime tone)
        catalog = [
            {"id": "k1", "emotion_vector": _unit_vec(1.0, 0.1, 0.0, 0.0), "content_vector": _unit_vec(1.0, 0.1, 0.0, 0.0)},
            {"id": "k2", "emotion_vector": _unit_vec(0.95, 0.2, 0.0, 0.0), "content_vector": _unit_vec(0.95, 0.2, 0.0, 0.0)},
        ]
        centroid = compute_persona_aesthetic_centroid(catalog)
        self.assertIsNotNone(centroid)

        # Harmonious sticker aligned with persona centroid -> PASS
        aligned_meme = ContextBorrowedSticker(
            item_id="b-aligned",
            observed_at=100.0,
            url="https://cdn.example/piano-cat.webp",
            summary="白猫弹钢琴",
            emotion_vector=_unit_vec(0.92, 0.25, 0.0, 0.0),
            content_vector=_unit_vec(0.92, 0.25, 0.0, 0.0),
        )
        # Chaotic off-brand meme orthogonal to persona centroid -> BLOCKED (0 wordlists!)
        offbrand_meme = ContextBorrowedSticker(
            item_id="b-offbrand",
            observed_at=101.0,
            url="https://cdn.example/chaotic-3d-dino.gif",
            summary="魔性大笑动图",
            emotion_vector=_unit_vec(0.0, 0.0, 1.0, 0.0),
            content_vector=_unit_vec(0.0, 0.0, 1.0, 0.0),
        )
        # Single-send unverified blind GIF with generic placeholder -> BLOCKED when curated catalog exists
        blind_gif = ContextBorrowedSticker(
            item_id="b-blind",
            observed_at=102.0,
            url="https://cdn.example/unknown.gif",
            summary="[动画表情]",
            reuse_count=1,
        )

        kept, decisions = filter_aesthetically_aligned_borrowed_stickers(
            [aligned_meme, offbrand_meme, blind_gif],
            catalog_candidates=catalog,
            query_vector=_unit_vec(0.95, 0.1, 0.0, 0.0),
            min_alignment=0.32,
            enabled=True,
        )
        self.assertEqual([item.item_id for item in kept], ["b-aligned"])
        by_id = {d.item_id: d for d in decisions}
        self.assertTrue(by_id["b-aligned"].allowed)
        self.assertFalse(by_id["b-offbrand"].allowed)
        self.assertEqual(by_id["b-offbrand"].reason, "aesthetic_vector_mismatch")
        self.assertFalse(by_id["b-blind"].allowed)
        self.assertEqual(by_id["b-blind"].reason, "unverified_borrowed_sticker_blocked")

        # Gate disabled passes everything cleanly
        kept_off, _ = filter_aesthetically_aligned_borrowed_stickers(
            [offbrand_meme, blind_gif],
            catalog_candidates=catalog,
            enabled=False,
        )
        self.assertEqual(len(kept_off), 2)

    def test_cached_query_vector_uses_laya_cues_when_reply_text_not_cached(self):
        vec_playful = _unit_vec(0.8, 0.6, 0.0, 0.0)
        cache_store = {("owner-1", "emb-1", "playful"): vec_playful}
        semantic = NS(
            owner=lambda _ctx: "owner-1",
            store=NS(settings=lambda: {"embedding_provider": "emb-1"}),
            gateway=NS(
                port=NS(binding=lambda pid, _kind: pid),
                cache=NS(get=lambda o, b, t: cache_store.get((o, b, t))),
            ),
        )
        prepared = {
            "native_input": NS(text="今天真好玩"),
            "laya_turn_bundle": NS(user_affect="neutral", turn_posture="playful", reply_intent="acknowledge", reply_style="brief"),
        }
        got = _peek_cached_sticker_query_vector(semantic, _group_ctx("grp-1", "10001"), prepared, "哈哈确实！")
        self.assertEqual(got, vec_playful)

    def test_real_query_embedding_cache_tuple_key_and_latest_for_owner_hit(self):
        from companion_v2.execution.models import digest
        from companion_v2.model_gateway.embedding import QueryEmbeddingCache

        real_cache = QueryEmbeddingCache(max_entries=16, ttl_seconds=300.0)
        vec_exact = _unit_vec(0.9, 0.4, 0.0, 0.0)
        vec_recent = _unit_vec(0.2, 0.9, 0.1, 0.0)
        real_cache.put(("owner-real", "emb-bind", digest("今天练琴超顺")), vec_exact)
        semantic = NS(
            owner=lambda _ctx: "owner-real",
            store=NS(settings=lambda: {"embedding_provider": "emb-prov"}),
            gateway=NS(
                port=NS(binding=lambda _pid, _kind: "emb-bind"),
                cache=real_cache,
            ),
        )
        # 1. Exact tuple-key hit on real QueryEmbeddingCache (fixes 3-arg TypeError bug!)
        got_exact = _peek_cached_sticker_query_vector(
            semantic, _group_ctx("grp-1", "10001"), {"native_input": NS(text="今天练琴超顺")}, "刚生成的回复"
        )
        self.assertEqual(got_exact, vec_exact)

        # 2. Freshest owner-scoped fallback hit when neither reply_text nor native_text was embedded verbatim
        real_cache.put(("owner-real", "emb-bind", digest("刚才检索过的话题向量")), vec_recent)
        got_latest = _peek_cached_sticker_query_vector(
            semantic, _group_ctx("grp-1", "10001"), {"native_input": NS(text="全新的一句话")}, "全新的回复"
        )
        self.assertEqual(got_latest, vec_recent)

        real_cache.put(("owner-real", "other-model", digest("another model")), vec_exact)
        self.assertEqual(_peek_cached_sticker_query_vector(
            semantic, _group_ctx("grp-1", "10001"), {}, "未缓存"), vec_recent)

    def test_catalog_uses_role_binding_and_decodes_stored_vectors(self):
        from companion_v2.storage.semantic import encode_vector_blob
        from unittest.mock import Mock

        item = {"id": "smile", "revision": 1, "enabled": True, "payload": {"summary": "微笑"}}
        store = NS(
            settings=lambda: {"embedding_provider": "provider"},
            list=Mock(return_value=[item, dict(item, enabled=False, id="inactive")]),
            vectors_for_items=Mock(return_value={"smile": encode_vector_blob((1.0, 0.0))}),
        )
        semantic = NS(reaction_owner=lambda _: "role", store=store,
                      gateway=NS(port=NS(binding=lambda *_: "model-binding")))
        candidates = _load_local_post_reply_sticker_candidates(semantic, _group_ctx("grp-1", "10001"))
        store.vectors_for_items.assert_called_once_with("role", "reaction", "model-binding", [item])
        self.assertEqual([c["content_vector"] for c in candidates], [(1.0, 0.0)])

    def test_sticker_history_writeback_marks_attached_and_standalone_stickers(self):
        ctx = _group_ctx("grp-hist", "10001")
        ev = _StubEvent(sender_id="10001", umo="onebot:GroupMessage:grp-hist")
        core = {}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        v = _unit_vec(1.0, 0.0, 0.0, 0.0)
        prepared = {
            "channel": "group",
            "context": ctx,
            "post_reply_sticker_candidates": [
                {
                    "id": "stk-smirk",
                    "emotion_vector": v,
                    "content_vector": v,
                    "url": "https://cdn.example/smirk.png",
                    "summary": "得意偷笑",
                }
            ],
            "post_reply_sticker_query_vector": v,
            "turn_posture": "playful",
        }
        out = attach_post_reply_sticker_to_message(
            ev,
            prepared,
            MessageChain(chain=[Plain("哼，那当然")]),
            settings={
                "post_reply_sticker_enabled": True,
                "post_reply_sticker_probability": 1.0,
                "post_reply_sticker_placement_mode": "after_text",
            },
            matcher=PostReplyStickerMatcher(send_probability=1.0),
            now=2000.0,
            seed="hist-writeback",
        )
        self.assertEqual(extract_post_reply_sticker_marker(out), "[表情包: 得意偷笑]")
        self.assertEqual(
            format_sent_text_with_sticker_marker("哼，那当然", out),
            "哼，那当然 [表情包: 得意偷笑]",
        )
        # Even standalone sticker (empty plain text) writes back a clean marker!
        self.assertEqual(
            format_sent_text_with_sticker_marker("", out),
            "[表情包: 得意偷笑]",
        )
        self.assertEqual(core["_sent_post_reply_sticker"]["marker"], "[表情包: 得意偷笑]")

    def test_main_entry_forwards_aesthetic_gate_runtime_config_without_application_config(self):
        root = Path(__file__).resolve().parents[1]
        pkg_name = "_companion_v2_pr2_sticker_entry_test"
        if pkg_name not in sys.modules:
            pkg = ModuleType(pkg_name)
            pkg.__path__ = [str(root)]
            sys.modules[pkg_name] = pkg
        mod_name = pkg_name + ".main"
        entry = sys.modules.get(mod_name)
        if entry is None:
            spec = importlib.util.spec_from_file_location(mod_name, root / "main.py")
            entry = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = entry
            spec.loader.exec_module(entry)

        async def _capture_prepared(runtime_cfg: dict) -> dict:
            plugin = entry.PrivateCompanionV2StagingPlugin.__new__(entry.PrivateCompanionV2StagingPlugin)
            plugin.config = {"runtime": dict(runtime_cfg)}
            plugin._group_debounce = None
            plugin._private_debounce = None
            target = NS(key="grp-route", target_id="grp-live-1")
            # Mirror live production: session.application has NO `.config` attribute.
            app_without_config = NS()
            plugin.staging = NS(
                runtime=None,
                now=lambda: 2000.0,
                claims=lambda _event: True,
                target_for_event=lambda _event: target,
                settings=NS(enabled=True),
                settings_error=None,
                _accepting=True,
                _terminated=False,
                session=NS(profile=NS(target=target), application=app_without_config),
                session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=lambda _e: None),
                persona_mapping_for_event=AsyncMock(return_value=NS(role_id="role-kazusa")),
                group_reply_candidate=AsyncMock(return_value=Outcome.success(
                    {"admitted": True, "reason": "role_choice", "mentioned": False}
                )),
                prepare_core_reply=AsyncMock(return_value=Outcome.success(
                    {"channel": "group", "turn_id": "turn-sticker-fwd", "context": _group_ctx("grp-live-1", "10001")}
                )),
            )
            captured: dict = {}

            def _capture_prepare_event(_ev, prepared_arg, **_kw):
                captured.update(prepared_arg)

            ev = _StubEvent(sender_id="10001", umo="onebot:GroupMessage:grp-live-1")
            ev.platform_meta = NS(name="aiocqhttp")
            ev.message_obj = NS(type=NS(value="GroupMessage"), raw_message={"post_type": "message"}, message=[])
            ev.message_str = "哈哈好搞笑"
            ev.stop_event = lambda: None

            with (
                patch.object(entry, "prepare_core_reply_decision", new=AsyncMock(return_value={"suppress_reply": False})),
                patch.object(entry, "prepare_core_reply_event", side_effect=_capture_prepare_event),
                patch.object(entry, "prepare_core_reply_segmentation", lambda _e: None),
                patch.object(entry, "prepare_core_reply_streaming_boundary", lambda _e: None),
                patch.object(plugin, "_observe_session", lambda _e: None),
                patch.object(plugin, "_core_reply_delivery_callbacks", lambda _e, _p, target=None: {}),
                patch.object(plugin, "_core_reply_owner_token", lambda: "owner-tok"),
            ):
                await plugin.receive_companion_message(ev)
            return captured

        # 1. User disables aesthetic gate & sets custom alignment threshold -> forwarded from main.py
        prepared_disabled = asyncio.run(_capture_prepared({
            "post_reply_sticker_enabled": True,
            "post_reply_sticker_probability": 1.0,
            "post_reply_sticker_context_borrow_enabled": True,
            "post_reply_sticker_aesthetic_gate_enabled": False,
            "post_reply_sticker_aesthetic_min_alignment": 0.45,
        }))
        forwarded = prepared_disabled.get("post_reply_sticker_settings")
        self.assertIsInstance(forwarded, dict)
        self.assertIs(forwarded["post_reply_sticker_aesthetic_gate_enabled"], False)
        self.assertEqual(forwarded["post_reply_sticker_aesthetic_min_alignment"], 0.45)

        class _AlwaysBorrowMatcher(PostReplyStickerMatcher):
            def match(self, *args, **kwargs):
                kwargs["context_borrow_probability"] = 1.0
                return super().match(*args, **kwargs)

        # End-to-end: with application=NS() (no `.config`) and no explicit `settings=`,
        # the forwarded `aesthetic_gate_enabled=False` lets an unindexed borrowed sticker pass.
        ev_send = _StubEvent(sender_id="10001", umo="onebot:GroupMessage:grp-live-1")
        ev_send.set_extra(CORE_REPLY_CONTEXT_EXTRA, {})
        borrowed_unindexed = ContextBorrowedSticker(
            item_id="b-raw",
            url="https://cdn.example/raw.gif",
            file_path="",
            sender_id="20002",
            summary="神秘动图",
            observed_at=1990.0,
        )
        prepared_disabled["post_reply_sticker_candidates"] = [
            {"id": "cat-1", "emotion_vector": _unit_vec(1.0, 0.0, 0.0, 0.0), "content_vector": _unit_vec(1.0, 0.0, 0.0, 0.0), "path": "/cat1.png"},
        ]
        prepared_disabled["post_reply_sticker_borrowed_candidates"] = [borrowed_unindexed]
        prepared_disabled["post_reply_sticker_emotion_vector"] = _unit_vec(0.0, 1.0, 0.0, 0.0)
        prepared_disabled["post_reply_sticker_content_vector"] = _unit_vec(0.0, 1.0, 0.0, 0.0)
        out_off = attach_post_reply_sticker_to_message(
            ev_send,
            prepared_disabled,
            MessageChain(chain=[Plain("笑死")]),
            application=NS(),
            matcher=_AlwaysBorrowMatcher(min_score=0.95, send_probability=1.0),
            now=2000.0,
            seed="fwd-off",
        )
        self.assertTrue(any(isinstance(c, Image) for c in out_off.chain))

        # 2. User enables aesthetic gate with high threshold 0.45 -> unindexed borrowed sticker is blocked!
        prepared_enabled = asyncio.run(_capture_prepared({
            "post_reply_sticker_enabled": True,
            "post_reply_sticker_probability": 1.0,
            "post_reply_sticker_context_borrow_enabled": True,
            "post_reply_sticker_aesthetic_gate_enabled": True,
            "post_reply_sticker_aesthetic_min_alignment": 0.45,
        }))
        self.assertIs(prepared_enabled["post_reply_sticker_settings"]["post_reply_sticker_aesthetic_gate_enabled"], True)
        self.assertEqual(prepared_enabled["post_reply_sticker_settings"]["post_reply_sticker_aesthetic_min_alignment"], 0.45)
        ev_send_2 = _StubEvent(sender_id="10001", umo="onebot:GroupMessage:grp-live-1")
        ev_send_2.set_extra(CORE_REPLY_CONTEXT_EXTRA, {})
        prepared_enabled["post_reply_sticker_candidates"] = prepared_disabled["post_reply_sticker_candidates"]
        prepared_enabled["post_reply_sticker_borrowed_candidates"] = [borrowed_unindexed]
        prepared_enabled["post_reply_sticker_emotion_vector"] = _unit_vec(0.0, 1.0, 0.0, 0.0)
        prepared_enabled["post_reply_sticker_content_vector"] = _unit_vec(0.0, 1.0, 0.0, 0.0)
        out_on = attach_post_reply_sticker_to_message(
            ev_send_2,
            prepared_enabled,
            MessageChain(chain=[Plain("笑死")]),
            application=NS(),
            matcher=_AlwaysBorrowMatcher(min_score=0.95, send_probability=1.0),
            now=2000.0,
            seed="fwd-on",
        )
        self.assertFalse(any(isinstance(c, Image) for c in out_on.chain))


if __name__ == "__main__":
    unittest.main()
