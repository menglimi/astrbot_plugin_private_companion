"""Resilience tests for QZone auto-credential probing, watch grace/debounce, and notice dedup."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.qzone.credential import CredentialWatch, RETRY_STEPS_SECONDS
from companion_v2.qzone.protocol import COOKIE_ACTIONS, COOKIE_DOMAINS
from astrbot_host.private_notice import send_private_notice, send_text_notice
from astrbot_host.qzone_api import QzoneWebAPI
from astrbot_host.qzone_client import (
    BACKGROUND_ACTION_TIMEOUT_SECONDS,
    BACKGROUND_PROBE_BUDGET_SECONDS,
    QzoneHttpClient,
    bot_ws_ready,
)
from astrbot_host.qzone_credential_watch import (
    ALERT_AFTER_FAILURES,
    FIRST_RETRY_SECONDS,
    IDLE_SECONDS,
    QzoneCredentialWatch,
    STARTUP_GRACE_SECONDS,
    SUCCESS_CHECK_SECONDS,
)
from astrbot_host.recalls import NativeNoticeRoute


VALID_COOKIE = "uin=o100001; skey=SK_SYNTH; p_skey=PSK_SYNTH; qzonetoken=TOK_SYNTH"


class _FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now


class _FakeActionFailed(RuntimeError):
    """Mimics aiocqhttp.exceptions.ActionFailed without depending on live sockets."""

    def __init__(self, result: dict):
        self.result = dict(result)
        super().__init__(repr(self))

    def __repr__(self) -> str:
        fields = ", ".join(f"{k}={v!r}" for k, v in self.result.items())
        return f"<ActionFailed {fields}>"


_FakeActionFailed.__name__ = "ActionFailed"


class _RecordingBot:
    """Tracks every action call and its parameters; supports optional WS map and delays."""

    def __init__(
        self,
        *,
        responses=None,
        ws_clients=None,
        hang_domains=(),
        strict_no_self_id: bool = False,
    ):
        self.calls: list[tuple[str, dict]] = []
        self._responses = dict(responses or {})
        self._hang_domains = set(hang_domains)
        self._strict_no_self_id = strict_no_self_id
        if ws_clients is not None:
            self._wsr_api_clients = dict(ws_clients)

    async def call_action(self, action: str, **params):
        if self._strict_no_self_id and "self_id" in params:
            raise TypeError("unexpected keyword argument 'self_id'")
        self.calls.append((action, dict(params)))
        domain = params.get("domain")
        if domain in self._hang_domains or ("*" in self._hang_domains):
            await asyncio.sleep(30.0)
        key = (action, domain)
        if key in self._responses:
            value = self._responses[key]
            if isinstance(value, Exception):
                raise value
            return value
        if action in self._responses:
            value = self._responses[action]
            if isinstance(value, Exception):
                raise value
            return value
        return None


class _Settings:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def read(self, _context, _at):
        return {"enabled": self.enabled}


def _make_watch_controller(transport, *, account_id: str = "100001", admin_id: str = "200002", bot=None):
    scope = ScopeRef(
        "inst-test",
        "aiocqhttp",
        ScopeKind.PRIVATE,
        admin_id,
        bot_id="bot-test",
        account_id=account_id,
        conversation_id=f"private:{admin_id}",
        session_id=f"aiocqhttp:FriendMessage:{admin_id}",
    )
    context = SimpleNamespace(scope=scope, actor=SimpleNamespace(subject=SimpleNamespace(subject_id="core-admin")))
    bridge = SimpleNamespace(client=lambda _scope: bot)
    service = SimpleNamespace(transport=transport)
    application = SimpleNamespace(
        state="running",
        qzone=service,
        qzone_settings=_Settings(True),
        runtime=object(),
    )
    session = SimpleNamespace(
        application=application,
        profile=SimpleNamespace(target=context),
        bridge=bridge,
    )
    controller = SimpleNamespace(session=session, last_session=None, now=lambda: None)
    return controller, context


class QzoneClientProbeResilienceTests(unittest.IsolatedAsyncioTestCase):
    async def test_deduplicates_empty_params_probe_to_once_per_action(self):
        bot = _RecordingBot(ws_clients={"100001": object()})
        client = QzoneHttpClient(bot_provider=lambda: bot)

        with self.assertRaises(TaskError) as caught:
            await client.credential(refresh=True)

        self.assertEqual(caught.exception.code, "qzone_credential_missing")
        for action in COOKIE_ACTIONS:
            action_calls = [params for name, params in bot.calls if name == action]
            domain_calls = [params["domain"] for params in action_calls if "domain" in params]
            empty_calls = [params for params in action_calls if "domain" not in params]
            self.assertEqual(domain_calls, list(COOKIE_DOMAINS))
            self.assertEqual(len(empty_calls), 1, f"{action} should try empty params exactly once")
            # Known self_id from _wsr_api_clients is forwarded on every probe.
            self.assertTrue(all(params.get("self_id") == "100001" for params in action_calls))

        login_calls = [params for name, params in bot.calls if name == "get_login_info"]
        self.assertEqual(len(login_calls), 1)
        self.assertEqual(login_calls[0].get("self_id"), "100001")

    async def test_strict_bot_without_self_id_kwarg_still_succeeds_via_fallback(self):
        bot = _RecordingBot(
            responses={("get_cookies", COOKIE_DOMAINS[0]): {"cookies": VALID_COOKIE}},
            ws_clients={"100001": object()},
            strict_no_self_id=True,
        )
        client = QzoneHttpClient(bot_provider=lambda: bot)
        cred = await client.credential(refresh=True, self_id="100001")
        self.assertEqual(int(cred.uin), 100001)

    async def test_ws_readiness_detects_empty_wsr_api_clients_and_honors_manual_cookie(self):
        bot = _RecordingBot(ws_clients={})
        self.assertFalse(bot_ws_ready(bot))
        client = QzoneHttpClient(bot_provider=lambda: bot)
        self.assertFalse(client.is_transport_ready())

        with self.assertRaises(TaskError) as caught:
            await client.credential(refresh=True)
        self.assertEqual(caught.exception.code, "qzone_credential_missing")
        self.assertEqual(bot.calls, [], "must not probe OneBot while reverse-WS is disconnected")

        bot._wsr_api_clients["100001"] = object()
        self.assertTrue(bot_ws_ready(bot))
        self.assertTrue(client.is_transport_ready(self_id="100001"))
        self.assertFalse(client.is_transport_ready(self_id="999999"))

        # Manual cookie always counts as ready even with no WS connection.
        manual_client = QzoneHttpClient(bot_provider=lambda: _RecordingBot(ws_clients={}), manual_cookie=VALID_COOKIE)
        self.assertTrue(manual_client.is_transport_ready())

    async def test_configured_http_api_remains_available_without_reverse_ws(self):
        bot = _RecordingBot(ws_clients={}, responses={"get_cookies": {"cookies": VALID_COOKIE}})
        bot._api = SimpleNamespace(_http_api=SimpleNamespace(_api_root="https://onebot.example/"))
        client = QzoneHttpClient(bot_provider=lambda: bot)
        self.assertTrue(client.is_transport_ready())
        credential = await client.credential(refresh=True)
        self.assertEqual(credential.uin, 100001)

    async def test_explicit_account_does_not_reuse_another_runtime_credential(self):
        bot = _RecordingBot(
            ws_clients={"100001": object(), "100002": object()},
            responses={"get_cookies": {"cookies": VALID_COOKIE}},
        )
        client = QzoneHttpClient(bot_provider=lambda: bot)
        first = await client.credential(self_id="100001")
        self.assertEqual(first.uin, 100001)
        with self.assertRaises(TaskError) as caught:
            await client.credential(self_id="100002")
        self.assertEqual(caught.exception.code, "qzone_credential_invalid")

    async def test_budget_seconds_kwarg_allows_second_domain_after_first_domain_stalls(self):
        bot = _RecordingBot(
            responses={("get_cookies", COOKIE_DOMAINS[1]): {"cookies": VALID_COOKIE}},
            hang_domains=(COOKIE_DOMAINS[0],),
            ws_clients={"100001": object()},
        )
        client = QzoneHttpClient(bot_provider=lambda: bot)

        # Tight manual-like budget cannot get past domain #0 stall.
        with self.assertRaises(TaskError) as tight:
            await client.credential(refresh=True, budget_seconds=0.12, action_timeout_seconds=0.12)
        self.assertEqual(tight.exception.code, "qzone_credential_timeout")
        self.assertIn("协议端响应超时", str(tight.exception))

        # Generous background budget lets probe #0 time out quickly and probe #1 succeed.
        cred = await client.credential(refresh=True, budget_seconds=1.0, action_timeout_seconds=0.12)
        self.assertEqual(int(cred.uin), 100001)
        self.assertEqual(client.last_credential_state["state"], "ready")

    async def test_transient_timeout_never_wipes_still_valid_cached_credential(self):
        clock = _FakeClock(500.0)
        mode = {"stall": False}
        bot = _RecordingBot(
            responses={("get_cookies", COOKIE_DOMAINS[0]): {"cookies": VALID_COOKIE}},
            ws_clients={"100001": object()},
        )

        class _ToggleBot:
            _wsr_api_clients = {"100001": object()}

            async def call_action(self, action: str, **params):
                if mode["stall"]:
                    await asyncio.sleep(30.0)
                return await bot.call_action(action, **params)

        client = QzoneHttpClient(bot_provider=lambda: _ToggleBot(), credential_ttl_seconds=300, clock=clock)
        first = await client.credential(refresh=True)
        self.assertEqual(int(first.uin), 100001)
        self.assertEqual(client.last_success_monotonic, 500.0)

        # Simulate transient IPC timeout 30s later while cache is still valid.
        clock.advance(30.0)
        mode["stall"] = True
        with self.assertRaises(TaskError) as caught:
            await client.credential(refresh=True, budget_seconds=0.12, action_timeout_seconds=0.1)
        self.assertEqual(caught.exception.code, "qzone_credential_timeout")

        # Cached credential and ready state must still be intact!
        cached = await client.credential(refresh=False)
        self.assertIs(cached, first)
        self.assertEqual(client.last_credential_state["state"], "ready")

        # Non-timeout missing refusal DOES drop the cache.
        mode["stall"] = False
        bot._responses.clear()
        with self.assertRaises(TaskError) as missing:
            await client.credential(refresh=True)
        self.assertEqual(missing.exception.code, "qzone_credential_missing")
        self.assertEqual(client.last_credential_state["state"], "failed")
        with self.assertRaises(TaskError):
            await client.credential(refresh=False)


class QzoneCredentialWatchResilienceTests(unittest.IsolatedAsyncioTestCase):
    async def test_watch_skips_when_ws_disconnected_and_applies_90s_grace_after_ws_connect(self):
        clock = _FakeClock(1000.0)
        bot = _RecordingBot(ws_clients={})
        client = QzoneHttpClient(bot_provider=lambda: bot, clock=clock)
        controller, _ctx = _make_watch_controller(client, bot=bot)
        notices: list[str] = []

        async def fake_send(_ctrl, _route, *, text, transport=None):
            notices.append(text)
            return {"state": "delivered", "message_id": "m-1"}

        watch = QzoneCredentialWatch(controller, notify_admin=True, clock=clock)
        with patch("astrbot_host.qzone_credential_watch.is_core", return_value=True), \
             patch("astrbot_host.qzone_credential_watch.send_text_notice", side_effect=fake_send):
            # 1) WS not connected -> idle, zero probes, zero failures, zero alerts.
            delay = await watch._cycle()
            self.assertEqual(delay, IDLE_SECONDS)
            self.assertEqual(bot.calls, [])
            self.assertEqual(watch.state.failures, 0)
            self.assertEqual(notices, [])

            # 2) WS connects at t=1120 -> enters fresh 90s startup grace window.
            clock.advance(120.0)
            bot._wsr_api_clients["100001"] = object()
            delay = await watch._cycle()
            self.assertLessEqual(delay, FIRST_RETRY_SECONDS)
            self.assertEqual(watch.state.failures, 0, "failure inside 90s WS-connect grace must not count")
            self.assertEqual(notices, [])

            # Still inside 90s grace at t=1120+80 -> still suppressed.
            clock.advance(80.0)
            delay = await watch._cycle()
            self.assertEqual(watch.state.failures, 0)
            self.assertEqual(notices, [])

            # Past 90s grace (t=1120+95) -> failure #1 debounced quietly for 30s!
            clock.advance(15.0)
            delay = await watch._cycle()
            self.assertEqual(delay, FIRST_RETRY_SECONDS)
            self.assertEqual(watch.state.failures, 1)
            self.assertEqual(notices, [], "failure #1 under 2-strike debounce must not spam admin")

            # Failure #2 -> crosses alert_after_failures=2, alerts admin once and uses rung delay (300s).
            clock.advance(30.0)
            delay = await watch._cycle()
            self.assertEqual(delay, float(RETRY_STEPS_SECONDS[1]))
            self.assertEqual(watch.state.failures, 2)
            self.assertEqual(len(notices), 1)
            self.assertIn("连续失败：2 次", notices[0])

    async def test_watch_passes_25s_budget_10s_action_timeout_and_self_id(self):
        clock = _FakeClock(2000.0)
        captured: list[dict] = []

        class _SpyTransport:
            last_credential_state = {"source": "runtime", "state": "ready", "uin_masked": "1****01", "reason": ""}
            last_success_monotonic = 0.0

            def is_transport_ready(self, *, self_id=None):
                return True

            async def credential(self, *, refresh=False, budget_seconds=None, action_timeout_seconds=None, self_id=None):
                captured.append({
                    "refresh": refresh,
                    "budget_seconds": budget_seconds,
                    "action_timeout_seconds": action_timeout_seconds,
                    "self_id": self_id,
                })
                self.last_success_monotonic = clock()
                return object()

        controller, _ctx = _make_watch_controller(_SpyTransport(), account_id="100001")
        watch = QzoneCredentialWatch(controller, notify_admin=False, clock=clock)
        delay = await watch._cycle()
        self.assertEqual(delay, SUCCESS_CHECK_SECONDS)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["refresh"], True)
        self.assertEqual(captured[0]["budget_seconds"], BACKGROUND_PROBE_BUDGET_SECONDS)
        self.assertEqual(captured[0]["action_timeout_seconds"], BACKGROUND_ACTION_TIMEOUT_SECONDS)
        self.assertEqual(captured[0]["self_id"], "100001")

    async def test_single_transient_timeout_recovers_silently_without_any_admin_chat_spam(self):
        clock = _FakeClock(3000.0)
        bot = _RecordingBot(ws_clients={"100001": object()})

        class _FlakyTransport:
            def __init__(self):
                self.fail_once = True
                self.last_success_monotonic = 0.0
                self.last_credential_state = {"source": "runtime", "state": "failed",
                                              "uin_masked": "1****01", "reason": "协议端响应超时，稍后重试"}

            def _connection(self):
                return bot

            def is_transport_ready(self, *, self_id=None):
                return True

            async def credential(self, *, refresh=False, budget_seconds=None, action_timeout_seconds=None, self_id=None):
                if self.fail_once:
                    self.fail_once = False
                    raise TaskError("qzone_credential_timeout", "协议端响应超时，稍后重试")
                self.last_success_monotonic = clock()
                return object()

        transport = _FlakyTransport()
        controller, _ctx = _make_watch_controller(transport, bot=bot)
        notices: list[str] = []

        async def fake_send(_ctrl, _route, *, text, transport=None):
            notices.append(text)
            return {"state": "delivered", "message_id": "m-1"}

        watch = QzoneCredentialWatch(controller, notify_admin=True, clock=clock, startup_grace_seconds=0.0)
        with patch("astrbot_host.qzone_credential_watch.is_core", return_value=True), \
             patch("astrbot_host.qzone_credential_watch.send_text_notice", side_effect=fake_send):
            first = await watch._cycle()
            self.assertEqual(first, FIRST_RETRY_SECONDS)
            self.assertEqual(watch.state.failures, 1)
            self.assertEqual(notices, [])

            clock.advance(FIRST_RETRY_SECONDS)
            second = await watch._cycle()
            self.assertEqual(second, SUCCESS_CHECK_SECONDS)
            self.assertEqual(watch.state, CredentialWatch())
            self.assertEqual(notices, [], "must not send spurious recovered notice when disconnect was never alerted")

    async def test_manual_refresh_syncs_watch_silently_preventing_spurious_recovered_alert(self):
        clock = _FakeClock(4000.0)
        bot = _RecordingBot(ws_clients={"100001": object()})

        class _ToggleTransport:
            def __init__(self):
                self.should_fail = True
                self.last_success_monotonic = 0.0
                self.last_credential_state = {"source": "runtime", "state": "failed",
                                              "uin_masked": "1****01", "reason": "协议端响应超时，稍后重试"}

            def _connection(self):
                return bot

            def is_transport_ready(self, *, self_id=None):
                return True

            async def credential(self, *, refresh=False, budget_seconds=None, action_timeout_seconds=None, self_id=None):
                if self.should_fail:
                    raise TaskError("qzone_credential_timeout", "协议端响应超时，稍后重试")
                self.last_success_monotonic = clock()
                self.last_credential_state = {"source": "runtime", "state": "ready",
                                              "uin_masked": "1****01", "reason": ""}
                return object()

        transport = _ToggleTransport()
        controller, _ctx = _make_watch_controller(transport, bot=bot)
        notices: list[str] = []

        async def fake_send(_ctrl, _route, *, text, transport=None):
            notices.append(text)
            return {"state": "delivered", "message_id": "m-1"}

        watch = QzoneCredentialWatch(controller, notify_admin=True, clock=clock, startup_grace_seconds=0.0)
        with patch("astrbot_host.qzone_credential_watch.is_core", return_value=True), \
             patch("astrbot_host.qzone_credential_watch.send_text_notice", side_effect=fake_send):
            # Trigger 2 consecutive failures -> 1 disconnect alert sent.
            await watch._cycle()
            clock.advance(30.0)
            await watch._cycle()
            self.assertEqual(watch.state.failures, 2)
            self.assertEqual(len(notices), 1)
            self.assertIn("协议端响应超时，稍后重试", notices[0])

            # Manual refresh succeeds through wrapped controller view (QzoneWebAPI helper).
            clock.advance(15.0)
            transport.should_fail = False
            await transport.credential(refresh=True)
            wrapped_view = SimpleNamespace(controller=controller)
            QzoneWebAPI(wrapped_view)._sync_credential_watch(transport)
            self.assertEqual(watch.state, CredentialWatch())

            # Minutes later, background watch wakes up and probes cleanly -> NO spurious "已恢复"!
            clock.advance(310.0)
            delay = await watch._cycle()
            self.assertEqual(delay, SUCCESS_CHECK_SECONDS)
            self.assertEqual(len(notices), 1)

            # Also verify fallback sync via transport.last_success_monotonic alone (without direct hook).
            transport.should_fail = True
            await watch._cycle()
            clock.advance(30.0)
            await watch._cycle()
            self.assertEqual(watch.state.failures, 2)
            self.assertEqual(len(notices), 2)

            clock.advance(20.0)
            transport.should_fail = False
            await transport.credential(refresh=True)  # updates last_success_monotonic without calling hook
            clock.advance(40.0)
            delay = await watch._cycle()
            self.assertEqual(watch.state, CredentialWatch())
            self.assertAlmostEqual(delay, SUCCESS_CHECK_SECONDS - 40.0, delta=1.0)
            self.assertEqual(len(notices), 2, "external refresh sync must stay silent without spurious recovery alert")

    async def test_private_notice_logs_error_type_and_watch_advances_notified_step_on_timeout_action_failed(self):
        route = NativeNoticeRoute(
            platform_id="aiocqhttp",
            bot_id="bot-test",
            login="100001",
            kind=ScopeKind.PRIVATE,
            sender="200002",
            peer="200002",
            session_id="aiocqhttp:FriendMessage:200002",
            client=None,
        )

        class _TimeoutApi:
            async def call_action(self, action, **kwargs):
                raise _FakeActionFailed({"status": "failed", "retcode": 1200, "message": "send_private_msg timeout"})

        class _RefusedApi:
            async def call_action(self, action, **kwargs):
                raise _FakeActionFailed({"status": "failed", "retcode": 100, "message": "not friend"})

        with self.assertLogs("astrbot_host.private_notice", level="WARNING") as timeout_logs:
            receipt = await send_text_notice(None, route, text="hello", transport=_TimeoutApi())
        self.assertEqual(receipt["state"], "failed")
        self.assertEqual(receipt["reason"], "platform_call_failed")
        self.assertEqual(receipt["error_type"], "ActionFailed")
        self.assertTrue(receipt["delivery_unknown"])
        self.assertTrue(any("error_type=ActionFailed" in line for line in timeout_logs.output))
        self.assertFalse(any("hello" in line for line in timeout_logs.output))

        with self.assertLogs("astrbot_host.private_notice", level="WARNING") as refused_logs:
            refused = await send_private_notice(None, None, text="secret", route=route, transport=_RefusedApi())
        self.assertEqual(refused["error_type"], "ActionFailed")
        self.assertFalse(refused["delivery_unknown"])
        self.assertTrue(any("error_type=ActionFailed" in line for line in refused_logs.output))

        # Verify QzoneCredentialWatch advances notified_step on timeout-class ActionFailed
        # so the same failure rung (e.g. at the 24h cap) does not fire duplicate alerts.
        clock = _FakeClock(5000.0)
        bot = _RecordingBot(ws_clients={"100001": object()})

        class _AlwaysMissing:
            last_credential_state = {"source": "runtime", "state": "failed", "uin_masked": "1****01", "reason": ""}

            def _connection(self):
                return bot

            def is_transport_ready(self, *, self_id=None):
                return True

            async def credential(self, *, refresh=False, budget_seconds=None, action_timeout_seconds=None, self_id=None):
                raise TaskError("qzone_credential_missing", "no session")

        controller, _ctx = _make_watch_controller(_AlwaysMissing(), bot=bot)
        watch = QzoneCredentialWatch(controller, notify_admin=True, clock=clock, startup_grace_seconds=0.0)
        # Put watch at cap rung - 1 so consecutive failures land on the final rung (index 10).
        watch._active_service = controller.session.application.qzone
        watch._watch = CredentialWatch(failures=len(RETRY_STEPS_SECONDS) - 1, notified_step=len(RETRY_STEPS_SECONDS) - 2)
        send_calls = 0

        async def fake_timeout_send(_ctrl, _route, *, text, transport=None):
            nonlocal send_calls
            send_calls += 1
            return {
                "state": "failed",
                "reason": "platform_call_failed",
                "error_type": "ActionFailed",
                "delivery_unknown": True,
            }

        with patch("astrbot_host.qzone_credential_watch.is_core", return_value=True), \
             patch("astrbot_host.qzone_credential_watch.send_text_notice", side_effect=fake_timeout_send):
            await watch._cycle()  # failure #11 -> rung 10 -> timeout-class ActionFailed -> do NOT mark noticed
            self.assertEqual(send_calls, 1)
            self.assertEqual(watch.state.notified_step, len(RETRY_STEPS_SECONDS) - 2)

            await watch._cycle()  # failure #12 -> still rung 10 -> MUST NOT duplicate alert on same rung!
            self.assertEqual(send_calls, 1)

        # Conversely, a non-timeout error does NOT advance notified_step.
        watch._watch = CredentialWatch(failures=len(RETRY_STEPS_SECONDS) - 1, notified_step=len(RETRY_STEPS_SECONDS) - 2)
        send_calls = 0

        async def fake_refused_send(_ctrl, _route, *, text, transport=None):
            nonlocal send_calls
            send_calls += 1
            return {
                "state": "failed",
                "reason": "platform_call_failed",
                "error_type": "ActionFailed",
                "delivery_unknown": False,
            }

        with patch("astrbot_host.qzone_credential_watch.is_core", return_value=True), \
             patch("astrbot_host.qzone_credential_watch.send_text_notice", side_effect=fake_refused_send):
            await watch._cycle()
            self.assertEqual(send_calls, 1)
            self.assertEqual(watch.state.notified_step, len(RETRY_STEPS_SECONDS) - 2)


if __name__ == "__main__":
    unittest.main()
