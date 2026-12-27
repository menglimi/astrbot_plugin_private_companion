"""Focused regression tests for runtime stability guards, NTQQ 241 ack, recall gate, and transitive prefetch."""

from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.references.aspect_ratios import ASPECT_RATIOS, aspect_ratio_dimensions


class AspectRatioAndCoreReplyCadenceImportTests(unittest.TestCase):
    def test_aspect_ratio_dimensions_pure_domain(self) -> None:
        from astrbot_host.native_extensions.image_native import types as img_types

        self.assertIn("16:9", ASPECT_RATIOS)
        self.assertEqual(ASPECT_RATIOS, img_types.ASPECT_RATIOS)
        for ratio in ASPECT_RATIOS:
            self.assertEqual(
                aspect_ratio_dimensions(ratio, base_width=1024, base_height=1024),
                img_types.aspect_ratio_dimensions(ratio, base_width=1024, base_height=1024),
            )
        w, h = aspect_ratio_dimensions("16:9", base_width=1024, base_height=1024)
        self.assertGreater(w, h)
        self.assertEqual(w % 64, 0)
        self.assertEqual(h % 64, 0)
        with self.assertRaises(ValueError):
            aspect_ratio_dimensions("99:1")

    def test_core_reply_cadence_imports_scope_kind(self) -> None:
        from astrbot_host import core_reply_cadence

        self.assertIs(core_reply_cadence.ScopeKind, ScopeKind)


class RunnerInputChangeDeferralLogTests(unittest.IsolatedAsyncioTestCase):
    async def test_state_inputs_changed_is_in_expected_deferral_codes(self) -> None:
        from companion_v2.execution.runner import _EXPECTED_DEFERRAL_CODES

        self.assertIn("state_foreground_active", _EXPECTED_DEFERRAL_CODES)
        self.assertIn("state_inputs_changed", _EXPECTED_DEFERRAL_CODES)
        self.assertIn("planning_inputs_changed", _EXPECTED_DEFERRAL_CODES)


class RecallRouterOutcomeGateTests(unittest.TestCase):
    def test_detect_pending_host_signals_skips_sql_when_denied_or_disabled(self) -> None:
        from astrbot_host.turn_intent_router import _detect_pending_host_signals

        sql_calls: list[str] = []
        runtime = SimpleNamespace(
            read_one=lambda sql, params=(): (sql_calls.append(sql) or {"x": 1}),
        )
        scope = ScopeRef("inst-1", "onebot", ScopeKind.GROUP, "group-1")
        role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
        ctx = SimpleNamespace(
            key="origin::group-1",
            scope=scope,
            role_binding=SimpleNamespace(role=role),
            actor=SimpleNamespace(principal=SimpleNamespace(native_account_id="member-1")),
        )

        # Case 1: non-core actor -> Outcome.failed -> zero SQL queries, zero exceptions.
        app_denied = SimpleNamespace(
            runtime=runtime,
            now=lambda: datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc),
            configuration=SimpleNamespace(read=lambda *a, **kw: Outcome.failed("permission_denied", "no access")),
        )
        self.assertEqual(_detect_pending_host_signals(app_denied, ctx), ())
        self.assertEqual(sql_calls, [])

        # Case 2: recall transcription explicitly disabled -> zero SQL queries.
        app_disabled = SimpleNamespace(
            runtime=runtime,
            now=lambda: datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc),
            configuration=SimpleNamespace(
                read=lambda *a, **kw: Outcome.success(
                    SimpleNamespace(values={"conversation.recall.transcribe_enabled": False})
                )
            ),
        )
        self.assertEqual(_detect_pending_host_signals(app_disabled, ctx), ())
        self.assertEqual(sql_calls, [])

        # Case 3: authorized + enabled -> performs recall check cleanly.
        app_enabled = SimpleNamespace(
            runtime=runtime,
            now=lambda: datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc),
            configuration=SimpleNamespace(
                read=lambda *a, **kw: Outcome.success(
                    SimpleNamespace(values={"conversation.recall.transcribe_enabled": True})
                )
            ),
        )
        self.assertIn("recall_query", _detect_pending_host_signals(app_enabled, ctx))
        self.assertEqual(len(sql_calls), 1)


