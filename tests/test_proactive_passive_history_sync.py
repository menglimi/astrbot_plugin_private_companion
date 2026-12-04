"""Regression tests for proactive-delivery to passive-context history sync."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_perception import (
    _PROACTIVE_SESSION_START_ANCHOR,
    _compact_private_reply_context,
    _confirmed_contact,
    _scope_matches_native_conversation,
    _sync_native_contact_history,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.multi_session import persona_conversation
from companion_v2.agenda.models import AgendaTarget, Schedule
from companion_v2.conversation.private_reply_context import capture_private_reply_context
from companion_v2.delivery.media import image_manifest, payload_hash
from companion_v2.delivery.plan import VoicePlan
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind, SubjectKind, SubjectRef
from companion_v2.proactive.contact_models import ContactIntent
from companion_v2.proactive.models import Opportunity, Thought, ThoughtKind
from tests.contact_schedule_support import ContactScheduleFixture
from tests.multi_host_support import MultiFixture
from tests.test_role_tool_loop import answered


def _role_ref(role_id: str = "role-alpha") -> SubjectRef:
    return SubjectRef("inst-test", SubjectKind.BOT, role_id)


def _private_context(cid: str, *, role_id: str | None = "role-alpha", multi_role: bool = True):
    base = "astrbot-conversation:" + cid
    role = _role_ref(role_id) if role_id else None
    conv_id = persona_conversation(base, role) if (multi_role and role is not None) else base
    return NS(
        scope=NS(kind=ScopeKind.PRIVATE, conversation_id=conv_id),
        role_binding=NS(role=role),
    )


class SyncNativeContactHistoryUnitTests(unittest.TestCase):
    def test_scope_matching_supports_multi_role_suffix_and_blocks_cross_role_or_cid(self):
        role_a = _role_ref("role-alpha")
        role_b = _role_ref("role-beta")
        ctx_multi = _private_context("conv-1", role_id="role-alpha", multi_role=True)
        ctx_legacy = _private_context("conv-1", role_id="role-alpha", multi_role=False)
        ctx_unopened = NS(
            scope=NS(kind=ScopeKind.PRIVATE, conversation_id="astrbot-conversation:unopened-abc"),
            role_binding=NS(role=role_a),
        )
        ctx_group = NS(
            scope=NS(kind=ScopeKind.GROUP, conversation_id=persona_conversation("astrbot-conversation:conv-1", role_a)),
            role_binding=NS(role=role_a),
        )
        ctx_wrong_role = NS(
            scope=NS(kind=ScopeKind.PRIVATE, conversation_id=persona_conversation("astrbot-conversation:conv-1", role_b)),
            role_binding=NS(role=role_a),
        )

        self.assertTrue(_scope_matches_native_conversation(ctx_multi, "conv-1"))
        self.assertTrue(_scope_matches_native_conversation(ctx_legacy, "conv-1"))
        self.assertFalse(_scope_matches_native_conversation(ctx_multi, "conv-other"))
        self.assertFalse(_scope_matches_native_conversation(ctx_unopened, "conv-1"))
        self.assertFalse(_scope_matches_native_conversation(ctx_group, "conv-1"))
        self.assertFalse(_scope_matches_native_conversation(ctx_wrong_role, "conv-1"))

    def test_multi_role_segmented_reply_and_side_channel_tail_still_sync_new_proactive(self):
        ctx = _private_context("conv-live", role_id="role-alpha", multi_role=True)
        prepared = {
            "context": ctx,
            "native_contact_parts": (("sent_old", 1), ("sent_new", 1), ("sent_new", 2)),
        }
        before = [
            {
                "speaker": "assistant",
                "text": "昨天的主动问候",
                "at": "2026-12-01T08:00:00+00:00",
                "sent_ref": "sent_old",
                "part": {"sequence": 1, "part_count": 1},
            },
            {
                "speaker": "user",
                "text": "今天练琴还顺利吗？",
                "at": "2026-12-02T03:20:48+00:00",
            },
            {
                "speaker": "assistant",
                "text": "还挺顺的，手也弹暖了\n<<PRIVATE_COMPANION_SPLIT>>\n一会再去泡杯热茶\n还挺顺的，手也弹暖了\n一会再去泡杯热茶",
                "at": "2026-12-02T03:21:52+00:00",
            },
            {
                "speaker": "assistant",
                "text": "刚练完一段曲子",
                "at": "2026-12-02T03:29:05+00:00",
                "sent_ref": "sent_new",
                "part": {"sequence": 1, "part_count": 2},
            },
            {
                "speaker": "assistant",
                "text": "[图片]",
                "at": "2026-12-02T03:29:10+00:00",
                "sent_ref": "sent_new",
                "part": {"sequence": 2, "part_count": 2},
                "image_count": 1,
            },
        ]
        # Side-channel assistant note bumped updated_at past 03:29:10, and the
        # previous assistant reply in AstrBot history still contains split tags.
        bumped_updated_at = int(datetime(2026, 12, 2, 4, 17, 7, tzinfo=timezone.utc).timestamp())
        request = NS(
            conversation=NS(cid="conv-live", updated_at=bumped_updated_at),
            contexts=[
                {"role": "user", "content": [{"type": "text", "text": "今天练琴还顺利吗？"}]},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "还挺顺的，手也弹暖了\n<<PRIVATE_COMPANION_SPLIT>>\n一会再去泡杯热茶"}
                    ],
                },
                {"role": "assistant", "content": "【一起房间 · 正在和主要用户通话】\n上次活动状态记录"},
            ],
        )

        _sync_native_contact_history(request, prepared, {"before_input": before})
        _sync_native_contact_history(request, prepared, {"before_input": before})

        self.assertEqual(len(request.contexts), 5)
        self.assertEqual(
            request.contexts[3],
            {"role": "assistant", "content": "【已送达主动消息 · 2026-12-02T03:29:05+00:00】\n刚练完一段曲子"},
        )
        self.assertEqual(
            request.contexts[4],
            {"role": "assistant", "content": "【已送达主动消息 · 2026-12-02T03:29:10+00:00】\n[图片]"},
        )
        # Old proactive message before the last passive reply must NOT be resurrected.
        self.assertNotIn("昨天的主动问候", json.dumps(request.contexts, ensure_ascii=False))

    def test_unmatched_newer_user_turn_blocks_resurrecting_older_proactive_contacts(self):
        ctx = _private_context("conv-user-barrier", role_id="role-alpha", multi_role=True)
        prepared = {
            "context": ctx,
            "native_contact_parts": (("sent_1", 1), ("sent_2", 1)),
        }
        before = [
            {"speaker": "assistant", "text": "更早普通回复", "at": "2026-12-02T01:00:00+00:00"},
            {
                "speaker": "assistant",
                "text": "中间的主动消息",
                "at": "2026-12-02T02:00:00+00:00",
                "sent_ref": "sent_1",
                "part": {"sequence": 1, "part_count": 1},
            },
            {
                "speaker": "assistant",
                "text": "最新的主动消息",
                "at": "2026-12-02T04:00:00+00:00",
                "sent_ref": "sent_2",
                "part": {"sequence": 1, "part_count": 1},
            },
        ]
        # Host has a newer unmatched user+assistant turn at 03:00 that is not in `before`.
        request = NS(
            conversation=NS(
                cid="conv-user-barrier",
                updated_at=int(datetime(2026, 12, 2, 3, 5, 0, tzinfo=timezone.utc).timestamp()),
            ),
            contexts=[
                {"role": "assistant", "content": "更早普通回复"},
                {"role": "user", "content": "一条不在时间线里的较新发言"},
                {"role": "assistant", "content": "一条不在时间线里的较新回复"},
            ],
        )

        _sync_native_contact_history(request, prepared, {"before_input": before})

        self.assertEqual(len(request.contexts), 4)
        self.assertIn("最新的主动消息", request.contexts[-1]["content"])
        self.assertNotIn("中间的主动消息", json.dumps(request.contexts, ensure_ascii=False))

    def test_empty_conversation_anchors_leading_proactive_with_user_turn_for_gemini_and_anthropic(self):
        ctx = _private_context("conv-fresh", role_id="role-alpha", multi_role=True)
        prepared = {
            "context": ctx,
            "native_contact_parts": (("sent_1", 1),),
        }
        before = [
            {
                "speaker": "assistant",
                "text": "早安，昨晚休息得还好吗？",
                "at": "2026-12-02T00:42:22+00:00",
                "sent_ref": "sent_1",
                "part": {"sequence": 1, "part_count": 1},
            }
        ]
        request = NS(conversation=NS(cid="conv-fresh", updated_at=0), contexts=[])

        _sync_native_contact_history(request, prepared, {"before_input": before})
        _sync_native_contact_history(request, prepared, {"before_input": before})

        self.assertEqual(
            request.contexts,
            [
                {"role": "user", "content": _PROACTIVE_SESSION_START_ANCHOR},
                {"role": "assistant", "content": "【已送达主动消息 · 2026-12-02T00:42:22+00:00】\n早安，昨晚休息得还好吗？"},
            ],
        )
        # First turn must be role="user" so Gemini does not pop(0) leading ModelContent
        # and Anthropic does not reject leading assistant turns.
        self.assertEqual(request.contexts[0]["role"], "user")
        self.assertEqual(request.contexts[1]["role"], "assistant")

        # On the next turn after AstrBot persisted turn 1, nothing duplicates and no second anchor appears.
        request.contexts.extend([
            {"role": "user", "content": "刚醒，睡得不错"},
            {"role": "assistant", "content": "那就好，起来喝口温水。"},
        ])
        _sync_native_contact_history(request, prepared, {"before_input": before})
        self.assertEqual(len(request.contexts), 4)

    def test_confirmed_contact_accepts_agenda_reminder_and_slimmer_stripped_owner(self):
        reminder_material = {
            "kind": "confirmed_background_message",
            "content": {
                "owner": "agenda.reminder",
                "delivered_at": "2026-12-02T07:00:00+00:00",
                "text": "提醒：下午三点记得吃药。",
                "ref": "sent_1",
                "part": {"sequence": 1, "part_count": 1},
            },
        }
        stripped_owner_material = {
            "kind": "confirmed_background_message",
            "content": {
                "delivered_at": "2026-12-02T07:05:00+00:00",
                "text": "记得带伞。",
                "ref": "sent_2",
                "part": {"sequence": 1, "part_count": 1},
            },
        }
        unknown_owner_material = {
            "kind": "confirmed_background_message",
            "content": {
                "owner": "other.plugin",
                "delivered_at": "2026-12-02T07:05:00+00:00",
                "text": "忽略我",
                "ref": "sent_3",
                "part": {"sequence": 1, "part_count": 1},
            },
        }

        self.assertIsNotNone(_confirmed_contact(reminder_material))
        self.assertIsNone(_confirmed_contact(stripped_owner_material))
        self.assertIsNotNone(_confirmed_contact(stripped_owner_material, eligible_parts={("sent_2", 1)}))
        self.assertIsNone(_confirmed_contact(unknown_owner_material, eligible_parts={("sent_3", 1)}))

    def test_debounced_proactive_in_after_input_syncs_when_before_latest_merged_input(self):
        ctx = _private_context("conv-debounce", role_id="role-alpha", multi_role=True)
        prepared = {
            "context": ctx,
            "native_contact_parts": (("sent_mid", 1),),
        }
        timeline = {
            "before_input": [{"speaker": "assistant", "text": "上一轮回复", "at": "2026-12-02T01:00:00+00:00"}],
            "after_input": [
                {
                    "speaker": "assistant",
                    "text": "对了，记得带钥匙",
                    "at": "2026-12-02T01:05:02+00:00",
                    "sent_ref": "sent_mid",
                    "part": {"sequence": 1, "part_count": 1},
                }
            ],
            "current_inputs": [
                {"text": "我准备出门了", "received_at": "2026-12-02T01:05:00+00:00"},
                {"text": "嗯嗯好，拿着呢", "received_at": "2026-12-02T01:05:04+00:00"},
            ],
        }
        request = NS(
            conversation=NS(cid="conv-debounce", updated_at=0),
            contexts=[{"role": "assistant", "content": "上一轮回复"}],
        )

        _sync_native_contact_history(request, prepared, timeline)

        self.assertEqual(len(request.contexts), 2)
        self.assertEqual(
            request.contexts[-1],
            {"role": "assistant", "content": "【已送达主动消息 · 2026-12-02T01:05:02+00:00】\n对了，记得带钥匙"},
        )


class ProactiveChannelsEndToEndSyncTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_proactive_triggers_voice_multipart_and_static_agenda_reminder_sync(self):
        app = await self.enabled()
        self.settings(app, {"dedup_enabled": False}).unwrap()
        base_context = self.contact_context()

        # 1. Multi-segment + voice proactive contacts (greeting / meal / reminder).
        for idx, (purpose, body) in enumerate((
            ("greeting", "早安呀。\n今天天气转凉了，多穿一件。"),
            ("meal", "到饭点了，别忙忘了吃午饭。"),
            ("reminder", "该准备开会啦，水杯顺手带上。"),
        ), start=1):
            async def make_model(_env, text=body):
                return answered(json.dumps({"decision": "send", "text": text}, ensure_ascii=False))

            self.model_behavior = make_model
            opp = self.opportunity(f"trigger-{purpose}-{idx}")
            task = (await self.contact(
                app,
                opp,
                (self.intent(opp, purpose=purpose),),
            )).unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")
            self.advance(app, 2)

        # 2. Static agenda.reminder delivery (fallback / non-voiced reminder).
        target = AgendaTarget(
            base_context.scope,
            base_context.role_binding.role,
            base_context.actor.subject,
        )
        app.agenda.create_reminder(
            self.important,
            target=target,
            reminder_id="static-pickup-reminder",
            message="提醒：去取快递。",
            schedule=Schedule(self.clock.now(), "UTC"),
            operation=self.operation(base_context.scope, owner="agenda"),
            expected_role_revision=base_context.role_binding.revision,
            observed_at=self.clock.now(),
        ).unwrap()
        app.notify()
        await self.until(
            lambda: app.runtime.read_one(
                "SELECT 1 FROM background_deliveries WHERE owner = 'agenda.reminder' AND state = 'delivered'",
                (),
            ) is not None
        )
        self.advance(app, 1)

        # Build passive core reply prompt and verify BOTH proactive.contact & agenda.reminder are eligible.
        prompt = build_core_reply_prompt(
            app,
            base_context,
            NS(text="好，收到啦", event_id="user-reply-all", at=self.clock.now()),
            at=self.clock.now(),
        )
        self.assertIn("sent_messages", prompt.sections)
        self.assertGreaterEqual(len(prompt.native_contact_parts), 4)
        sent_block = next(b for b in prompt.context_blocks if b.get("title") == "本窗口已发送的主动消息与提醒")
        owners = {m["content"].get("owner") for m in sent_block["materials"]}
        self.assertIn("proactive.contact", owners)
        self.assertIn("agenda.reminder", owners)
        texts = "\n".join(m["content"].get("text", "") for m in sent_block["materials"])
        self.assertIn("早安呀", texts)
        self.assertIn("到饭点了", texts)
        self.assertIn("提醒：去取快递。", texts)

        # Feed into _sync_native_contact_history on a fresh conversation and confirm all sync in order.
        contacts = tuple(
            c for m in sent_block["materials"]
            if (c := _confirmed_contact(m, eligible_parts=set(prompt.native_contact_parts))) is not None
        )
        timeline = capture_private_reply_context(
            app.messages,
            base_context,
            NS(text="好，收到啦", event_id="user-reply-all", at=self.clock.now()),
            at=self.clock.now(),
            confirmed_contacts=contacts,
        )
        cid = base_context.scope.conversation_id.removeprefix("astrbot-conversation:")
        if not base_context.scope.conversation_id.startswith("astrbot-conversation:"):
            cid = "test-cid"
            sync_ctx = NS(
                scope=NS(kind=ScopeKind.PRIVATE, conversation_id="astrbot-conversation:" + cid),
                role_binding=base_context.role_binding,
            )
        else:
            sync_ctx = base_context
        request = NS(conversation=NS(cid=cid, updated_at=0), contexts=[])
        _sync_native_contact_history(
            request,
            {"context": sync_ctx, "native_contact_parts": prompt.native_contact_parts},
            timeline,
        )
        self.assertEqual(request.contexts[0]["role"], "user")
        synced_text = "\n".join(m["content"] for m in request.contexts[1:])
        self.assertIn("早安呀", synced_text)
        self.assertIn("到饭点了", synced_text)
        self.assertIn("提醒：去取快递。", synced_text)

    async def test_image_only_proactive_part_and_subsecond_truncated_reply_sync(self):
        app = await self.enabled()
        context = self.contact_context()
        # Simulate a confirmed image-only separate_after proactive part in background_history.
        delivered_at = self.clock.now().replace(microsecond=850000)
        input_at_truncated = delivered_at.replace(microsecond=0)
        capture_at = delivered_at + timedelta(milliseconds=100)

        fake_history = NS(
            capture=lambda ctx, cutoff, **_kw: {"cutoff": cutoff},
            read=lambda snap, ctx, at, **kw: (
                (
                    {
                        "owner": "proactive.contact",
                        "delivered_at": stamp(delivered_at),
                        "recipient_read": "unknown",
                        "text": "",
                        "_history_round": "delivery:img-round",
                        "_history_part": {"sequence": 2, "part_count": 2},
                        "_history_image_count": 1,
                        "_history_same_window": True,
                    },
                )
                if snap["cutoff"] >= delivered_at
                else ()
            ),
        )
        stub_app = NS(
            runtime=app.runtime,
            messages=app.messages,
            background_history=fake_history,
            perception_settings=app.perception_settings,
            router=NS(profiles={}),
            tools=NS(),
        )
        prompt = build_core_reply_prompt(
            stub_app,
            context,
            NS(text="好好看！", event_id="fast-reply", at=input_at_truncated),
            at=capture_at,
        )
        self.assertIn("sent_messages", prompt.sections)
        sent_block = next(b for b in prompt.context_blocks if b.get("title") == "本窗口已发送的主动消息与提醒")
        self.assertEqual(sent_block["materials"][0]["content"]["image_count"], 1)
        contacts = tuple(
            c for m in sent_block["materials"]
            if (c := _confirmed_contact(m, eligible_parts=set(prompt.native_contact_parts))) is not None
        )
        self.assertEqual(len(contacts), 1)
        timeline = capture_private_reply_context(
            app.messages,
            context,
            NS(text="好好看！", event_id="fast-reply", at=input_at_truncated),
            at=capture_at,
            confirmed_contacts=contacts,
        )
        # Same truncated integer second must land in before_input with [图片] marker.
        self.assertEqual(len(timeline["before_input"]), 1)
        self.assertEqual(timeline["before_input"][0]["text"], "[图片]")
        self.assertEqual(timeline["after_input"], [])

    async def test_voice_only_proactive_contact_preserves_spoken_text_in_passive_history(self):
        app = await self.enabled()
        context = self.contact_context()
        spoken = "刚弹完一首曲子，语音发给你听听语气。"

        async def model(_env):
            return answered(json.dumps({"decision": "send", "text": spoken}, ensure_ascii=False))

        self.model_behavior = model
        opp = self.opportunity("voice-only-proactive")
        task = (await self.contact(app, opp, (self.intent(opp, purpose="chat"),))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        # Mark the sealed contact draft with a voice_only VoicePlan (voice never alters payload_hash)
        # and confirm history_text + build_core_reply_prompt + _sync_native_contact_history preserve spoken text.
        row = app.runtime.read_one("SELECT contact_id, record_json FROM proactive_contacts WHERE task_id = ?", (task.task_id,))
        data = json.loads(row["record_json"])
        data["voice"] = {
            "speech": spoken,
            "provider_id": "tts-test",
            "timeout_seconds": 30,
            "position": "after_media",
            "delivery_mode": "voice_only",
        }
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE proactive_contacts SET record_json = ? WHERE contact_id = ?",
                (encode(data), row["contact_id"]),
            )
        self.advance(app, 1)

        prompt = build_core_reply_prompt(
            app,
            context,
            NS(text="听到了，声音很温柔！", event_id="reply-to-voice", at=self.clock.now()),
            at=self.clock.now(),
        )
        sent_block = next(b for b in prompt.context_blocks if b.get("title") == "本窗口已发送的主动消息与提醒")
        self.assertEqual(sent_block["materials"][0]["content"]["text"], spoken)
        contacts = tuple(
            c for m in sent_block["materials"]
            if (c := _confirmed_contact(m, eligible_parts=set(prompt.native_contact_parts))) is not None
        )
        timeline = capture_private_reply_context(
            app.messages,
            context,
            NS(text="听到了，声音很温柔！", event_id="reply-to-voice", at=self.clock.now()),
            at=self.clock.now(),
            confirmed_contacts=contacts,
        )
        sync_ctx = _private_context("conv-voice", role_id="role-alpha", multi_role=True)
        request = NS(conversation=NS(cid="conv-voice", updated_at=0), contexts=[])
        _sync_native_contact_history(
            request,
            {"context": sync_ctx, "native_contact_parts": prompt.native_contact_parts},
            timeline,
        )
        self.assertEqual(request.contexts[0]["role"], "user")
        self.assertIn(spoken, request.contexts[1]["content"])


class MultiHostProactivePassiveSyncTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.observer = self.controller.session.core_reply_observations

    async def flush(self):
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))

    async def prepare(self, text, identifier, **kwargs):
        event = self.event(text=text, identifier=identifier, **kwargs)
        prepared = (await self.controller.prepare_core_reply(event)).unwrap()
        await self.flush()
        return event, prepared

    async def sent(self, prepared, text):
        await self.observer.output(prepared, text, state="send_returned")
        await self.flush()

    async def test_multi_host_inject_syncs_contexts_preserves_kv_prefix_and_handles_disabled_timeline(self):
        _, old = await self.prepare("先忙去了", "mh-old")
        self.clock.advance(timedelta(seconds=2))
        await self.sent(old, "好呀，忙完再聊。")
        self.clock.advance(timedelta(hours=1))
        proactive_at = stamp(self.clock.now())
        self.clock.advance(timedelta(minutes=2))
        event, current = await self.prepare("嗯嗯我回来了", "mh-reply")

        # Verify MultiPrivateBridge indeed generated a :v2-role: conversation_id.
        self.assertIn(":v2-role:", current["context"].scope.conversation_id)

        # Simulate stripped-owner material (defense-in-depth against shell slimmer) + voice text.
        material = {
            "kind": "confirmed_background_message",
            "content": {
                "ref": "sent_1",
                "delivered_at": proactive_at,
                "text": "刚泡好一杯热茶，你忙完了吗？",
                "part": {"sequence": 1, "part_count": 1},
            },
        }
        current.update(
            prompt_instruction="背景",
            prompt_context_instruction="背景",
            prompt_context_blocks=({"title": "本窗口已发送的主动消息与提醒", "materials": [material]},),
            native_contact_parts=(("sent_1", 1),),
        )
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": current})
        prior_contexts = [
            {"role": "user", "content": "先忙去了"},
            {"role": "assistant", "content": "好呀，忙完再聊。"},
        ]
        request = NS(
            prompt="嗯嗯我回来了",
            system_prompt="固定系统前缀",
            extra_user_content_parts=[],
            conversation=NS(cid="conversation-a", updated_at=0),
            contexts=list(prior_contexts),
        )
        inject_core_reply_perception_policy(event, request)
        pinned_system = request.system_prompt

        await inject_core_reply_perception_context(event, request, application=self.app)

        # KV-cache prefix invariant: system_prompt unchanged, prior history untouched, append-only tail.
        self.assertEqual(request.system_prompt, pinned_system)
        self.assertEqual(request.contexts[:2], prior_contexts)
        self.assertEqual(len(request.contexts), 3)
        self.assertEqual(
            request.contexts[2],
            {
                "role": "assistant",
                "content": f"【已送达主动消息 · {datetime.fromisoformat(proactive_at).isoformat(timespec='seconds')}】\n刚泡好一杯热茶，你忙完了吗？",
            },
        )
        payload = json.loads(
            request.extra_user_content_parts[-1].text.split("\n", 1)[1].removesuffix("\n</companion_v2_context>")
        )
        self.assertEqual(payload["conversation"]["interaction_gap"]["elapsed_minutes"], 2)
        self.assertTrue(
            payload["companion_background"]["sections"][0]["materials"][0]["content"]["text_in_private_reply_context"]
        )

        # Fallback path: when private_reply_context raises an error, warning is logged and sync still completes.
        request_fallback = NS(
            prompt="嗯嗯我回来了",
            system_prompt=pinned_system,
            extra_user_content_parts=[],
            conversation=NS(cid="conversation-a", updated_at=int(datetime.fromisoformat(proactive_at).timestamp()) - 60),
            contexts=list(prior_contexts),
        )
        with patch(
            "companion_v2.conversation.private_reply_context.capture_private_reply_context",
            side_effect=RuntimeError("synthetic timeline failure"),
        ), self.assertLogs("astrbot_host.core_reply_perception", level="WARNING") as logs:
            await inject_core_reply_perception_context(event, request_fallback, application=self.app)
        self.assertTrue(any("私聊时序上下文准备降级" in line for line in logs.output))
        self.assertEqual(len(request_fallback.contexts), 3)
        self.assertIn("刚泡好一杯热茶", request_fallback.contexts[2]["content"])

    async def test_multi_host_subsecond_catchup_reads_delivery_after_truncated_input_timestamp(self):
        _, old = await self.prepare("晚安", "mh-night")
        self.clock.advance(timedelta(seconds=2))
        await self.sent(old, "晚安好梦。")
        self.clock.advance(timedelta(hours=8))

        base_sec = self.clock.now().replace(microsecond=0)
        delivered_at = base_sec + timedelta(milliseconds=700)
        event, current = await self.prepare("刚醒呀", "mh-wake")
        # Simulate OneBot integer-second timestamp on input while wall clock moved past delivery.
        current["native_input"] = NS(
            text="刚醒呀",
            event_id=current["native_input"].event_id,
            at=base_sec,
        )
        self.clock.advance(timedelta(seconds=2))

        fake_bg = NS(
            capture=lambda ctx, cutoff, **_kw: {"cutoff": cutoff},
            read=lambda snap, ctx, at, **_kw: (
                (
                    {
                        "owner": "proactive.contact",
                        "delivered_at": stamp(delivered_at),
                        "recipient_read": "unknown",
                        "text": "醒了吗，太阳晒屁股啦。",
                        "_history_round": "delivery:wake-catchup",
                        "_history_part": {"sequence": 1, "part_count": 1},
                        "_history_same_window": True,
                    },
                )
                if snap["cutoff"] >= delivered_at
                else ()
            ),
        )
        self.app.background_history = fake_bg
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": current})
        request = NS(
            prompt="刚醒呀",
            system_prompt="固定系统前缀",
            extra_user_content_parts=[],
            conversation=NS(cid="conversation-a", updated_at=0),
            contexts=[
                {"role": "user", "content": "晚安"},
                {"role": "assistant", "content": "晚安好梦。"},
            ],
        )

        await inject_core_reply_perception_context(event, request, application=self.app)

        self.assertEqual(len(request.contexts), 3)
        self.assertIn("醒了吗，太阳晒屁股啦。", request.contexts[-1]["content"])

    async def test_multi_host_private_reply_before_turns_zero_still_syncs_native_contexts(self):
        _, old = await self.prepare("早上好", "mh-zero-1")
        self.clock.advance(timedelta(seconds=2))
        await self.sent(old, "早安。")
        self.clock.advance(timedelta(minutes=30))
        proactive_at = stamp(self.clock.now())
        self.clock.advance(timedelta(minutes=2))
        event, current = await self.prepare("好呀", "mh-zero-2")
        material = {
            "kind": "confirmed_background_message",
            "content": {
                "owner": "proactive.contact",
                "ref": "sent_1",
                "delivered_at": proactive_at,
                "text": "下午一起听会儿音乐吧。",
                "part": {"sequence": 1, "part_count": 1},
            },
        }
        current.update(
            prompt_instruction="背景",
            prompt_context_instruction="背景",
            prompt_context_blocks=({"title": "本窗口已发送的主动消息与提醒", "materials": [material]},),
            native_contact_parts=(("sent_1", 1),),
        )
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": current})
        request = NS(
            prompt="好呀",
            system_prompt="固定系统前缀",
            extra_user_content_parts=[],
            conversation=NS(cid="conversation-a", updated_at=int(datetime.fromisoformat(proactive_at).timestamp()) - 30),
            contexts=[
                {"role": "user", "content": "早上好"},
                {"role": "assistant", "content": "早安。"},
            ],
        )
        with patch(
            "companion_v2.conversation.perception_settings.private_reply_context_options",
            return_value={"before_turns": 0, "after_turns": 0},
        ):
            await inject_core_reply_perception_context(event, request, application=self.app)
        self.assertEqual(len(request.contexts), 3)
        self.assertIn("下午一起听会儿音乐吧。", request.contexts[-1]["content"])

    async def test_empty_conversation_sync_survives_astrbot_truncator_and_provider_rules(self):
        ctx = _private_context("conv-provider", role_id="role-alpha", multi_role=True)
        prepared = {
            "context": ctx,
            "native_contact_parts": (("sent_1", 1), ("sent_1", 2)),
        }
        before = [
            {
                "speaker": "assistant",
                "text": "刚看到外面的晚霞超好看",
                "at": "2026-12-02T10:15:00+00:00",
                "sent_ref": "sent_1",
                "part": {"sequence": 1, "part_count": 2},
            },
            {
                "speaker": "assistant",
                "text": "[图片]",
                "at": "2026-12-02T10:15:04+00:00",
                "sent_ref": "sent_1",
                "part": {"sequence": 2, "part_count": 2},
                "image_count": 1,
            },
        ]
        request = NS(conversation=NS(cid="conv-provider", updated_at=0), contexts=[])
        _sync_native_contact_history(request, prepared, {"before_input": before})

        # Verify AstrBot ContextTruncator & Anthropic consecutive merge if AstrBot runtime is available.
        try:
            from astrbot.core.agent.context.truncator import ContextTruncator
            from astrbot.core.agent.message import load_messages
            from astrbot.core.provider.sources.anthropic_source import ProviderAnthropic
        except ImportError:
            self.skipTest("astrbot runtime not installed in minimal CI environment")

        working = [*request.contexts, {"role": "user", "content": "拍得真好看！"}]
        msgs = load_messages(working)
        truncated = ContextTruncator().truncate_by_turns(msgs, keep_most_recent_turns=4)
        self.assertTrue(any("晚霞超好看" in str(m.content) for m in truncated))
        self.assertTrue(any("[图片]" in str(m.content) for m in truncated))

        merged = ProviderAnthropic._merge_consecutive_anthropic_messages(working)
        self.assertEqual(merged[0]["role"], "user")
        self.assertEqual(merged[1]["role"], "assistant")
        self.assertIn("晚霞超好看", json.dumps(merged[1], ensure_ascii=False))
        self.assertIn("[图片]", json.dumps(merged[1], ensure_ascii=False))

        # Verify Gemini does not pop(0) the anchored proactive ModelContent.
        try:
            from astrbot.core.provider.sources.gemini_source import ProviderGoogleGenAI
            from google.genai import types as genai_types
        except ImportError:
            return
        gemini = object.__new__(ProviderGoogleGenAI)
        contents = await gemini._prepare_conversation({"model": "gemini-2.5-pro", "messages": working})
        self.assertGreaterEqual(len(contents), 3)
        self.assertIsInstance(contents[0], genai_types.UserContent)
        self.assertIsInstance(contents[1], genai_types.ModelContent)
        model_text = "\n".join(getattr(p, "text", "") or "" for p in (contents[1].parts or ()))
        self.assertIn("晚霞超好看", model_text)
        self.assertIn("[图片]", model_text)


if __name__ == "__main__":
    unittest.main()
