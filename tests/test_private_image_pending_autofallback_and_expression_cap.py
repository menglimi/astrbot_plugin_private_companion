"""Regression tests for private pending image auto-fallback and expression cap truncation."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot.core.message.components import Image, Plain
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_image_delivery import (
    _is_private_single_recipient,
    complete_generated_image_delivery,
    observe_generated_image_cache,
    observe_generated_image_publication,
    observe_generated_image_send,
    offer_generated_images,
    offer_generated_images_async,
    record_auto_generated_images,
)
from astrbot_host.core_reply_image_prompt import inject_core_image_prompt
from astrbot_host.core_reply_tools import CoreReplyToolSession
from astrbot_host.functional_commands import parse_functional_command
from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    DEFAULTS as IMAGE_DEFAULTS,
    GROUP as IMAGE_GROUP,
    ImageOutputConfigurationOwner,
    configuration_fields as image_config_fields,
    effective_settings as effective_image_settings,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.execution.models import TaskError
from companion_v2.expression import learning, style_service
from companion_v2.foundation.refs import ScopeKind, SubjectKind, SubjectRef
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _bundle(*, media_request: str = "none") -> TurnIntentBundle:
    return TurnIntentBundle(
        source="laya_bundle",
        scope_kind="private",
        evaluated_heads=("media_request",),
        media_request=media_request,
    )


def _make_context(
    kind: ScopeKind = ScopeKind.PRIVATE,
    *,
    installation_id: str = "inst-1276",
    bot_id: str = "bot-1",
    role_id: str = "role-1",
    actor_id: str = "user-1",
    recipients: tuple | None = None,
):
    actor_subject = SubjectRef(installation_id, SubjectKind.HUMAN, actor_id)
    role_subject = SubjectRef(installation_id, SubjectKind.BOT, role_id)
    return NS(
        scope=NS(
            installation_id=installation_id,
            platform="qq-main",
            kind=kind,
            bot_id=bot_id,
        ),
        role_binding=NS(role=role_subject),
        actor=NS(subject=actor_subject),
        audience=NS(recipients=(actor_subject,) if recipients is None else recipients),
    )


def _make_turn(
    *,
    context,
    text: str = "今天窗外光线真舒服呀",
    channel: str = "private",
    application=None,
    command=None,
    bundle=None,
    send_fn=None,
    authorize_delivery=None,
    pace_qq=None,
    record_qq=None,
    extra_state: dict | None = None,
):
    sent = []

    async def _default_send(message):
        sent.append(list(getattr(message, "chain", ())))
        return True

    effective_send = send_fn if send_fn is not None else _default_send
    prepared = {
        "context": context,
        "channel": channel,
        "event_ref": "evt-1276",
        "native_input": NS(text=text, images=(), at=NOW),
    }
    if bundle is not None:
        prepared["laya_turn_bundle"] = bundle
    state = {
        "prepared": prepared,
        "application": application,
        "_original_send": effective_send,
        "send_attempts": 0,
        "send_returns": 0,
        "send_failed": 0,
        "send_unknown": 0,
    }
    if command is not None:
        state["functional_command"] = command
    if authorize_delivery is not None:
        state["_authorize_delivery"] = authorize_delivery
    if pace_qq is not None:
        state["_pace_qq_send"] = pace_qq
    if record_qq is not None:
        state["_record_qq_send"] = record_qq
    if extra_state:
        state.update(extra_state)
    extras = {CORE_REPLY_CONTEXT_EXTRA: state}
    event = NS(
        get_extra=lambda k, d=None: extras.get(k, d),
        is_stopped=lambda: False,
        send=effective_send,
    )
    session = NS(
        context=context,
        application=application,
        prepared=prepared,
        state=state,
    )
    return event, session, state, sent


def _write_png(directory: Path, name: str = "gen.png") -> Path:
    path = directory / name
    path.write_bytes(PNG_BYTES)
    return path


class PrivateImagePendingAutoFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(prefix="pc-1276-img-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runtime = StorageRuntime.open(data_root=self.root / "v2", installation_id="inst-1276")
        self.addCleanup(self.runtime.close)
        self.priv_ctx = _make_context(ScopeKind.PRIVATE)
        self.group_ctx = _make_context(ScopeKind.GROUP)

    def _configure_image_output(self, changes: dict, *, context=None):
        ctx = context or self.priv_ctx
        owner = ImageOutputConfigurationOwner(self.runtime)
        target = ConfigTarget(
            ctx.scope.installation_id,
            ConfigLayer.ROLE,
            ctx.role_binding.role,
            bot_id=ctx.scope.bot_id,
        )
        current = owner.read(target, image_config_fields())
        owner.write(
            target,
            image_config_fields(),
            changes={f"{IMAGE_GROUP}.{key}": value for key, value in changes.items()},
            reset=(),
            expected_revision=current.revision,
            observed_at=NOW,
        )

    async def test_autonomous_private_generation_registers_offer_and_autofallbacks_pending(self):
        """Natural private chat text without image keywords still registers offer and auto-delivers pending image."""
        memory = NS(push=AsyncMock(return_value="mem-1"))
        app = NS(runtime=self.runtime, memory_push=memory)
        order = []

        async def _auth():
            order.append("authorize")

        async def _pace(*, current_has_record=False):
            order.append(("pace", current_has_record))

        def _record_qq(*, had_record=False):
            order.append(("record_qq", had_record))

        event, session, state, sent = _make_turn(
            context=self.priv_ctx,
            text="好呀，那你现在在干嘛呢",
            bundle=_bundle(media_request="none"),
            application=app,
            authorize_delivery=_auth,
            pace_qq=_pace,
            record_qq=_record_qq,
        )
        offer_generated_images(session, "companion_v2_image_generate", "call-auto-1", ("imgart-auto-1",))
        self.assertIn("_generated_image_delivery", state)
        img_path = _write_png(self.root, "autonomous.png")
        observe_generated_image_cache(
            event,
            NS(tool_name="companion_v2_image_generate", tool_call_id="call-auto-1", file_path=str(img_path)),
        )
        response = NS(role="assistant", tools_call_name=(), completion_text="刚在窗边拍了一张给你看。", result_chain=None)

        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="INFO") as logs:
            await complete_generated_image_delivery(event, response, runner=NS(streaming=False, was_aborted=lambda: False))

        self.assertEqual(len(sent), 1)
        self.assertEqual([type(part) for part in sent[0]], [Image])
        self.assertEqual(response.completion_text, "刚在窗边拍了一张给你看。")
        self.assertNotIn("图片已生成，但这轮没有发送", response.completion_text)
        delivery = state["_generated_image_delivery"]
        self.assertTrue(delivery["fallback_delivered"])
        self.assertTrue(delivery["reported"])
        self.assertEqual(set(delivery["cached"].values()), {"returned"})
        self.assertEqual(delivery["returned_artifacts"], {"imgart-auto-1"})
        self.assertEqual(state["send_attempts"], 1)
        self.assertEqual(state["send_returns"], 1)
        self.assertEqual(order, ["authorize", ("pace", False), ("record_qq", False)])
        memory.push.assert_awaited_once()
        self.assertIn("state=fallback_sent", "\n".join(logs.output))

        # Re-invoking complete_generated_image_delivery must be strictly idempotent (zero duplicate send).
        await complete_generated_image_delivery(event, response, runner=NS(streaming=False, was_aborted=lambda: False))
        self.assertEqual(len(sent), 1)
        self.assertEqual(state["send_attempts"], 1)
        memory.push.assert_awaited_once()

    async def test_idempotency_never_resends_when_already_delivered_or_published_or_attached(self):
        app = NS(runtime=self.runtime)
        img_path = _write_png(self.root, "already_sent.png")
        draft_path = _write_png(self.root, "rejected_draft.png")

        # 1) Model already sent image via send_message_to_user -> zero fallback resend.
        event1, session1, state1, sent1 = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session1, "image.generate", "c-1", ("art-1",))
        observe_generated_image_cache(event1, NS(tool_name="image.generate", tool_call_id="c-1", file_path=str(img_path)))
        observe_generated_image_send(
            state1["_generated_image_delivery"],
            NS(chain=[Image.fromFileSystem(str(img_path))]),
            "returned",
        )
        resp1 = NS(role="assistant", tools_call_name=(), completion_text="发给你啦", result_chain=None)
        await complete_generated_image_delivery(event1, resp1, runner=None)
        self.assertEqual(sent1, [])
        self.assertEqual(resp1.completion_text, "发给你啦")

        # 2) Model generated 2 images, sent 1 ("returned") and left draft 1 ("pending") -> do NOT dump draft.
        event2, session2, state2, sent2 = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session2, "image.generate", "c-draft", ("art-draft",))
        offer_generated_images(session2, "image.generate", "c-final", ("art-final",))
        observe_generated_image_cache(event2, NS(tool_name="image.generate", tool_call_id="c-draft", file_path=str(draft_path)))
        observe_generated_image_cache(event2, NS(tool_name="image.generate", tool_call_id="c-final", file_path=str(img_path)))
        observe_generated_image_send(
            state2["_generated_image_delivery"],
            NS(chain=[Image.fromFileSystem(str(img_path))]),
            "returned",
        )
        resp2 = NS(role="assistant", tools_call_name=(), completion_text="这张更满意", result_chain=None)
        await complete_generated_image_delivery(event2, resp2, runner=None)
        self.assertEqual(sent2, [])

        # 3) auto_send already delivered artifact -> zero fallback resend.
        event3, session3, state3, sent3 = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session3, "image.generate", "c-auto", ("art-auto",))
        observe_generated_image_cache(event3, NS(tool_name="image.generate", tool_call_id="c-auto", file_path=str(img_path)))
        record_auto_generated_images(session3, ("art-auto",), (0,))
        resp3 = NS(role="assistant", tools_call_name=(), completion_text="自动发好啦", result_chain=None)
        await complete_generated_image_delivery(event3, resp3, runner=None)
        self.assertEqual(sent3, [])

        # 4) response.result_chain already carries an Image -> zero fallback resend.
        event4, session4, _state4, sent4 = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session4, "image.generate", "c-chain", ("art-chain",))
        observe_generated_image_cache(event4, NS(tool_name="image.generate", tool_call_id="c-chain", file_path=str(img_path)))
        resp4 = NS(
            role="assistant",
            tools_call_name=(),
            completion_text="附在回复里",
            result_chain=NS(chain=[Image.fromFileSystem(str(img_path)), Plain(text="附在回复里")]),
        )
        await complete_generated_image_delivery(event4, resp4, runner=None)
        self.assertEqual(sent4, [])

        # 5) QZone publication claimed the generated artifact -> zero private fallback resend.
        event5, session5, _state5, sent5 = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session5, "image.generate", "c-qz", ("art-qz",))
        observe_generated_image_cache(event5, NS(tool_name="image.generate", tool_call_id="c-qz", file_path=str(img_path)))
        observe_generated_image_publication(session5, {"image_ids": ["art-qz"]})
        resp5 = NS(role="assistant", tools_call_name=(), completion_text="已经发到空间啦", result_chain=None)
        await complete_generated_image_delivery(event5, resp5, runner=None)
        self.assertEqual(sent5, [])

        # 6) Unknown / started / prior send_unknown -> NEVER replay uncertain sends.
        event6, session6, state6, sent6 = _make_turn(
            context=self.priv_ctx, application=app, extra_state={"send_unknown": 1}
        )
        offer_generated_images(session6, "image.generate", "c-unk", ("art-unk",))
        observe_generated_image_cache(event6, NS(tool_name="image.generate", tool_call_id="c-unk", file_path=str(img_path)))
        resp6 = NS(role="assistant", tools_call_name=(), completion_text="试试看", result_chain=None)
        await complete_generated_image_delivery(event6, resp6, runner=None)
        self.assertEqual(sent6, [])
        self.assertIn("发送结果暂时无法确认", resp6.completion_text)

    async def test_group_multi_recipient_text_only_and_permission_gates_strictly_block_fallback(self):
        app = NS(runtime=self.runtime)
        img_path = _write_png(self.root, "guarded.png")

        # 1) Group chat never registers offer and never falls back even if delivery dict is injected.
        g_event, g_session, g_state, g_sent = _make_turn(
            context=self.group_ctx, channel="group", application=app
        )
        offer_generated_images(g_session, "image.generate", "c-grp", ("art-grp",))
        self.assertNotIn("_generated_image_delivery", g_state)
        g_state["_generated_image_delivery"] = {
            "application": app,
            "context": self.group_ctx,
            "offers": {("image.generate", "c-grp"): ("art-grp",)},
            "cached": {(str(img_path.resolve()), img_path.resolve().as_uri()): "pending"},
            "cached_artifacts": {(str(img_path.resolve()), img_path.resolve().as_uri()): "art-grp"},
            "returned_artifacts": set(),
            "pushed_artifacts": set(),
        }
        g_resp = NS(role="assistant", tools_call_name=(), completion_text="群里聊聊", result_chain=None)
        await complete_generated_image_delivery(g_event, g_resp, runner=None)
        self.assertEqual(g_sent, [])
        self.assertIn("图片已生成，但这轮没有发送", g_resp.completion_text)

        # 2) Multi-recipient private context never registers offer.
        other_user = SubjectRef("inst-1276", SubjectKind.HUMAN, "user-2")
        multi_ctx = _make_context(
            ScopeKind.PRIVATE,
            recipients=(self.priv_ctx.actor.subject, other_user),
        )
        _me, m_session, m_state, _ms = _make_turn(context=multi_ctx, application=app)
        offer_generated_images(m_session, "image.generate", "c-multi", ("art-multi",))
        self.assertNotIn("_generated_image_delivery", m_state)

        # 3) Explicit Laya text_only suppresses non-slash offer; explicit '/' slash overrides text_only.
        non_slash = parse_functional_command("陪伴画图 别画了纯文字", channel="private")
        slash = parse_functional_command("/陪伴画图 星空", channel="private")
        _e_ns, s_ns, st_ns, _ = _make_turn(
            context=self.priv_ctx,
            text="陪伴画图 别画了纯文字",
            command=non_slash,
            bundle=_bundle(media_request="text_only"),
            application=app,
        )
        offer_generated_images(s_ns, "image.generate", "c-ns", ("art-ns",))
        self.assertNotIn("_generated_image_delivery", st_ns)

        _e_sl, s_sl, st_sl, _ = _make_turn(
            context=self.priv_ctx,
            text="/陪伴画图 星空",
            command=slash,
            bundle=_bundle(media_request="text_only"),
            application=app,
        )
        offer_generated_images(s_sl, "image.generate", "c-sl", ("art-sl",))
        self.assertIn("_generated_image_delivery", st_sl)

        # 4) Permission disabled (allow_user_requests=False) blocks offer AND mid-turn fallback.
        event_perm, session_perm, _state_perm, sent_perm = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session_perm, "image.generate", "c-perm", ("art-perm",))
        observe_generated_image_cache(
            event_perm,
            NS(tool_name="image.generate", tool_call_id="c-perm", file_path=str(img_path)),
        )
        self._configure_image_output({"allow_user_requests": False})
        resp_perm = NS(role="assistant", tools_call_name=(), completion_text="好的", result_chain=None)
        await complete_generated_image_delivery(event_perm, resp_perm, runner=None)
        self.assertEqual(sent_perm, [])
        self.assertIn("图片已生成，但这轮没有发送", resp_perm.completion_text)

        # 5) core_only permission blocks non-core actor from fallback.
        self._configure_image_output({"allow_user_requests": True, "request_permission": "core_only"})
        event_core, session_core, state_core, sent_core = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(session_core, "image.generate", "c-core", ("art-core",))
        self.assertNotIn("_generated_image_delivery", state_core)
        self.assertEqual(sent_core, [])

    async def test_user_switch_turn_cap_abort_flags_and_graceful_failure_degradation(self):
        app = NS(runtime=self.runtime)

        # 1) User disables pending_image_auto_fallback -> respects config and emits clear notice.
        self._configure_image_output({"pending_image_auto_fallback": False})
        self.assertFalse(effective_image_settings(self.runtime, self.priv_ctx)["pending_image_auto_fallback"])
        img1 = _write_png(self.root, "sw1.png")
        ev_off, sess_off, _st_off, sent_off = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(sess_off, "image.generate", "c-off", ("art-off",))
        observe_generated_image_cache(ev_off, NS(tool_name="image.generate", tool_call_id="c-off", file_path=str(img1)))
        resp_off = NS(role="assistant", tools_call_name=(), completion_text="给你看看", result_chain=None)
        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="INFO") as logs_off:
            await complete_generated_image_delivery(ev_off, resp_off, runner=None)
        self.assertEqual(sent_off, [])
        self.assertEqual(resp_off.completion_text, "给你看看\n\n图片已生成，但这轮没有发送。")
        self.assertIn("reason=fallback_disabled", "\n".join(logs_off.output))

        # 2) Per-turn cap (max_calls_per_turn=2) bounds pending fallback batch + deduplicates artifacts.
        self._configure_image_output({"pending_image_auto_fallback": True, "max_calls_per_turn": 2})
        p1 = _write_png(self.root, "cap1.png")
        p2 = _write_png(self.root, "cap2.png")
        p3 = _write_png(self.root, "cap3.png")
        ev_cap, sess_cap, _st_cap, sent_cap = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(sess_cap, "image.generate", "c-cap", ("art-1", "art-2", "art-3"))
        for path in (p1, p2, p3):
            observe_generated_image_cache(ev_cap, NS(tool_name="image.generate", tool_call_id="c-cap", file_path=str(path)))
        resp_cap = NS(role="assistant", tools_call_name=(), completion_text="画好啦", result_chain=None)
        await complete_generated_image_delivery(ev_cap, resp_cap, runner=None)
        self.assertEqual(len(sent_cap), 1)
        self.assertEqual(len(sent_cap[0]), 2)
        self.assertEqual(resp_cap.completion_text, "画好啦")

        # 3) Turn abort / suppression flags prevent fallback send and suppress awkward notice.
        for flag in ("recall_aborted", "soft_barge_in_aborted", "silent_suppressed", "reply_interrupted"):
            with self.subTest(flag=flag):
                ev_ab, sess_ab, _st_ab, sent_ab = _make_turn(
                    context=self.priv_ctx, application=app, extra_state={flag: True}
                )
                offer_generated_images(sess_ab, "image.generate", f"c-{flag}", (f"art-{flag}",))
                observe_generated_image_cache(
                    ev_ab,
                    NS(tool_name="image.generate", tool_call_id=f"c-{flag}", file_path=str(p1)),
                )
                resp_ab = NS(role="assistant", tools_call_name=(), completion_text="嗯", result_chain=None)
                await complete_generated_image_delivery(ev_ab, resp_ab, runner=None)
                self.assertEqual(sent_ab, [])
                self.assertEqual(resp_ab.completion_text, "嗯")

        # 4) Missing cached file degrades cleanly to cache_unavailable without crashing.
        missing_path = self.root / "vanished.png"
        ev_miss, sess_miss, _st_miss, sent_miss = _make_turn(context=self.priv_ctx, application=app)
        offer_generated_images(sess_miss, "image.generate", "c-miss", ("art-miss",))
        observe_generated_image_cache(
            ev_miss,
            NS(tool_name="image.generate", tool_call_id="c-miss", file_path=str(missing_path)),
        )
        resp_miss = NS(role="assistant", tools_call_name=(), completion_text="看看", result_chain=None)
        await complete_generated_image_delivery(ev_miss, resp_miss, runner=None)
        self.assertEqual(sent_miss, [])
        self.assertIn("宿主没有返回可投递的图片", resp_miss.completion_text)

        # 5) Platform send exception degrades cleanly to unknown (marks send_unknown, never crashes).
        async def _raising_send(_msg):
            raise TimeoutError("network stalled")

        ev_err, sess_err, st_err, _ = _make_turn(
            context=self.priv_ctx, application=app, send_fn=_raising_send
        )
        offer_generated_images(sess_err, "image.generate", "c-err", ("art-err",))
        observe_generated_image_cache(ev_err, NS(tool_name="image.generate", tool_call_id="c-err", file_path=str(p1)))
        resp_err = NS(role="assistant", tools_call_name=(), completion_text="看看", result_chain=None)
        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="WARNING"):
            await complete_generated_image_delivery(ev_err, resp_err, runner=None)
        self.assertEqual(st_err["send_unknown"], 1)
        self.assertIn("发送结果暂时无法确认", resp_err.completion_text)

        # 6) Platform send returning False degrades cleanly to failed.
        async def _false_send(_msg):
            return False

        ev_fail, sess_fail, st_fail, _ = _make_turn(
            context=self.priv_ctx, application=app, send_fn=_false_send
        )
        offer_generated_images(sess_fail, "image.generate", "c-fail", ("art-fail",))
        observe_generated_image_cache(ev_fail, NS(tool_name="image.generate", tool_call_id="c-fail", file_path=str(p1)))
        resp_fail = NS(role="assistant", tools_call_name=(), completion_text="看看", result_chain=None)
        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="WARNING"):
            await complete_generated_image_delivery(ev_fail, resp_fail, runner=None)
        self.assertEqual(st_fail["send_failed"], 1)
        self.assertIn("平台发送失败", resp_fail.completion_text)

        # 7) Live runtime settings read error fails closed (no unauthorized fallback send).
        broken_app = NS(runtime=NS(read_all=Mock(side_effect=RuntimeError("db locked"))))
        ev_db, sess_db, st_db, sent_db = _make_turn(context=self.priv_ctx, application=broken_app)
        st_db["_generated_image_delivery"] = {
            "application": broken_app,
            "context": self.priv_ctx,
            "offers": {("image.generate", "c-db"): ("art-db",)},
            "cached": {(str(p1.resolve()), p1.resolve().as_uri()): "pending"},
            "cached_artifacts": {(str(p1.resolve()), p1.resolve().as_uri()): "art-db"},
            "returned_artifacts": set(),
            "pushed_artifacts": set(),
        }
        resp_db = NS(role="assistant", tools_call_name=(), completion_text="看看", result_chain=None)
        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="WARNING"):
            await complete_generated_image_delivery(ev_db, resp_db, runner=None)
        self.assertEqual(sent_db, [])
        self.assertIn("图片已生成，但这轮没有发送", resp_db.completion_text)

    def test_pending_image_auto_fallback_setting_preserves_kv_cache_static_system_prefix(self):
        """Toggling pending_image_auto_fallback must never mutate static image system prompt."""
        offered = tuple(NS(spec=NS(action=action)) for action in ("image.generate", "image.edit"))
        prepared = {"context": self.priv_ctx, "native_input": NS(text="普通聊天", at=NOW, images=())}
        session = NS(
            application=NS(runtime=self.runtime, messages=NS(reference_materials=None)),
            context=self.priv_ctx,
            prepared=prepared,
            state={"prepared": prepared},
        )
        req_on = ProviderRequest(prompt="普通聊天", system_prompt="基础人设")
        req_off = ProviderRequest(prompt="普通聊天", system_prompt="基础人设")
        inject_core_image_prompt(session, req_on, offered, {**IMAGE_DEFAULTS, "pending_image_auto_fallback": True})
        inject_core_image_prompt(session, req_off, offered, {**IMAGE_DEFAULTS, "pending_image_auto_fallback": False})
        self.assertEqual(req_on.system_prompt, req_off.system_prompt)

    async def test_realtime_private_input_signal_interrupts_fallback_in_all_mode_only(self):
        """private_interrupt_mode='all' aborts pending fallback on live _private_input_signal even before any send."""
        app = NS(runtime=self.runtime)
        img_path = _write_png(self.root, "interrupt.png")

        # 1) mode='all' with live signal set -> aborts immediately without sending and marks reply_interrupted.
        sig_all = threading.Event()
        sig_all.set()
        ev_all, sess_all, st_all, sent_all = _make_turn(
            context=self.priv_ctx,
            application=app,
            extra_state={"_private_input_signal": sig_all},
        )
        st_all["prepared"]["private_interrupt_mode"] = "all"
        offer_generated_images(sess_all, "image.generate", "c-int-all", ("art-int-all",))
        observe_generated_image_cache(
            ev_all,
            NS(tool_name="image.generate", tool_call_id="c-int-all", file_path=str(img_path)),
        )
        resp_all = NS(role="assistant", tools_call_name=(), completion_text="刚画好", result_chain=None)
        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="INFO") as logs_all:
            await complete_generated_image_delivery(ev_all, resp_all, runner=None)
        self.assertEqual(sent_all, [])
        self.assertTrue(st_all.get("reply_interrupted"))
        self.assertEqual(resp_all.completion_text, "刚画好")
        self.assertIn("state=suppressed reason=reply_interrupted", "\n".join(logs_all.output))

        # 2) mode='text_only' with live signal set -> media fallback is NOT suppressed.
        sig_text = threading.Event()
        sig_text.set()
        ev_txt, sess_txt, st_txt, sent_txt = _make_turn(
            context=self.priv_ctx,
            application=app,
            extra_state={"_private_input_signal": sig_text},
        )
        st_txt["prepared"]["private_interrupt_mode"] = "text_only"
        offer_generated_images(sess_txt, "image.generate", "c-int-txt", ("art-int-txt",))
        observe_generated_image_cache(
            ev_txt,
            NS(tool_name="image.generate", tool_call_id="c-int-txt", file_path=str(img_path)),
        )
        resp_txt = NS(role="assistant", tools_call_name=(), completion_text="发你看看", result_chain=None)
        await complete_generated_image_delivery(ev_txt, resp_txt, runner=None)
        self.assertEqual(len(sent_txt), 1)
        self.assertFalse(st_txt.get("reply_interrupted"))

    async def test_auto_send_platform_rejection_never_triggers_blind_fallback_retry(self):
        """When auto_send receives send_result=False and falls back to pending, end-of-turn fallback must not retry."""
        app = NS(runtime=self.runtime)
        img_fail = _write_png(self.root, "auto_fail.png")
        img_fresh = _write_png(self.root, "fresh_pending.png")
        send_calls = []

        async def _rejecting_send(message):
            send_calls.append(list(getattr(message, "chain", ())))
            return False

        ev, _sess, state, _sent = _make_turn(
            context=self.priv_ctx,
            application=app,
            send_fn=_rejecting_send,
        )
        tool_session = CoreReplyToolSession.__new__(CoreReplyToolSession)
        tool_session.event = ev
        tool_session.state = state
        tool_session.prepared = state["prepared"]
        tool_session.context = self.priv_ctx
        tool_session.application = app

        payload = CapturedImage(
            ImageDescriptor(0, "image/png", 1, 1, len(PNG_BYTES), hashlib.sha256(PNG_BYTES).hexdigest()),
            PNG_BYTES,
        )
        result = {"state": "succeeded", "artifact_ids": ("art-auto-fail",)}
        auto_outcome = await tool_session._maybe_auto_send_generated_images(
            "image.generate", "c-af", result, (payload,)
        )
        self.assertIsNone(auto_outcome)
        self.assertEqual(len(send_calls), 1)
        self.assertEqual(state["send_failed"], 1)
        self.assertIn("art-auto-fail", state.get("_auto_send_failed_artifacts", set()))

        await offer_generated_images_async(tool_session, "image.generate", "c-af", ("art-auto-fail",))
        observe_generated_image_cache(
            ev,
            NS(tool_name="image.generate", tool_call_id="c-af", file_path=str(img_fail)),
        )
        resp = NS(role="assistant", tools_call_name=(), completion_text="刚画好了", result_chain=None)
        with self.assertLogs("astrbot_host.core_reply_image_delivery", level="INFO") as logs:
            await complete_generated_image_delivery(ev, resp, runner=None)

        self.assertEqual(len(send_calls), 1)
        self.assertIn("图片已生成，但平台发送失败", resp.completion_text)
        self.assertIn("state=failed reason=prior_auto_send_failed", "\n".join(logs.output))

        # Mixed turn: 1 artifact failed in auto_send + 1 unrelated pending artifact -> sends ONLY the fresh artifact.
        ev_mix, sess_mix, st_mix, sent_mix = _make_turn(
            context=self.priv_ctx,
            application=app,
            extra_state={"_auto_send_failed_artifacts": {"art-auto-fail"}},
        )
        offer_generated_images(sess_mix, "image.generate", "c-mix-1", ("art-auto-fail",))
        offer_generated_images(sess_mix, "image.generate", "c-mix-2", ("art-fresh",))
        observe_generated_image_cache(
            ev_mix,
            NS(tool_name="image.generate", tool_call_id="c-mix-1", file_path=str(img_fail)),
        )
        observe_generated_image_cache(
            ev_mix,
            NS(tool_name="image.generate", tool_call_id="c-mix-2", file_path=str(img_fresh)),
        )
        resp_mix = NS(role="assistant", tools_call_name=(), completion_text="重画了一张", result_chain=None)
        await complete_generated_image_delivery(ev_mix, resp_mix, runner=None)
        self.assertEqual(len(sent_mix), 1)
        self.assertEqual(len(sent_mix[0]), 1)
        self.assertEqual(st_mix["_generated_image_delivery"]["returned_artifacts"], {"art-fresh"})
        self.assertNotIn("art-auto-fail", st_mix["_generated_image_delivery"]["returned_artifacts"])

    async def test_missing_audience_and_none_subject_fail_closed_on_fallback_and_async_offer_offloads_sqlite(self):
        """Missing audience/actor or subject=None must fail-closed on external fallback; async offer offloads DB."""
        img_path = _write_png(self.root, "failclosed.png")
        missing_ctx = NS(scope=NS(kind=ScopeKind.PRIVATE))
        none_subject_ctx = NS(
            scope=NS(kind=ScopeKind.PRIVATE),
            actor=NS(subject=None),
            audience=NS(recipients=(None,)),
        )
        self.assertFalse(_is_private_single_recipient(missing_ctx))
        self.assertTrue(_is_private_single_recipient(missing_ctx, allow_missing_audience=True))
        self.assertFalse(_is_private_single_recipient(none_subject_ctx))
        self.assertFalse(_is_private_single_recipient(none_subject_ctx, allow_missing_audience=True))

        # Live runtime offer_generated_images rejects both missing audience and subject=None.
        app_live = NS(runtime=self.runtime)
        for label, bad_ctx in (("missing", missing_ctx), ("none_subject", none_subject_ctx)):
            with self.subTest(case=label):
                ev_bad, sess_bad, st_bad, sent_bad = _make_turn(context=bad_ctx, application=app_live)
                offer_generated_images(sess_bad, "image.generate", f"c-{label}", (f"art-{label}",))
                self.assertNotIn("_generated_image_delivery", st_bad)
                # Even if a delivery record was injected (and even with runtime=None), fallback MUST fail-closed.
                ev_inj, _s_inj, st_inj, sent_inj = _make_turn(context=bad_ctx, application=NS(runtime=None))
                st_inj["_generated_image_delivery"] = {
                    "application": NS(runtime=None),
                    "context": bad_ctx,
                    "offers": {("image.generate", f"c-{label}"): (f"art-{label}",)},
                    "cached": {(str(img_path.resolve()), img_path.resolve().as_uri()): "pending"},
                    "cached_artifacts": {(str(img_path.resolve()), img_path.resolve().as_uri()): f"art-{label}"},
                    "returned_artifacts": set(),
                    "pushed_artifacts": set(),
                }
                resp_inj = NS(role="assistant", tools_call_name=(), completion_text="看看", result_chain=None)
                with self.assertLogs("astrbot_host.core_reply_image_delivery", level="INFO") as logs_inj:
                    await complete_generated_image_delivery(ev_inj, resp_inj, runner=None)
                self.assertEqual(sent_bad, [])
                self.assertEqual(sent_inj, [])
                self.assertIn("reason=non_private_recipient", "\n".join(logs_inj.output))

        # offer_generated_images_async offloads SQLite settings/permission reads off the event loop via to_thread.
        _ev_a, sess_a, st_a, _sent_a = _make_turn(context=self.priv_ctx, application=app_live)
        with patch("astrbot_host.core_reply_image_delivery.asyncio.to_thread", wraps=asyncio.to_thread) as spy_thread:
            await offer_generated_images_async(sess_a, "image.generate", "c-async", ("art-async",))
        spy_thread.assert_awaited_once()
        self.assertIn(("image.generate", "c-async"), st_a["_generated_image_delivery"]["offers"])


class ExpressionSignalCapAndTruncationTests(unittest.TestCase):
    @staticmethod
    def _signal(index: int, **overrides):
        item = {
            "dimension": "punctuation",
            "observation": f"观察规则-{index}",
            "proposal": f"自然化用短句收束-{index}",
            "confidence": 0.72,
            "expression": {
                "kind": "grammar",
                "situation": f"日常对话场景-{index}",
                "pattern": f"短句确认加轻收束-{index}",
                "avoid": "正式长说明时",
            },
            "applicability": {
                "channels": ["private"],
                "relationship_stages": ["any"],
                "emotion_gates": ["any"],
                "intent": "any",
                "keywords": [],
            },
            "evidence_handles": ["sample:a"],
        }
        item.update(overrides)
        return item

    def test_default_signal_cap_converged_safely_below_8192_truncation_zone(self):
        self.assertEqual(learning.MAX_SIGNALS_PER_RUN, 7)
        self.assertEqual(learning.MODE_SIGNAL_CAPS, {"light": 3, "balanced": 6, "aggressive": 7})
        self.assertEqual(learning.signal_limit("light", 8192), 3)
        self.assertEqual(learning.signal_limit("balanced", 8192), 6)
        self.assertEqual(learning.signal_limit("aggressive", 4096), 6)
        self.assertEqual(learning.signal_limit("aggressive", 8192), 7)
        self.assertLess(
            learning.signal_limit("aggressive", 4096),
            learning.signal_limit("aggressive", 8192),
        )
        self.assertEqual(learning.SCHEMA["properties"]["signals"]["maxItems"], 7)

    def test_over_limit_signals_truncate_and_keep_first_n_valid_with_warning(self):
        # 1) Pure valid over-limit batch (10 signals > MAX_SIGNALS_PER_RUN=7) keeps first 7 without discarding batch.
        payload_10 = {"summary": "批量表达观察", "signals": [self._signal(i) for i in range(10)]}
        with self.assertLogs("companion_v2.expression.learning", level="WARNING") as logs:
            parsed = style_service.parse_output(
                json.dumps(payload_10, ensure_ascii=False),
                allowed_evidence={"sample:a"},
                default_channels=("private",),
                limit=99,  # Wider caller limit must still clamp to MAX_SIGNALS_PER_RUN=7.
            )
        self.assertEqual(len(parsed.signals), 7)
        self.assertEqual([s.observation for s in parsed.signals], [f"观察规则-{i}" for i in range(7)])
        self.assertEqual(parsed.rejected_signals, ())
        self.assertEqual(parsed.truncated_signals, 3)
        self.assertIn("received=10", "\n".join(logs.output))
        self.assertIn("limit=7", "\n".join(logs.output))
        self.assertIn("kept=7", "\n".join(logs.output))

        # 2) Narrowed limit=3 with mixed invalid signal at index 1 keeps first 3 VALID signals (0, 2, 3).
        mixed_over = {
            "summary": "混合超量批次",
            "signals": [
                self._signal(0),
                self._signal(1, evidence_handles=["sample:fabricated"]),
                self._signal(2),
                self._signal(3),
                self._signal(4),
            ],
        }
        with self.assertLogs("companion_v2.expression.learning", level="WARNING") as logs_mixed:
            parsed_mixed = learning.parse_output(
                mixed_over,
                allowed_evidence={"sample:a"},
                limit=3,
                tolerate_invalid_signals=True,
            )
        self.assertEqual([s.observation for s in parsed_mixed.signals], ["观察规则-0", "观察规则-2", "观察规则-3"])
        self.assertEqual(len(parsed_mixed.rejected_signals), 1)
        self.assertEqual(parsed_mixed.rejected_signals[0].index, 1)
        self.assertEqual(parsed_mixed.truncated_signals, 1)
        self.assertIn("已截断保留前 3 条有效信号", "\n".join(logs_mixed.output))
        self.assertIn("kept=3", "\n".join(logs_mixed.output))
        self.assertIn("truncated=1", "\n".join(logs_mixed.output))

        # 3) Over-limit mixed batch where invalid filtering leaves <= ceiling valid items (truncated_signals == 0)
        #    must NOT claim truncation happened.
        mixed_no_truncate = {
            "summary": "过滤后未截断批次",
            "signals": [
                self._signal(0),
                self._signal(1, evidence_handles=["sample:fabricated"]),
                self._signal(2, evidence_handles=["sample:fabricated"]),
                self._signal(3),
                self._signal(4, evidence_handles=["sample:fabricated"]),
            ],
        }
        with self.assertLogs("companion_v2.expression.learning", level="WARNING") as logs_no_trunc:
            parsed_no_trunc = learning.parse_output(
                mixed_no_truncate,
                allowed_evidence={"sample:a"},
                limit=3,
                tolerate_invalid_signals=True,
            )
        self.assertEqual([s.observation for s in parsed_no_trunc.signals], ["观察规则-0", "观察规则-3"])
        self.assertEqual(len(parsed_no_trunc.rejected_signals), 3)
        self.assertEqual(parsed_no_trunc.truncated_signals, 0)
        joined_no_trunc = "\n".join(logs_no_trunc.output)
        self.assertIn("未发生截断", joined_no_trunc)
        self.assertIn("kept=2", joined_no_trunc)
        self.assertIn("truncated=0", joined_no_trunc)
        self.assertNotIn("已截断保留前", joined_no_trunc)

    def test_all_invalid_over_limit_still_raises_and_strict_mode_keeps_hard_cap(self):
        all_invalid_over = {
            "summary": "全无效超量",
            "signals": [self._signal(i, evidence_handles=["sample:missing"]) for i in range(5)],
        }
        with self.assertLogs("companion_v2.expression.learning", level="WARNING") as logs_all_invalid:
            with self.assertRaises(TaskError) as raised:
                style_service.parse_output(all_invalid_over, allowed_evidence={"sample:a"}, limit=3)
        self.assertEqual(raised.exception.code, "expression_output_invalid")
        self.assertEqual(raised.exception.details["parse_error"], "invalid_evidence")
        self.assertEqual(raised.exception.details["field_path"], "signals[0].evidence_handles")
        joined_invalid = "\n".join(logs_all_invalid.output)
        self.assertIn("全部候选校验失败即将拒收", joined_invalid)
        self.assertIn("kept=0", joined_invalid)
        self.assertIn("truncated=0", joined_invalid)
        self.assertNotIn("已截断保留前", joined_invalid)

        valid_over = {"summary": "严格模式超量", "signals": [self._signal(i) for i in range(4)]}
        with self.assertRaises(learning.ExpressionOutputParseError) as strict_err:
            learning.parse_output(valid_over, allowed_evidence={"sample:a"}, limit=3, tolerate_invalid_signals=False)
        self.assertEqual(strict_err.exception.reason, "invalid_shape")
        self.assertEqual(strict_err.exception.field_path, "signals")


if __name__ == "__main__":
    unittest.main()