class CoreReplyResult241GracefulContinuationTests(unittest.IsolatedAsyncioTestCase):
    async def test_ambiguous_onebot_result_241_continues_to_next_bubble(self) -> None:
        from astrbot.core.message.components import Plain
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host import core_reply as cr
        from astrbot_host import core_reply_media_delivery as crmd

        class _FakeActionFailed(Exception):
            def __init__(self, msg: str):
                super().__init__(msg)
                self.info = {"status": "failed", "retcode": 100, "wording": msg}

        err_241 = _FakeActionFailed("send group message rejected: result=241 err=")
        self.assertEqual(cr.extract_ambiguous_onebot_send_code(err_241), "result=241")

        sent_parts: list[str] = []

        async def _wire_send(msg, *args, **kwargs):
            text = msg.chain[0].text
            sent_parts.append(text)
            if text == "第一句":
                raise err_241
            return {"message_id": "mid-2"}

        prepared = {
            "event_ref": "ev-241",
            "context": SimpleNamespace(scope=SimpleNamespace(kind=ScopeKind.PRIVATE)),
            "channel": "private",
        }
        extras: dict[str, object] = {}
        event = SimpleNamespace(
            send=_wire_send,
            send_streaming=_wire_send,
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
            unified_msg_origin="onebot_qq:FriendMessage:123456",
            platform_meta=SimpleNamespace(name="aiocqhttp"),
        )

        async def _authorize(_prepared):
            return Outcome.success(True)

        cr.prepare_core_reply_event(event, prepared, authorize=_authorize)
        cr.activate_core_reply_delivery_guard(event)
        state = extras[cr.CORE_REPLY_CONTEXT_EXTRA]

        part1 = MessageChain(chain=[Plain("第一句")])
        part2 = MessageChain(chain=[Plain("第二句")])

        async def _passthrough_wire(_ev, part):
            return part

        with (
            patch.object(crmd, "native_reply_messages", return_value=[part1, part2]),
            patch.object(crmd, "native_wire_message", side_effect=_passthrough_wire),
            patch.object(cr, "assert_core_reply_connection", return_value=None),
        ):
            await event.send(MessageChain(chain=[Plain("第一句\n第二句")]))

        self.assertEqual(sent_parts, ["第一句", "第二句"])
        self.assertEqual(state["send_unknown"], 1)
        self.assertEqual(state["send_returns"], 1)

    async def test_ambiguous_onebot_result_241_commits_pending_voice_claim_instead_of_releasing(self) -> None:
        from astrbot.core.message.components import Record
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host import core_reply as cr
        from astrbot_host import core_reply_media_delivery as crmd
        from astrbot_host import core_reply_voice as crv

        class _FakeActionFailed(Exception):
            def __init__(self, msg: str):
                super().__init__(msg)
                self.info = {"status": "failed", "retcode": 100, "wording": msg}

        err_241 = _FakeActionFailed("send private voice rejected: result=241 err=")

        async def _wire_send(_msg, *args, **kwargs):
            raise err_241

        prepared = {
            "event_ref": "ev-241-voice",
            "context": SimpleNamespace(scope=SimpleNamespace(kind=ScopeKind.PRIVATE)),
            "channel": "private",
        }
        extras: dict[str, object] = {}
        event = SimpleNamespace(
            send=_wire_send,
            send_streaming=_wire_send,
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
            unified_msg_origin="onebot_qq:FriendMessage:123456",
            platform_meta=SimpleNamespace(name="aiocqhttp"),
        )

        async def _authorize(_prepared):
            return Outcome.success(True)

        cr.prepare_core_reply_event(event, prepared, authorize=_authorize)
        cr.activate_core_reply_delivery_guard(event)

        voice_part = MessageChain(chain=[Record(file="voice.wav")])

        async def _passthrough_wire(_ev, part):
            return part

        with (
            patch.object(crmd, "native_reply_messages", return_value=[voice_part]),
            patch.object(crmd, "native_wire_message", side_effect=_passthrough_wire),
            patch.object(cr, "assert_core_reply_connection", return_value=None),
            patch.object(crv, "commit_pending_voice_claim") as spy_commit,
            patch.object(crv, "release_pending_voice_claim") as spy_release,
        ):
            await event.send(voice_part)

        spy_commit.assert_called_once_with(event)
        spy_release.assert_not_called()


