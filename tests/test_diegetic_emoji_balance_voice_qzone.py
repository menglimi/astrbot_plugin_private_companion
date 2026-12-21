# -*- coding: utf-8 -*-
"""回归测试：QQ 贴表情 per-sender 索引与去内部术语、低余额客观通知、TTS 链解析与错误保留、QZone 未送达防误报恢复。"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import inspect
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from astrbot_host import multi_controller as multi_controller_mod
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_voice import iter_synthesized_chunks_ordered, _render_chunk
from astrbot_host.qq_emoji_react import (
    GroupEmojiRateLimiter,
    QQEmojiReactTool,
    RECENT_GROUP_EXPOSED_MAX,
    RECENT_GROUP_HISTORY_MAX,
    RECENT_GROUP_PER_SENDER_MAX,
    RecentGroupMessageRegistry,
    TOOL_DESCRIPTION,
    TOOL_INSTRUCTION,
    TOOL_PARAMETERS,
)
from astrbot_host.quota_service import close_quota_watch_services, get_quota_watch_service
from astrbot_host.qzone_credential_watch import QzoneCredentialWatch
from astrbot_host.service_balance import MultiStationBalancePort, ServiceBalancePort, configured_balance_port
from astrbot_host.voice import NativeVoiceReply, _configured_tts_provider
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.model_gateway.quota import QuotaSnapshot, QuotaStationStore
from companion_v2.proactive import balance_events
from companion_v2.proactive.balance_events import (
    BalanceObservation,
    DEFAULT_ALLOWANCE_METAPHOR,
    SOURCE_OWNER,
    balance_level,
)
from companion_v2.role_work.soul_profile import PersonaSoulProfile
from tests.contact_schedule_support import ContactScheduleFixture


class _FakeBot:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def call_action(self, action: str, **params):
        self.calls.append((action, params))
        return {"status": "ok", "retcode": 0}


def _make_group_event(bot, *, message_id: int = -5000, group_id: str = "88001", sender_id: str = "1001", sender_name: str = "小月"):
    extras = {
        CORE_REPLY_CONTEXT_EXTRA: {
            "prepared": {
                "channel": "group",
                "event_id": str(message_id),
                "native_input": NS(quotes=()),
                "group_tool_profile": "full",
            },
            "authorize": AsyncMock(return_value=Outcome.success(True)),
            "_require_authorization_result": lambda outcome: outcome.unwrap(),
        }
    }
    return NS(
        bot=bot,
        message_str="给 Kira 贴个表情",
        unified_msg_origin=f"onebot_qq:GroupMessage:{group_id}",
        message_obj=NS(
            message_id=str(message_id),
            group_id=group_id,
            type="GroupMessage",
            sender=NS(user_id=sender_id, nickname=sender_name, card=""),
            raw_message={
                "message_id": message_id,
                "message_type": "group",
                "group_id": int(group_id),
                "self_id": 90001,
            },
        ),
        get_platform_name=lambda: "aiocqhttp",
        get_group_id=lambda: group_id,
        is_private_chat=lambda: False,
        is_stopped=lambda: False,
        get_extra=lambda k=None, d=None: extras if k is None else extras.get(k, d),
        set_extra=lambda k, v: extras.__setitem__(k, v),
    )


class QQEmojiDiegeticAndPerSenderTests(unittest.IsolatedAsyncioTestCase):
    async def test_expanded_history_per_sender_index_and_target_user_id_resolution(self):
        self.assertEqual(RECENT_GROUP_HISTORY_MAX, 96)
        self.assertEqual(RECENT_GROUP_EXPOSED_MAX, 24)
        self.assertEqual(RECENT_GROUP_PER_SENDER_MAX, 3)
        self.assertIn("target_user_id", TOOL_PARAMETERS["properties"])
        self.assertIn("target_user_id", TOOL_PARAMETERS["properties"]["reactions"]["items"]["properties"])

        # Prompt & schema must never expose internal whitelist/system terminology.
        for text in (
            TOOL_DESCRIPTION,
            TOOL_INSTRUCTION,
            TOOL_PARAMETERS["properties"]["message_id"]["description"],
        ):
            self.assertNotIn("安全白名单", text)
            self.assertNotIn("白名单", text)
            self.assertNotIn("系统提示", text)

        registry = RecentGroupMessageRegistry()
        group_key = "group:onebot:90001:88001"
        # Kira speaks early (4 messages; per-sender index keeps latest 3).
        for idx, mid in enumerate((-1001, -1002, -1003, -1004), start=1):
            registry.record(
                group_key,
                message_id=mid,
                sender_id="777888",
                sender_name="Kira",
                snippet=f"kira-{idx}",
            )
        # 110 other group messages flood past the 96-message ring buffer!
        for i in range(110):
            registry.record(
                group_key,
                message_id=-(2000 + i),
                sender_id=f"3000{i % 20}",
                sender_name=f"群友{i % 20}",
                snippet=f"刷屏-{i}",
            )

        # Ring buffer evicted Kira's messages, yet per-sender index keeps Kira's last 3!
        kira_msgs = registry.recent_for_sender(group_key, "777888")
        self.assertEqual([m.message_id for m in kira_msgs], [-1004, -1003, -1002])

        bot = _FakeBot()
        event = _make_group_event(bot, message_id=-5000, group_id="88001")
        tool = QQEmojiReactTool(
            event,
            config={"qq_emoji_react": {"pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=registry,
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=AsyncMock(),
        )
        ctx = NS(context=NS(event=event))

        # Resolving by target_user_id locates Kira's latest bubble (-1004) automatically.
        res = json.loads(await tool.call(ctx, target_user_id="777888", emoji="爱心"))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["message_id"], -1004)
        self.assertEqual(bot.calls[-1][1]["message_id"], -1004)

        # Reactions batch also supports per-item target_user_id!
        res_batch = json.loads(
            await tool.call(
                ctx,
                reactions=[
                    {"target_user_id": "777888", "emoji": "赞"},
                    {"message_id": "-5000", "emoji": "✨"},
                ],
            )
        )
        self.assertTrue(res_batch["ok"], res_batch)
        self.assertEqual(res_batch["counts"]["applied"], 2)
        self.assertEqual([p["message_id"] for _, p in bot.calls[-2:]], [-1004, -5000])

        # Evicting Kira's latest message falls back to Kira's previous indexed message (-1003).
        self.assertEqual(registry.evict_message(-1004), 1)
        res_prev = json.loads(await tool.call(ctx, target_user_id="777888", emoji="比心"))
        self.assertTrue(res_prev["ok"], res_prev)
        self.assertEqual(res_prev["message_id"], -1003)

        # Unknown user & forged message_id both return natural diegetic-safe Chinese (zero internal jargon).
        missing_user = json.loads(await tool.call(ctx, target_user_id="999999", emoji="赞"))
        self.assertFalse(missing_user["ok"])
        self.assertEqual(missing_user["code"], "target_user_message_not_found")
        self.assertNotIn("白名单", missing_user["error"])
        self.assertNotIn("系统提示", missing_user["error"])

        forged_single = json.loads(await tool.call(ctx, message_id="-999888", emoji="赞"))
        self.assertFalse(forged_single["ok"])
        self.assertEqual(forged_single["code"], "message_out_of_scope")
        self.assertNotIn("白名单", forged_single["error"])
        self.assertNotIn("系统提示", forged_single["error"])

        forged_batch = json.loads(await tool.call(ctx, reactions=[{"message_id": "-999888", "emoji": "赞"}]))
        self.assertFalse(forged_batch["ok"])
        self.assertNotIn("白名单", forged_batch["results"][0]["error"])
        self.assertNotIn("系统提示", forged_batch["results"][0]["error"])


class BalanceOperationalDecouplingTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_default_low_balance_is_factual_operational_notice_with_station_and_no_forced_ooc(self):
        class _StationPort:
            provider_label = "Syuan 主站"

            def __init__(self, clock):
                self.clock = clock

            async def fetch(self):
                return BalanceObservation(
                    Decimal("3.50"),
                    Decimal("100"),
                    self.clock.now(),
                    unit="CNY",
                    plan_name="Syuan 主站",
                )

        host, batch = await self.scheduled(balance_port=_StationPort(self.clock))
        app = host.application
        self.settings(
            app,
            {
                "balance_awareness_enabled": True,
                "balance_include_amount_in_message": True,
                "chat.enabled": False,
            },
        ).unwrap()
        # Even with a default heuristic PersonaSoulProfile carrying allowance_metaphor="零花钱",
        # operational mode stays active unless user explicitly configured a manual metaphor!
        app.proactive.soul_profile_for = lambda _ctx: PersonaSoulProfile(
            role_id="kazusa",
            allowance_metaphor=DEFAULT_ALLOWANCE_METAPHOR,
            source="heuristic",
            manual_override_lock=False,
        )
        self.advance(app, 60)
        await self.automatic_delivery(app)
        material = next(
            item for item in self.contact_calls()[0].original.context.materials
            if item.owner == SOURCE_OWNER
        )
        body = json.loads(material.payload)
        self.assertEqual(body["notice_mode"], "operational")
        self.assertEqual(body["station"], "Syuan 主站")
        self.assertEqual(body["amount"], "3.50")
        self.assertEqual(body["currency"], "CNY")
        self.assertNotIn("metaphor", body)
        self.assertIn("Syuan 主站", body["meaning"])
        self.assertIn("3.50 CNY", body["meaning"])
        self.assertIn("客观服务余额提醒", body["meaning"])

        # Explicit manual custom metaphor is still honored cleanly.
        app.proactive.soul_profile_for = lambda _ctx: PersonaSoulProfile(
            role_id="kazusa",
            allowance_metaphor="饭卡",
            source="manual",
            manual_override_lock=True,
        )
        self.assertEqual(app.contact_schedule.balance_events._metaphor(None), "饭卡")
        self.assertIn("饭卡", balance_events.allowance_meaning("饭卡", station_label="Syuan 主站"))


class MultiStationBalancePortRootAndFiatTests(unittest.IsolatedAsyncioTestCase):
    def test_multi_controller_passes_runtime_data_root_to_configured_balance_port(self):
        src = inspect.getsource(multi_controller_mod.AstrBotMultiController._assemble)
        self.assertIn("configured_balance_port(", src)
        self.assertIn('runtime_root=getattr(self.runtime, "data_root", None) or self.data_root', src)

    async def test_configured_balance_port_falls_back_to_controller_runtime_root_before_legacy(self):
        legacy_cfg = {
            "service_balance": {
                "url": "https://legacy.example/api/user/self",
                "api_key": "nap_legacy_key",
                "value_divisor": "500000",
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "companion-7"
            runtime_root = data_root / "installations" / "main" / "runtime"
            data_root.mkdir(parents=True)
            runtime_root.mkdir(parents=True)

            # Without stations.json anywhere, legacy ServiceBalancePort is still returned.
            ctrl = NS(
                config=legacy_cfg,
                context=NS(),
                data_root=data_root,
                runtime=NS(data_root=runtime_root),
                now=lambda: datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc),
            )
            legacy_port = configured_balance_port(
                legacy_cfg,
                context=ctrl.context,
                runtime_root=data_root,
                controller=ctrl,
            )
            self.assertIsInstance(legacy_port, ServiceBalancePort)

            # Once stations.json exists under runtime_root, passing outer data_root must
            # still resolve MultiStationBalancePort at runtime_root (never legacy fallback).
            store = QuotaStationStore(runtime_root)
            _, _, tok = store.read()
            _, _, _, tok = store.upsert_station(
                tok,
                {
                    "id": "sta1n",
                    "name": "sta1n",
                    "adapter_id": "newapi",
                    "base_url": "https://sta1n.example",
                    "auth_token": "tok-sta1n",
                    "display_unit_mode": "cny",
                    "participate_in_awareness": True,
                },
            )
            store.update_awareness(tok, {"mode": "primary", "primary_station_id": "sta1n"})

            port = configured_balance_port(
                legacy_cfg,
                context=ctrl.context,
                runtime_root=data_root,
                controller=ctrl,
            )
            self.assertIsInstance(port, MultiStationBalancePort)
            self.assertEqual(port.runtime_root, runtime_root.resolve())
            await close_quota_watch_services(ctrl)

    async def test_credit_station_with_cny_display_mode_evaluates_against_fiat_remaining(self):
        now_dt = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)
        prefs = {
            "balance_low_threshold": Decimal("20"),
            "balance_critical_threshold": Decimal("5"),
            "balance_low_percent_threshold": Decimal("15"),
            "balance_critical_percent_threshold": Decimal("5"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root = Path(tmp)
            ctrl = NS(
                config={},
                context=NS(),
                data_root=runtime_root,
                runtime=NS(data_root=runtime_root),
                now=lambda: now_dt,
            )
            svc = get_quota_watch_service(ctrl, runtime_root)
            _, _, tok = svc.store.read()
            _, _, _, tok = svc.store.upsert_station(
                tok,
                {
                    "id": "sta1n",
                    "name": "sta1n",
                    "adapter_id": "newapi",
                    "base_url": "https://sta1n.example",
                    "auth_token": "tok-sta1n",
                    "display_unit_mode": "cny",
                    "participate_in_awareness": True,
                },
            )
            _, _, tok = svc.store.update_awareness(tok, {"mode": "primary", "primary_station_id": "sta1n"})

            # Healthy case: 502.83446 credits == 50.283446 CNY (> 20 CNY threshold -> normal).
            svc.snapshot_cache.put_many(
                [
                    QuotaSnapshot(
                        station_id="sta1n",
                        ok=True,
                        remaining=502.83446,
                        used=7615.0469,
                        total=None,
                        quota_model="wallet",
                        display_type="CREDIT",
                        symbol="🍪",
                        custom_exchange_rate=10.0,
                        inferred_fiat_currency="CNY",
                        fiat_remaining=50.283446,
                        fiat_used=761.50469,
                        checked_at=now_dt.isoformat(),
                    )
                ],
                updated_at=now_dt.isoformat(),
            )
            port = MultiStationBalancePort(runtime_root, ctrl, now=lambda: now_dt)
            obs_healthy, _ = port.read_cached(schedule_refresh=False)
            self.assertEqual(obs_healthy.unit, "CNY")
            self.assertEqual(obs_healthy.balance, Decimal("50.283446"))
            self.assertEqual(obs_healthy.used, Decimal("761.50469"))
            self.assertIsNone(balance_level(obs_healthy, prefs))

            # Low case: 150 credits == 15.0 CNY (<= 20 CNY threshold -> "low", not missed as 150 > 20!).
            svc.snapshot_cache.put_many(
                [
                    QuotaSnapshot(
                        station_id="sta1n",
                        ok=True,
                        remaining=150.0,
                        used=8000.0,
                        total=None,
                        quota_model="wallet",
                        display_type="CREDIT",
                        symbol="🍪",
                        custom_exchange_rate=10.0,
                        inferred_fiat_currency="CNY",
                        fiat_remaining=15.0,
                        fiat_used=800.0,
                        checked_at=now_dt.isoformat(),
                    )
                ],
                updated_at=now_dt.isoformat(),
            )
            obs_low, _ = port.read_cached(schedule_refresh=False)
            self.assertEqual(obs_low.unit, "CNY")
            self.assertEqual(obs_low.balance, Decimal("15.0"))
            self.assertEqual(balance_level(obs_low, prefs), "low")

            # any_low mode also emits fiat CNY for display_unit_mode="cny".
            _, _, tok = svc.store.update_awareness(tok, {"mode": "any_low"})
            obs_any_low, _ = port.read_cached(schedule_refresh=False)
            self.assertEqual(obs_any_low.unit, "CNY")
            self.assertEqual(obs_any_low.balance, Decimal("15.0"))
            self.assertEqual(balance_level(obs_any_low, prefs), "low")

            # Native display mode preserves raw CREDIT balance unchanged.
            _, _, _, tok = svc.store.upsert_station(
                tok,
                {
                    "id": "sta1n",
                    "name": "sta1n",
                    "adapter_id": "newapi",
                    "base_url": "https://sta1n.example",
                    "auth_token": "tok-sta1n",
                    "display_unit_mode": "native",
                    "participate_in_awareness": True,
                },
            )
            _, _, tok = svc.store.update_awareness(tok, {"mode": "primary", "primary_station_id": "sta1n"})
            obs_native, _ = port.read_cached(schedule_refresh=False)
            self.assertEqual(obs_native.unit, "CREDIT")
            self.assertEqual(obs_native.balance, Decimal("150.0"))
            await close_quota_watch_services(ctrl)


class VoiceChainAndErrorPreservationTests(unittest.IsolatedAsyncioTestCase):
    def test_error_reason_redacts_quoted_provider_fields_before_truncation(self):
        from astrbot_host.core_reply_voice import _format_tts_error_reason

        for detail in ('{"token": "demo value"}', "{'auth': 'demo value'}", '{"nested":{"api_key":"demo"}}'):
            error = ValueError(detail)
            self.assertNotIn("demo", _format_tts_error_reason(error))
            error._tts_failure_report = {"http_status": 402, "detail": detail}
            summary = _format_tts_error_reason(error)
            self.assertIn("HTTP 402", summary)
            self.assertNotIn("demo", summary)

    def test_configured_tts_provider_splits_comma_chain_without_core_warn(self):
        p_backup = NS(meta=lambda: NS(id="AlmoonDrama3"), provider_config={"id": "AlmoonDrama3"})
        p_third = NS(meta=lambda: NS(id="fishaudio_drama3"), provider_config={"id": "fishaudio_drama3"})
        get_by_id = MagicMock(side_effect=AssertionError("must never call get_provider_by_id on comma chain"))
        ctx = NS(
            get_all_tts_providers=lambda: [p_backup, p_third],
            get_provider_by_id=get_by_id,
        )
        matched = _configured_tts_provider(ctx, "SyuanDrama3,AlmoonDrama3,fishaudio_drama3")
        self.assertIs(matched, p_backup)
        get_by_id.assert_not_called()

    async def test_core_reply_voice_preserves_http_402_and_connect_timeout_reason(self):
        class _Http402Error(RuntimeError):
            status_code = 402

        p1 = NS(
            meta=lambda: NS(id="SyuanDrama3"),
            provider_config={"id": "SyuanDrama3", "type": "fishaudio_tts_api", "model": "drama-3"},
            provider_settings={"timeout": 30},
        )
        ctx = NS(get_all_tts_providers=lambda: [p1], get_using_tts_provider=lambda _u=None: p1)
        scope = ScopeRef("inst", "aiocqhttp", ScopeKind.PRIVATE, "u1", "b1", "a1", "c1", "s1")
        task_ctx = NS(scope=scope)
        policy = VoiceReplyPolicy(trigger_mode="always", zh_provider_id="SyuanDrama3")
        voice_reply = NativeVoiceReply(ctx)

        async def _raise_402(*_args, **_kwargs):
            raise _Http402Error("payment required balance exhausted")

        with patch.object(NativeVoiceReply, "_synthesize", new_callable=AsyncMock, side_effect=_raise_402):
            with self.assertRaises(ValueError) as caught:
                await _render_chunk(
                    NS(get_extra=lambda *_a, **_kw: None),
                    task_ctx,
                    "测试一句语音",
                    policy,
                    kind="private",
                    singing=False,
                    renderer=voice_reply.render,
                    segment_index=0,
                    segment_count=1,
                    whole=True,
                )
        self.assertIn("HTTP 402", str(caught.exception))
        self.assertIn("SyuanDrama3", str(caught.exception))

        # iter_synthesized_chunks_ordered logs and records detailed upstream reasons (not bare tts_audio_empty).
        class _ConnectTimeout(TimeoutError):
            pass

        async def _timeout_renderer(_ctx, _chunk, **_kwargs):
            raise _ConnectTimeout("connect timed out to tts upstream")

        report: dict = {}
        with self.assertLogs("astrbot", level="WARNING") as logs:
            chunks = [
                item
                async for item in iter_synthesized_chunks_ordered(
                    NS(get_extra=lambda *_a, **_kw: None),
                    task_ctx,
                    ["第一句", "第二句"],
                    policy,
                    kind="private",
                    singing=False,
                    renderer=_timeout_renderer,
                    segment_index=0,
                    segment_count=1,
                    whole=True,
                    report=report,
                )
            ]
        self.assertEqual(chunks, [])
        self.assertEqual(report["failed"], 2)
        self.assertTrue(any("_ConnectTimeout" in d and "connect timed out" in d for d in report["error_details"]))
        self.assertTrue(any("reason=" in line and "connect timed out" in line for line in logs.output))


class QzoneUnknownDeliveryNoOrphanRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_delivery_unknown_does_not_mark_noticed_and_recovery_sends_zero_orphan_alert(self):
        now = [1000.0]
        bot = NS(_wsr_api_clients={"100001": object()})

        class _FlakyTransport:
            def __init__(self):
                self.should_fail = True
                self.last_success_monotonic = 0.0
                self.last_credential_state = {
                    "source": "runtime",
                    "state": "failed",
                    "uin_masked": "1****01",
                    "reason": "no session",
                }

            def _connection(self):
                return bot

            def is_transport_ready(self, *, self_id=None):
                return True

            async def credential(self, *, refresh=False, **_kwargs):
                if self.should_fail:
                    raise TaskError("qzone_credential_missing", "no session")
                self.last_success_monotonic = now[0]
                return object()

        scope = ScopeRef(
            "inst-test",
            "aiocqhttp",
            ScopeKind.PRIVATE,
            "200002",
            bot_id="bot-test",
            account_id="100001",
            conversation_id="private:200002",
            session_id="aiocqhttp:FriendMessage:200002",
        )
        context = NS(scope=scope, actor=NS(subject=NS(subject_id="core-admin")))
        transport = _FlakyTransport()
        application = NS(
            state="running",
            qzone=NS(transport=transport),
            qzone_settings=NS(read=lambda _c, _a: {"enabled": True}),
            runtime=object(),
        )
        session = NS(
            application=application,
            profile=NS(target=context),
            bridge=NS(client=lambda _s: bot),
        )
        controller = NS(session=session, last_session=None, now=lambda: datetime.now(timezone.utc))
        watch = QzoneCredentialWatch(
            controller,
            notify_admin=True,
            clock=lambda: now[0],
            startup_grace_seconds=0.0,
        )

        sent_texts: list[str] = []

        async def _fake_send(_ctrl, _route, *, text, transport=None):
            sent_texts.append(text)
            if "未连接" in text:
                return {
                    "state": "failed",
                    "reason": "platform_call_failed",
                    "error_type": "ActionFailed",
                    "delivery_unknown": True,
                }
            return {"state": "delivered", "message_id": "m-recovered"}

        with patch("astrbot_host.qzone_credential_watch.is_core", return_value=True), \
             patch("astrbot_host.qzone_credential_watch.send_text_notice", side_effect=_fake_send):
            await watch._cycle()  # failure #1 (debounced)
            now[0] += 30.0
            await watch._cycle()  # failure #2 -> disconnect notice returns notified=False, delivery_unknown=True
            self.assertEqual(watch.state.failures, 2)
            self.assertEqual(watch.state.notified_step, -1)
            self.assertEqual(len(sent_texts), 1)
            self.assertIn("未连接", sent_texts[0])

            # Credential recovers: must NOT send phantom orphan "QQ 空间凭据已恢复"!
            transport.should_fail = False
            now[0] += 300.0
            await watch._cycle()
            self.assertEqual(watch.state.failures, 0)
            self.assertEqual(len(sent_texts), 1)
            self.assertFalse(any("已恢复" in msg for msg in sent_texts))


if __name__ == "__main__":
    unittest.main()