class DecisionPortSupportsImagesTests(unittest.TestCase):
    def test_astrbot_mode_resolves_decision_provider_via_provider_manager_and_config_id(self) -> None:
        from companion_v2.decision.port import LayaDecisionPort

        gemini_prov = SimpleNamespace(provider_config={"id": "dec-gd2", "type": "gemini_decision"})
        text_only_prov = SimpleNamespace(provider_config={"id": "dec-4b", "type": "local_onnx_4b"})
        pm = SimpleNamespace(
            curr_decision_provider_inst=text_only_prov,
            decision_provider_insts=[text_only_prov, gemini_prov],
        )
        astrbot_ctx = SimpleNamespace(provider_manager=pm)

        # Explicitly selecting dec-gd2 via provider_manager resolves Gemini Decision -> True.
        svc_gd2 = SimpleNamespace(
            astrbot_context=astrbot_ctx,
            status=lambda: {"mode": "astrbot", "astrbot_provider_id": "dec-gd2"},
        )
        self.assertTrue(LayaDecisionPort(svc_gd2)._prefers_native_noul(svc_gd2))

        # Explicitly selecting dec-4b (or default current text-only provider) -> False!
        svc_4b = SimpleNamespace(
            astrbot_context=astrbot_ctx,
            status=lambda: {"mode": "astrbot", "astrbot_provider_id": "dec-4b"},
        )
        self.assertFalse(LayaDecisionPort(svc_4b)._prefers_native_noul(svc_4b))
        svc_default = SimpleNamespace(
            astrbot_context=astrbot_ctx,
            status=lambda: {"mode": "astrbot", "astrbot_provider_id": ""},
        )
        self.assertFalse(LayaDecisionPort(svc_default)._prefers_native_noul(svc_default))

    def test_unmatched_astrbot_provider_id_returns_none_and_reaches_get_all_fallback(self) -> None:
        from companion_v2.decision.port import LayaDecisionPort
        from companion_v2.decision.store import _resolve_astrbot_provider_duck

        gemini_curr = SimpleNamespace(provider_config={"id": "dec-gd2", "type": "gemini_decision"})
        fallback_4b = SimpleNamespace(provider_config={"id": "dec-only-in-all-4b", "type": "local_onnx_4b"})
        fallback_gd = SimpleNamespace(provider_config={"id": "dec-only-in-all-gd", "type": "gemini_decision"})
        pm = SimpleNamespace(
            curr_decision_provider_inst=gemini_curr,
            decision_provider_insts=[gemini_curr],
        )
        astrbot_ctx = SimpleNamespace(
            provider_manager=pm,
            get_all_decision_providers=lambda: [gemini_curr, fallback_4b, fallback_gd],
        )

        # 1. Explicit unmatched/deleted ID MUST return None (never silently fall back to curr gemini_decision!).
        self.assertIsNone(_resolve_astrbot_provider_duck(astrbot_ctx, "deleted-provider-id"))
        svc_deleted = SimpleNamespace(
            astrbot_context=astrbot_ctx,
            status=lambda: {"mode": "astrbot", "astrbot_provider_id": "deleted-provider-id"},
        )
        self.assertFalse(LayaDecisionPort(svc_deleted)._prefers_native_noul(svc_deleted))

        # 2. Provider present ONLY in get_all_decision_providers() resolves via port.py fallback cleanly!
        svc_only_4b = SimpleNamespace(
            astrbot_context=astrbot_ctx,
            status=lambda: {"mode": "astrbot", "astrbot_provider_id": "dec-only-in-all-4b"},
        )
        self.assertFalse(LayaDecisionPort(svc_only_4b)._prefers_native_noul(svc_only_4b))

        svc_only_gd = SimpleNamespace(
            astrbot_context=astrbot_ctx,
            status=lambda: {"mode": "astrbot", "astrbot_provider_id": "dec-only-in-all-gd"},
        )
        self.assertTrue(LayaDecisionPort(svc_only_gd)._prefers_native_noul(svc_only_gd))

        # 3. Empty/None target_id still defaults cleanly to curr_decision_provider_inst (candidates[0]).
        self.assertIs(_resolve_astrbot_provider_duck(astrbot_ctx, None), gemini_curr)
        self.assertIs(_resolve_astrbot_provider_duck(astrbot_ctx, ""), gemini_curr)


class TransitiveSourcePrefetchCachedEdgeTests(unittest.TestCase):
    def test_prefetch_traverses_already_cached_edges_to_load_transitive_descendants(self) -> None:
        from companion_v2.sources.dependencies import prefetch_sources_in_batch

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE sources (
                source_id TEXT, lineage_id TEXT, source_revision INTEGER,
                owner TEXT, installation_id TEXT, platform TEXT, scope_kind TEXT,
                native_scope_id TEXT, bot_id TEXT, account_id TEXT, conversation_id TEXT,
                session_id TEXT, issued_at TEXT, expires_at TEXT,
                state TEXT, recipients_json TEXT, content_hash TEXT
            );
            CREATE TABLE source_dependencies (
                dependent_id TEXT, dependent_lineage TEXT, dependent_revision INTEGER,
                input_id TEXT, input_lineage TEXT, input_revision INTEGER
            );
            INSERT INTO sources VALUES ('sA','lin',1,'own','i','p','private','s','b','a','c','s','2026-01-01T00:00:00Z',NULL,'active','[]','hA');
            INSERT INTO sources VALUES ('sB','lin',1,'own','i','p','private','s','b','a','c','s','2026-01-01T00:00:00Z',NULL,'active','[]','hB');
            INSERT INTO sources VALUES ('sC','lin',1,'own','i','p','private','s','b','a','c','s','2026-01-01T00:00:00Z',NULL,'active','[]','hC');
            INSERT INTO source_dependencies VALUES ('sA','lin',1,'sB','lin',1);
            INSERT INTO source_dependencies VALUES ('sB','lin',1,'sC','lin',1);
            """
        )
        runtime = object()
        # Simulate sA's outgoing edge already cached in batch.edges from an earlier call,
        # while sB and sC have NOT yet been prefetched into batch.rows / batch.edges.
        batch = SimpleNamespace(
            active=True,
            runtime=runtime,
            connection=conn,
            rows={},
            edges={("sA", "lin", 1): [("sB", "lin", 1)]},
            extras={},
        )
        ref_a = SimpleNamespace(source_id="sA", version=VersionRef("lin", 1))
        prefetch_sources_in_batch(runtime, batch, [ref_a])

        self.assertIn(("sA", "lin", 1), batch.rows)
        self.assertIn(("sB", "lin", 1), batch.rows)
        self.assertIn(("sC", "lin", 1), batch.rows)
        self.assertEqual(batch.edges[("sB", "lin", 1)], [("sC", "lin", 1)])
        self.assertEqual(batch.edges[("sC", "lin", 1)], [])
        conn.close()


if __name__ == "__main__":
    unittest.main()
