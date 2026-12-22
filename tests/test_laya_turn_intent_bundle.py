"""Unit tests for single-pass Laya TurnIntentBundle routing and downstream consumers."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host import laya_client as laya_module
from astrbot_host.core_reply_closing import prepare_private_closing_decision
from astrbot_host.core_reply_decision import prepare_core_reply_decision
from astrbot_host.core_reply_image_prompt import (
    image_scene_context_requested,
    inject_core_image_prompt,
)
from astrbot_host.core_reply_perception import _asks_recalled_messages
from astrbot_host.core_reply_reaction_delivery import prepare_reaction_turn
from astrbot_host.core_reply_voice_authoring import is_text_only_request
from astrbot_host.external_memory import memory_read_request, prepare_external_memory
from astrbot_host.laya_client import LayaDecisionClient
from astrbot_host.relay_pending import add_task, mark_waiting_permission
from astrbot_host.relay_pending_events import (
    process_private_receipts,
    resolve_relay_permission_intent,
)
from astrbot_host.turn_intent_router import (
    TURN_INTENT_BUNDLE_EXTRA,
    get_event_turn_intent_bundle,
    prepare_turn_intent_bundle,
)
from companion_v2.conversation import busy_gate, private_closing
from companion_v2.conversation.media.output_settings import is_rule_image_request
from companion_v2.conversation.voice_reply import (
    VoiceReplyPolicy,
    eligible as voice_eligible,
    requested_voice_language,
    voice_policy_for_turn,
)
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.decision.turn_intent_bundle import (
    CORE_HEADS,
    TurnIntentBundle,
    coerce_turn_intent_bundle,
    compose_turn_intent_questions,
    has_hard_crisis_signal,
    parse_turn_intent_bundle,
    render_turn_intent_state,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.role_work.life import rest_gate
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 4, 2, 0, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def _choice_answers(values: dict[str, str]) -> dict[str, dict[str, dict[str, str]]]:
    return {
        "answers": {
            key: {"type": "choice", "choice": choice}
            for key, choice in values.items()
        }
    }


def _bundle(**kwargs) -> TurnIntentBundle:
    evaluated = kwargs.pop("evaluated_heads", None)
    scope_kind = kwargs.pop("scope_kind", "private")
    source = kwargs.pop("source", "laya_bundle")
    if evaluated is None:
        heads = list(CORE_HEADS)
        for key in (
            "sticker_pref_signal",
            "voice_lang",
            "wake_urgency",
            "private_closing_intent",
            "group_mood",
            "host_tool_hint",
            "reply_intent",
            "reply_style",
        ):
            if kwargs.get(key) is not None:
                heads.append(key)
        evaluated = tuple(heads)
    return TurnIntentBundle(
        source=source,
        scope_kind=scope_kind,
        evaluated_heads=evaluated,
        **kwargs,
    )


class BundleCompositionAndPurityTests(unittest.TestCase):
    def test_media_opt_out_is_distinct_from_an_ordinary_text_turn(self):
        questions = compose_turn_intent_questions(active_capabilities=("voice", "reactions"))
        options = questions["media_request"]["criteria"]
        self.assertIn("opt_out", options)
        self.assertNotIn("text_only", options)
        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag")
        for choice, text, expected in (
            ("none", "怎么都不发语音", "none"),
            ("opt_out", "现在不方便听，只发文字", "text_only"),
            ("voice", "用语音说给我听", "voice"),
        ):
            with self.subTest(choice=choice):
                bundle = parse_turn_intent_bundle(
                    _choice_answers({"media_request": choice, "sticker_pref_signal": "opt_out"}),
                    asked_questions=questions,
                )
                self.assertTrue(bundle.has_head("media_request"))
                self.assertEqual(bundle.media_request, expected)
                self.assertEqual(bundle.sticker_pref_signal, "opt_out")
                self.assertEqual(coerce_turn_intent_bundle(bundle.to_dict()), bundle)
                self.assertEqual(
                    voice_eligible(policy, input_text=text, kind="group", batch_id="v1", turn_intent_bundle=bundle),
                    expected != "text_only",
                )

    def test_recent_image_reference_is_conditional_and_round_trips(self):
        self.assertNotIn("group_image_reference", compose_turn_intent_questions(scope_kind="group"))
        self.assertNotIn("group_image_reference", compose_turn_intent_questions(has_recent_group_image=True))
        questions = compose_turn_intent_questions(scope_kind="group", has_recent_group_image=True)
        bundle = parse_turn_intent_bundle(
            _choice_answers({"group_image_reference": "recent_image"}),
            asked_questions=questions, scope_kind="group",
        )
        self.assertTrue(bundle.has_head("group_image_reference"))
        self.assertEqual(bundle.group_image_reference, "recent_image")
        self.assertEqual(coerce_turn_intent_bundle(bundle.to_dict()), bundle)

    def test_minimal_private_turn_includes_only_four_core_heads(self):
        questions = compose_turn_intent_questions(
            scope_kind="private",
            active_capabilities=(),
            rest_or_busy_active=False,
            prior_closing_active=False,
            has_recent_sticker=False,
            narrow_style_rules_present=False,
            pending_host_signals=(),
        )
        self.assertEqual(set(questions), set(CORE_HEADS))
        for name, spec in questions.items():
            self.assertEqual(spec["type"], "choice", name)
            self.assertTrue(spec["instructions"], name)
            self.assertTrue(spec["criteria"], name)

    def test_conditional_heads_toggle_strictly_with_active_features_and_state(self):
        # Enable voice + reactions only
        q_media = compose_turn_intent_questions(
            scope_kind="private",
            active_capabilities=("voice", "reactions"),
            rest_or_busy_active=False,
            prior_closing_active=False,
            has_recent_sticker=False,
            narrow_style_rules_present=False,
            pending_host_signals=(),
        )
        self.assertEqual(
            set(q_media),
            set(CORE_HEADS) | {"sticker_pref_signal", "voice_lang"},
        )
        # Explicit third-party quote guidance for sticker opt-out
        self.assertIn("他说别发表情包", q_media["sticker_pref_signal"]["instructions"])

        # Recent sticker alone enables sticker_pref_signal even without reactions capability listed
        q_recent = compose_turn_intent_questions(
            scope_kind="private",
            active_capabilities=(),
            has_recent_sticker=True,
        )
        self.assertIn("sticker_pref_signal", q_recent)
        self.assertNotIn("voice_lang", q_recent)

        # Rest/busy gate enables wake_urgency only when active
        q_rest = compose_turn_intent_questions(
            scope_kind="private",
            rest_or_busy_active=True,
        )
        self.assertIn("wake_urgency", q_rest)
        self.assertIn("急着买奶茶", q_rest["wake_urgency"]["instructions"])
        self.assertIn("我妈叫我别说话", q_rest["wake_urgency"]["instructions"])

        # Private closing head appears ONLY in private scope + prior_closing_active
        q_priv_close = compose_turn_intent_questions(
            scope_kind="private",
            prior_closing_active=True,
        )
        self.assertIn("private_closing_intent", q_priv_close)
        self.assertNotIn("group_mood", q_priv_close)

        q_group_close = compose_turn_intent_questions(
            scope_kind="group",
            prior_closing_active=True,
        )
        self.assertNotIn("private_closing_intent", q_group_close)
        self.assertIn("group_mood", q_group_close)

        # Narrow style rules add reply_intent + reply_style
        q_style = compose_turn_intent_questions(
            scope_kind="private",
            narrow_style_rules_present=True,
        )
        self.assertIn("reply_intent", q_style)
        self.assertIn("reply_style", q_style)

        # Host tool hint trims criteria strictly to active signals + none
        q_host = compose_turn_intent_questions(
            scope_kind="private",
            pending_host_signals=("relay_permission",),
        )
        self.assertIn("host_tool_hint", q_host)
        self.assertEqual(
            set(q_host["host_tool_hint"]["criteria"]),
            {"none", "relay_confirm", "relay_reject"},
        )
        self.assertNotIn("camera_peek", q_host["host_tool_hint"]["criteria"])
        self.assertNotIn("alarm_control", q_host["host_tool_hint"]["criteria"])

    def test_parse_and_coerce_strict_validation_with_safe_fallback(self):
        asked = compose_turn_intent_questions(
            scope_kind="private",
            active_capabilities=("voice", "reactions"),
            rest_or_busy_active=True,
            prior_closing_active=True,
            pending_host_signals=("relay_permission", "recall_query"),
        )
        raw = _choice_answers({
            "turn_posture": "playful",
            "media_request": "voice_sing",
            "turn_tone": "warm",
            "memory_recall_need": "deep",
            "sticker_pref_signal": "none",
            "voice_lang": "ja",
            "wake_urgency": "normal",
            "private_closing_intent": "continue",
            "host_tool_hint": "relay_reject",
        })
        bundle = parse_turn_intent_bundle(raw, asked_questions=asked, scope_kind="private")
        self.assertEqual(bundle.source, "laya_bundle")
        self.assertTrue(bundle.is_laya_bundle)
        self.assertEqual(bundle.turn_posture, "playful")
        self.assertEqual(bundle.media_request, "voice_sing")
        self.assertEqual(bundle.turn_tone, "warm")
        self.assertEqual(bundle.memory_recall_need, "deep")
        self.assertEqual(bundle.sticker_pref_signal, "none")
        self.assertEqual(bundle.voice_lang, "ja")
        self.assertEqual(bundle.wake_urgency, "normal")
        self.assertEqual(bundle.private_closing_intent, "continue")
        self.assertEqual(bundle.host_tool_hint, "relay_reject")
        self.assertTrue(bundle.has_head("host_tool_hint"))
        self.assertFalse(bundle.has_head("group_mood"))

        # Round-trip dict coercion and memory bridge payload
        restored = coerce_turn_intent_bundle(bundle.to_dict())
        self.assertEqual(restored, bundle)
        self.assertEqual(
            bundle.memory_bridge_payload(),
            {
                "schema": "turn_intent_bundle.v1",
                "source": "laya_bundle",
                "memory_recall_need": "deep",
                "temporal_recall_scope": "none",
                "turn_tone": "warm",
                "turn_posture": "playful",
            },
        )

        # Invalid choices are rejected cleanly; completely invalid payload -> fallback
        partial = parse_turn_intent_bundle(
            _choice_answers({"turn_posture": "INVALID_ENUM", "turn_tone": "warm"}),
            asked_questions=asked,
            scope_kind="private",
        )
        self.assertEqual(partial.source, "laya_bundle")
        self.assertFalse(partial.has_head("turn_posture"))
        self.assertTrue(partial.has_head("turn_tone"))
        self.assertEqual(partial.turn_posture, "casual")

        bad = parse_turn_intent_bundle({"answers": {"turn_posture": {"type": "choice", "choice": "bogus"}}})
        self.assertEqual(bad.source, "fallback")
        self.assertFalse(bad.is_laya_bundle)
        self.assertEqual(bad.evaluated_heads, ())

        empty = parse_turn_intent_bundle(None)
        self.assertEqual(empty.source, "fallback")

    def test_companion_v2_domain_modules_have_zero_host_or_astrbot_imports(self):
        domain_files = (
            ROOT / "companion_v2/decision/turn_intent_bundle.py",
            ROOT / "companion_v2/decision/service.py",
            ROOT / "companion_v2/decision/store.py",
            ROOT / "companion_v2/decision/prompt.py",
            ROOT / "companion_v2/decision/client.py",
            ROOT / "companion_v2/expression/reaction_preferences.py",
            ROOT / "companion_v2/conversation/media/output_settings.py",
            ROOT / "companion_v2/conversation/voice_reply.py",
            ROOT / "companion_v2/conversation/busy_gate.py",
            ROOT / "companion_v2/conversation/private_closing.py",
            ROOT / "companion_v2/role_work/life/rest_gate.py",
        )
        for path in domain_files:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertNotIn(top, {"astrbot", "astrbot_host"}, f"{path}:{node.lineno}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertNotIn(top, {"astrbot", "astrbot_host"}, f"{path}:{node.lineno}")


class AntiFalsePositiveConsumerTests(unittest.IsolatedAsyncioTestCase):
    def test_sticker_third_party_quote_never_opts_out_when_bundle_says_none(self):
        from companion_v2.expression.reaction_preferences import ReactionPreferences
        import sqlite3

        class _FakeStore:
            def __init__(self):
                self.conn = sqlite3.connect(":memory:")
                self.conn.row_factory = sqlite3.Row
                self.conn.executescript("""
                    CREATE TABLE reaction_inputs (owner TEXT, event_key TEXT, actor TEXT, received_at REAL, signal TEXT, PRIMARY KEY (owner, event_key));
                    CREATE TABLE reaction_preferences (owner TEXT, actor TEXT, auto_disabled INTEGER, PRIMARY KEY (owner, actor));
                    CREATE TABLE reaction_turns (batch TEXT, owner TEXT, actor TEXT, explicit_request INTEGER, PRIMARY KEY (batch, owner, actor));
                    CREATE TABLE reaction_deliveries (owner TEXT, actor TEXT, batch TEXT, id TEXT, delivered_at REAL, feedback_event TEXT, feedback_signal TEXT);
                    CREATE TABLE reaction_affinity (owner TEXT, actor TEXT, id TEXT, score INTEGER, positive_count INTEGER, negative_count INTEGER, PRIMARY KEY (owner, actor, id));
                """)

            def db(self):
                return self.conn

        store = _FakeStore()
        service = NS(
            store=store,
            app=NS(messages=None, now=lambda: NOW),
            check=lambda _ctx: None,
            owner=lambda _ctx: "owner-1",
        )
        prefs = ReactionPreferences(service)
        ctx = NS(
            key="ctx-1",
            scope=NS(key="scope-1"),
            actor=NS(principal=NS(native_account_id="u-1")),
        )

        # Bundle judges "他说别发表情包" as third-party quote -> sticker_pref_signal="none"
        bundle_none = _bundle(sticker_pref_signal="none", media_request="none")
        prefs.prepare_native(
            ctx, "turn-quote", event_id="ev-quote",
            text="他说别发表情包", at=NOW, turn_intent_bundle=bundle_none,
        )
        disabled, requested = prefs.state(ctx, "turn-quote")
        self.assertFalse(disabled, "Third-party quote must NOT opt out when Laya judged none")
        self.assertFalse(requested)

        # Indirect explicit request "配个搞笑图" honored via bundle even though regex misses it
        bundle_req = _bundle(sticker_pref_signal="explicit_request", media_request="sticker")
        prefs.prepare_native(
            ctx, "turn-req", event_id="ev-req",
            text="配个搞笑图", at=NOW, turn_intent_bundle=bundle_req,
        )
        disabled, requested = prefs.state(ctx, "turn-req")
        self.assertFalse(disabled)
        self.assertTrue(requested)

        # Genuine opt_out via bundle disables auto stickers
        bundle_out = _bundle(sticker_pref_signal="opt_out", media_request="none")
        prefs.prepare_native(
            ctx, "turn-out", event_id="ev-out",
            text="以后别给我发表情包了", at=NOW, turn_intent_bundle=bundle_out,
        )
        disabled, requested = prefs.state(ctx, "turn-out")
        self.assertTrue(disabled)
        self.assertFalse(requested)

        # Opt_in restores auto stickers
        bundle_in = _bundle(sticker_pref_signal="opt_in", media_request="none")
        prefs.prepare_native(
            ctx, "turn-in", event_id="ev-in",
            text="可以恢复发表情包啦", at=NOW, turn_intent_bundle=bundle_in,
        )
        disabled, _ = prefs.state(ctx, "turn-in")
        self.assertFalse(disabled)

        # prepare_reaction_turn respects text_only & distressed posture suppression
        semantic = NS(
            reaction_preferences=prefs,
            reaction_available=lambda _c, _t: True,
        )
        original = NS(event_id="ev-text-only", text="只发文字就好", at=NOW)
        self.assertFalse(
            prepare_reaction_turn(
                semantic, ctx, original, "turn-text-only",
                turn_intent_bundle=_bundle(media_request="text_only", sticker_pref_signal="none"),
            )
        )
        original_sad = NS(event_id="ev-sad", text="今天真的好崩溃", at=NOW)
        self.assertFalse(
            prepare_reaction_turn(
                semantic, ctx, original_sad, "turn-sad",
                turn_intent_bundle=_bundle(turn_posture="distressed", media_request="none", sticker_pref_signal="none"),
            )
        )

        # With no Laya result, only explicit model feedback can change the preference.
        prefs.prepare_native(ctx, "turn-offline-out", event_id="ev-off-out", text="别发表情包", at=NOW)
        self.assertEqual(prefs.state(ctx, "turn-offline-out"), (False, False))
        prefs.apply_authoritative_feedback(
            ctx, event_key="ev-off-out", at=NOW,
            user_feedback={"target": "sticker", "preference": "opt_out"},
        )
        self.assertEqual(prefs.state(ctx), (True, False))
        store.conn.close()

    def test_image_rule_prefilter_suppresses_bare_confirmations_when_bundle_says_none(self):
        bundle_none = _bundle(media_request="none")
        for text in ("继续", "好啊", "可以", "当然", "看看", "给我发一下", "帮我做一下", "别给我画大饼了"):
            self.assertFalse(is_rule_image_request(text), f"tightened offline rule must not match bare {text!r}")
            self.assertFalse(
                is_rule_image_request(text, turn_intent_bundle=bundle_none),
                f"bundle media_request=none must suppress {text!r}",
            )
        for text in ("再试试", "换个背景", "帮我画张图"):
            self.assertTrue(is_rule_image_request(text), f"offline baseline should match {text!r}")
            self.assertFalse(
                is_rule_image_request(text, turn_intent_bundle=bundle_none),
                f"bundle media_request=none must suppress false positive on {text!r}",
            )

        bundle_gen = _bundle(media_request="image_gen")
        bundle_edit = _bundle(media_request="image_edit")
        self.assertTrue(is_rule_image_request("来一张窗边晚霞", turn_intent_bundle=bundle_gen))
        self.assertTrue(is_rule_image_request("把背景换成海边", turn_intent_bundle=bundle_edit))

        # Host prompt & scene prefetch respect prepared["laya_turn_bundle"]
        session_none = NS(
            state={},
            prepared={"native_input": NS(text="继续", images=()), "laya_turn_bundle": bundle_none},
            application=NS(runtime=None, messages=NS(reference_materials=None)),
            context=NS(),
            image_locators=(),
        )
        self.assertFalse(image_scene_context_requested(session_none))

        req = NS(system_prompt="")
        offered = (NS(spec=NS(action="image.generate")),)
        values = {
            "allow_user_requests": True,
            "trigger_mode": "rules",
            "prompt_format": "traditional",
            "scene_presets_json": "[]",
        }
        inject_core_image_prompt(session_none, req, offered, values)
        self.assertEqual(session_none.state.get("_turn_notes", {}).get("image"), "")

        session_gen = NS(
            state={},
            prepared={"native_input": NS(text="给我画一只小猫", images=()), "laya_turn_bundle": bundle_gen},
            application=NS(runtime=None, messages=NS(reference_materials=None)),
            context=NS(),
            image_locators=(),
        )
        inject_core_image_prompt(session_gen, NS(system_prompt=""), offered, values)
        self.assertIn("已命中图片请求规则", session_gen.state["_turn_notes"]["image"])

    def test_text_only_bundle_overrides_non_slash_functional_image_command_while_keeping_slash_command(self):
        from astrbot_host.core_reply_image_delivery import offer_generated_images
        from astrbot_host.core_reply_image_prompt import is_effective_image_request
        from astrbot_host.functional_commands import (
            classify_functional_command,
            parse_functional_command,
        )
        from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA

        bundle_text_only = _bundle(media_request="text_only")
        non_slash_gen = parse_functional_command("陪伴画图 先别画，光文字聊聊吧", channel="private")
        self.assertIsNotNone(non_slash_gen)
        self.assertEqual(non_slash_gen.intent, "image_generate")
        self.assertFalse(non_slash_gen.is_slash)

        non_slash_edit = parse_functional_command("陪伴合照 别改图了纯文字说明", channel="private")
        self.assertIsNotNone(non_slash_edit)
        self.assertEqual(non_slash_edit.intent, "image_edit")
        self.assertFalse(non_slash_edit.is_slash)

        slash_gen = parse_functional_command("/陪伴画图 星空下的猫", channel="private")
        self.assertIsNotNone(slash_gen)
        self.assertEqual(slash_gen.intent, "image_generate")
        self.assertTrue(slash_gen.is_slash)

        slash_edit = parse_functional_command("/陪伴 合照 海边夕阳", channel="private")
        self.assertIsNotNone(slash_edit)
        self.assertEqual(slash_edit.intent, "image_edit")
        self.assertTrue(slash_edit.is_slash)

        # 1. text_only bundle overrides non-slash functional_command image intents across ALL gates.
        for cmd, raw_text in ((non_slash_gen, "陪伴画图 先别画，光文字聊聊吧"), (non_slash_edit, "陪伴合照 别改图了纯文字说明")):
            self.assertFalse(
                is_effective_image_request(raw_text, command=cmd, turn_intent_bundle=bundle_text_only)
            )
            sess = NS(
                state={"functional_command": cmd},
                prepared={"native_input": NS(text=raw_text, images=()), "laya_turn_bundle": bundle_text_only},
                application=NS(runtime=None, messages=NS(reference_materials=None)),
                context=NS(scope=NS(kind=ScopeKind.PRIVATE)),
                image_locators=(),
            )
            self.assertFalse(image_scene_context_requested(sess))
            offer_generated_images(sess, "image.generate", "call-1", ("art-1",))
            self.assertNotIn("_generated_image_delivery", sess.state)
            inject_core_image_prompt(
                sess,
                NS(system_prompt=""),
                (NS(spec=NS(action="image.generate")),),
                {"allow_user_requests": True, "trigger_mode": "rules", "prompt_format": "traditional", "scene_presets_json": "[]"},
            )
            self.assertEqual(sess.state.get("_turn_notes", {}).get("image"), "")

        # 2. Explicit "/" slash commands are STILL honored even when bundle says text_only!
        for cmd, raw_text in ((slash_gen, "/陪伴画图 星空下的猫"), (slash_edit, "/陪伴 合照 海边夕阳")):
            self.assertTrue(
                is_effective_image_request(raw_text, command=cmd, turn_intent_bundle=bundle_text_only)
            )
            sess_slash = NS(
                state={"functional_command": cmd},
                prepared={"native_input": NS(text=raw_text, images=()), "laya_turn_bundle": bundle_text_only},
                application=NS(runtime=None, messages=NS(reference_materials=None)),
                context=NS(scope=NS(kind=ScopeKind.PRIVATE)),
                image_locators=(),
            )
            offer_generated_images(sess_slash, "image.generate", "call-slash", ("art-slash",))
            self.assertIn("_generated_image_delivery", sess_slash.state)
            inject_core_image_prompt(
                sess_slash,
                NS(system_prompt=""),
                (NS(spec=NS(action="image.generate")),),
                {"allow_user_requests": True, "trigger_mode": "rules", "prompt_format": "traditional", "scene_presets_json": "[]"},
            )
            self.assertIn("已命中图片请求规则", sess_slash.state["_turn_notes"]["image"])

        # 3. Non-slash functional_command still works when bundle is absent or non-text_only.
        self.assertTrue(is_effective_image_request("陪伴画图 星空", command=non_slash_gen, turn_intent_bundle=None))
        self.assertTrue(is_effective_image_request("陪伴画图 星空", command=non_slash_gen, turn_intent_bundle=_bundle(media_request="none")))

        # 4. classify_functional_command also respects text_only for non-slash while keeping slash!
        ev_non_slash = NS(
            message_str="陪伴画图 不要画图用文字说",
            message_obj=NS(message_str="陪伴画图 不要画图用文字说", message=[]),
            get_extra=lambda k, d=None: bundle_text_only if k == TURN_INTENT_BUNDLE_EXTRA else d,
        )
        self.assertIsNone(classify_functional_command(ev_non_slash, channel="private"))
        ev_slash = NS(
            message_str="/陪伴画图 星空",
            message_obj=NS(message_str="/陪伴画图 星空", message=[]),
            get_extra=lambda k, d=None: bundle_text_only if k == TURN_INTENT_BUNDLE_EXTRA else d,
        )
        parsed_slash = classify_functional_command(ev_slash, channel="private")
        self.assertIsNotNone(parsed_slash)
        self.assertEqual(parsed_slash.intent, "image_generate")
        self.assertTrue(parsed_slash.is_slash)

    def test_voice_singing_and_language_anti_false_positives(self):
        policy = VoiceReplyPolicy(trigger_mode="request", generation_mode="model_tag", language="zh")

        # "你别给我唱双簧" must NOT trigger singing when bundle says media_request="none"
        bundle_none = _bundle(media_request="none", voice_lang="auto")
        self.assertFalse(
            voice_eligible(
                policy, input_text="你别给我唱双簧", kind="private", batch_id="b-1",
                allow_singing=True, turn_intent_bundle=bundle_none,
            )
        )
        # Genuine singing request via bundle triggers when allow_singing=True
        bundle_sing = _bundle(media_request="voice_sing", voice_lang="auto")
        self.assertTrue(
            voice_eligible(
                policy, input_text="唱首小星星听听", kind="private", batch_id="b-2",
                allow_singing=True, turn_intent_bundle=bundle_sing,
            )
        )
        self.assertFalse(
            voice_eligible(
                policy, input_text="唱首小星星听听", kind="private", batch_id="b-2",
                allow_singing=False, turn_intent_bundle=bundle_sing,
            )
        )

        # Turn-local language: "用英语讲的那个词啥意思" -> auto (keeps default zh)
        self.assertEqual(
            requested_voice_language("用英语讲的那个词啥意思", turn_intent_bundle=bundle_none),
            "",
        )
        # Dialect request "用大阪腔念一句" -> ja via bundle for legacy non-tag mode;
        # model_tag mode hands per-turn language switching to the speaking LLM instead.
        self.assertEqual(requested_voice_language("用大阪腔念一句"), "")
        bundle_ja = _bundle(media_request="voice", voice_lang="ja")
        self.assertEqual(requested_voice_language("用大阪腔念一句", turn_intent_bundle=bundle_ja), "ja")
        plain_policy = VoiceReplyPolicy(trigger_mode="request", generation_mode="plain", language="zh")
        turned_plain = voice_policy_for_turn(plain_policy, "用大阪腔念一句", turn_intent_bundle=bundle_ja)
        self.assertEqual(turned_plain.language, "ja")
        model_tag_ja = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag", language="ja")
        bundle_zh_misfire = _bundle(media_request="none", voice_lang="zh")
        self.assertEqual(
            voice_policy_for_turn(model_tag_ja, "从音源库放一首你的钢琴", turn_intent_bundle=bundle_zh_misfire).language,
            "ja",
        )
        self.assertEqual(
            voice_policy_for_turn(model_tag_ja, "怎么说中文了？？？", turn_intent_bundle=bundle_zh_misfire).language,
            "ja",
        )

        # text_only suppresses even trigger_mode="always"
        always_policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag")
        bundle_text = _bundle(media_request="text_only", voice_lang="auto")
        self.assertFalse(
            voice_eligible(
                always_policy, input_text="现在不方便听语音", kind="private",
                batch_id="b-3", turn_intent_bundle=bundle_text,
            )
        )
        self.assertTrue(is_text_only_request("现在不方便听语音", turn_intent_bundle=bundle_text))
        self.assertFalse(is_text_only_request("只发文字", turn_intent_bundle=bundle_ja))

    def test_rest_and_busy_gates_consume_wake_urgency_and_preserve_hard_crisis_override(self):
        rest_settings = rest_gate.Settings.from_values({
            **rest_gate.DEFAULTS,
            "enable_rest_reply_simulation": True,
            "rest_reply_mode": "probability",
            "rest_reply_probability": 0,
            "rest_reply_llm_threshold": 65,
        })
        sleeping = {"resting": True, "reason": "sleep_window", "sleep": "s-1", "until_seconds": 600.0}
        bundle_normal = _bundle(wake_urgency="normal")
        bundle_quiet = _bundle(wake_urgency="quiet_respect")
        bundle_urgent = _bundle(wake_urgency="urgent")

        # Anti-false-positive: "今天急着买奶茶" & "轻轻摔了一下没事" do NOT wake sleeping bot!
        self.assertEqual(rest_gate.boundary_score("今天急着买奶茶"), (0, "normal"))  # Fail-Open without zombie regex
        self.assertEqual(rest_gate.boundary_score("今天急着买奶茶", turn_intent_bundle=bundle_normal), (0, "laya_normal"))
        decision_tea = rest_gate.judgement(
            rest_settings, now=NOW, sleep=sleeping, text="今天急着买奶茶", turn_intent_bundle=bundle_normal,
        )
        self.assertEqual(decision_tea["action"], "hold")

        # Anti-false-positive: "我妈叫我别说话" does NOT score -100 quiet_respect!
        self.assertEqual(rest_gate.boundary_score("我妈叫我别说话"), (0, "normal"))
        self.assertEqual(rest_gate.boundary_score("我妈叫我别说话", turn_intent_bundle=bundle_normal), (0, "laya_normal"))

        # Genuine quiet_respect holds even when probability=100
        always_wake_settings = rest_gate.Settings.from_values({
            **rest_gate.DEFAULTS,
            "enable_rest_reply_simulation": True,
            "rest_reply_probability": 100,
        })
        decision_quiet = rest_gate.judgement(
            always_wake_settings, now=NOW, sleep=sleeping, text="你继续睡别回我", turn_intent_bundle=bundle_quiet,
        )
        self.assertEqual(decision_quiet["action"], "hold")
        self.assertEqual(decision_quiet["reason"], "laya_quiet_respect")

        # Genuine urgent wakes sleeping bot even when probability=0
        decision_urgent = rest_gate.judgement(
            rest_settings, now=NOW, sleep=sleeping, text="突然发烧到39度了", turn_intent_bundle=bundle_urgent,
        )
        self.assertEqual(decision_urgent["action"], "reply")
        self.assertEqual(decision_urgent["reason"], "laya_wake_urgent")

        # IRONCLAD HARD SAFETY CRISIS OVERRIDE: wakes sleeping bot EVEN IF bundle says normal or quiet_respect
        # AND even if rest_reply_llm_threshold == 0!
        strict_settings = rest_gate.Settings.from_values({
            **rest_gate.DEFAULTS,
            "enable_rest_reply_simulation": True,
            "rest_reply_probability": 0,
            "rest_reply_llm_threshold": 0,
        })
        for crisis_text in ("我不想活了", "我想自杀", "I want to kill myself"):
            self.assertTrue(has_hard_crisis_signal(crisis_text))
            for misleading_bundle in (bundle_normal, bundle_quiet):
                score, reason = rest_gate.boundary_score(crisis_text, turn_intent_bundle=misleading_bundle)
                self.assertEqual((score, reason), (100, "hard_safety_crisis"))
                woken = rest_gate.judgement(
                    strict_settings, now=NOW, sleep=sleeping, text=crisis_text,
                    turn_intent_bundle=misleading_bundle,
                )
                self.assertEqual(woken["action"], "reply")
                self.assertEqual(woken["reason"], "hard_safety_crisis")

        # Busy gate: "今天急着买奶茶" (if keyword matched) or "现在就回家" respects bundle=normal,
        # while hard crisis + slash commands ALWAYS bypass!
        busy_settings = busy_gate.Settings.from_values({
            **busy_gate.DEFAULTS,
            "busy_reply_gate_enabled": True,
            "busy_reply_min_delay_seconds": 60,
            "busy_reply_max_delay_seconds": 60,
        })
        active_busy = {"busy": True, "reason": "schedule_keyword", "until": NOW + timedelta(minutes=30), "schedule": "开会"}
        self.assertEqual(busy_gate.bypass_reason("现在就回家", settings=busy_settings, turn_intent_bundle=bundle_normal), "")
        self.assertEqual(
            busy_gate.defer_seconds(busy_settings, now=NOW, busy=active_busy, text="现在就回家", turn_intent_bundle=bundle_normal),
            60.0,
        )
        self.assertEqual(
            busy_gate.bypass_reason("我不想活了", settings=busy_settings, turn_intent_bundle=bundle_normal),
            "hard_safety_crisis",
        )
        self.assertEqual(
            busy_gate.defer_seconds(busy_settings, now=NOW, busy=active_busy, text="我不想活了", turn_intent_bundle=bundle_normal),
            0.0,
        )
        self.assertEqual(
            busy_gate.bypass_reason("/状态", settings=busy_settings, turn_intent_bundle=bundle_normal),
            "command",
        )
        self.assertEqual(
            busy_gate.bypass_reason("有急事找你", settings=busy_settings, turn_intent_bundle=bundle_urgent),
            "laya_wake_urgent",
        )

    def test_private_closing_consumes_bundle_with_zero_extra_calls(self):
        settings = private_closing.Settings(enabled=True, window_seconds=1800, prompt_enabled=True)
        dialogue = [
            {"speaker": "user", "text": "那我先睡啦，晚安", "at": (NOW - timedelta(seconds=60)).isoformat()},
            {"speaker": "assistant", "text": "晚安，好好休息呀", "at": (NOW - timedelta(seconds=30)).isoformat()},
        ]

        # "晚安玛卡巴卡，对了明天几点" -> continue -> MUST reply
        res_cont = private_closing.closing_decision(
            settings, dialogue, current_text="晚安玛卡巴卡，对了明天几点", at=NOW,
            turn_intent_bundle=_bundle(private_closing_intent="continue"),
        )
        self.assertFalse(res_cont["suppress_reply"])
        self.assertEqual(res_cont["reason"], "laya_bundle_continue")

        # Colloquial closing -> closing -> suppresses cleanly without regex miss
        res_close = private_closing.closing_decision(
            settings, dialogue, current_text="那我滚去睡觉喽哈哈", at=NOW,
            turn_intent_bundle=_bundle(private_closing_intent="closing"),
        )
        self.assertTrue(res_close["suppress_reply"])
        self.assertEqual(res_close["action"], "silent")
        self.assertEqual(res_close["reason"], "laya_bundle_role_already_closed")

        # Playful goodnight -> allows light reply
        res_play = private_closing.closing_decision(
            settings, dialogue, current_text="去睡吧哈哈", at=NOW,
            turn_intent_bundle=_bundle(private_closing_intent="playful_goodnight"),
        )
        self.assertFalse(res_play["suppress_reply"])
        self.assertEqual(res_play["reason"], "laya_bundle_playful_goodnight")

        # Offline without bundle or prototype router Fails Open (no zombie Chinese regexes)
        res_offline = private_closing.closing_decision(
            settings, dialogue, current_text="晚安", at=NOW,
        )
        self.assertFalse(res_offline["suppress_reply"])
        self.assertEqual(res_offline["reason"], "not_a_closing")

        # Offline with zero-LLM SemanticPrototypeRouter + <pc_closing/> suppresses cleanly
        from companion_v2.decision.prototype_router import (
            OFFLINE_PRIVATE_CLOSING_ROUTES,
            SemanticPrototypeRouter,
        )
        proto_router = SemanticPrototypeRouter(
            routes=OFFLINE_PRIVATE_CLOSING_ROUTES,
            centroids={"closing": [1.0, 0.0, 0.0], "playful_goodnight": [0.0, 1.0, 0.0], "continue": [0.0, 0.0, 1.0]},
            threshold=0.62,
        )
        tagged_dialogue = [
            dialogue[0],
            {**dialogue[1], "closing_tag": True},
        ]
        res_proto = private_closing.closing_decision(
            settings, tagged_dialogue, current_text="晚安", at=NOW,
            prototype_router=proto_router, query_vector=[0.99, 0.0, 0.0],
        )
        self.assertTrue(res_proto["suppress_reply"])
        self.assertEqual(res_proto["reason"], "role_already_closed")

    async def test_relay_permission_and_recall_query_consume_host_tool_hint(self):
        # "可以啊但不要转告他" -> bundle host_tool_hint="relay_reject" -> (False, True), NEVER both!
        bundle_reject = _bundle(host_tool_hint="relay_reject")
        self.assertEqual(
            resolve_relay_permission_intent("可以啊但不要转告他", turn_intent_bundle=bundle_reject),
            (False, True),
        )
        bundle_confirm = _bundle(host_tool_hint="relay_confirm")
        self.assertEqual(
            resolve_relay_permission_intent("好的帮我带回去吧", turn_intent_bundle=bundle_confirm),
            (True, False),
        )
        # Even offline fallback enforces mutual exclusion (rejected wins over confirmed)
        self.assertEqual(
            resolve_relay_permission_intent("可以啊但不要转告他"),
            (False, True),
        )
        self.assertEqual(resolve_relay_permission_intent("可以！"), (True, False))
        self.assertEqual(resolve_relay_permission_intent("你是想转告给谁？"), (False, False))
        self.assertEqual(resolve_relay_permission_intent("刚才他说「可以」"), (False, False))

        # End-to-end process_private_receipts honors bundle attached on event
        with TemporaryDirectory(prefix="pc-pr57-relay-") as directory:
            runtime = StorageRuntime.open(data_root=Path(directory) / "rt", installation_id="relay-test")
            try:
                task_id = add_task(runtime, {
                    "kind": "private_receipt",
                    "state": "waiting_reply",
                    "target_user_id": "u-target",
                    "source_kind": "private",
                    "source_id": "u-origin",
                    "question": "晚上来不来",
                    "confirm_before_report": True,
                    "expires_at": NOW.timestamp() + 360000000,
                })
                mark_waiting_permission(runtime, task_id, "我再看看")
                sent_calls = []

                async def fake_send_private(*args, **kwargs):
                    sent_calls.append((args, kwargs))
                    return {"state": "delivered"}

                event = NS(
                    message_str="可以啊但不要转告他",
                    get_extra=lambda k: bundle_reject if k == TURN_INTENT_BUNDLE_EXTRA else None,
                    bot=None,
                    platform_meta=NS(name="onebot"),
                )
                controller = NS(runtime=runtime, native_types=None, session=None)
                target = NS(platform_id="p1", account_id="bot1", participant_id="u-target")
                with patch("astrbot_host.relay_pending_events._send_private", side_effect=fake_send_private):
                    await process_private_receipts(controller, event, target)
                self.assertEqual(sent_calls, [], "relay_reject must NOT report receipt")
                from astrbot_host.relay_pending import _read as _read_pending
                self.assertEqual(_read_pending(runtime)["tasks"][task_id]["state"], "declined")
            finally:
                runtime.close()

        # Recall query sniffer: "刚才谁把代码撤回了" -> host_tool_hint="none" -> False!
        self.assertTrue(_asks_recalled_messages("刚才谁把代码撤回了"))  # offline regex baseline
        self.assertFalse(
            _asks_recalled_messages("刚才谁把代码撤回了", turn_intent_bundle=_bundle(host_tool_hint="none"))
        )
        self.assertTrue(
            _asks_recalled_messages("刚才谁把消息撤回了", turn_intent_bundle=_bundle(host_tool_hint="recall_query"))
        )


class SinglePassRouterAndClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_client_classify_questions_works_across_remote_jev_workers_ai_and_local(self):
        questions = compose_turn_intent_questions(scope_kind="private")
        model_state = render_turn_intent_state(
            {"scope_kind": "private", "message_kind": "text", "user_text": "继续"},
            questions,
        )
        expected_answers = _choice_answers({
            "turn_posture": "casual",
            "media_request": "none",
            "turn_tone": "neutral",
            "memory_recall_need": "none",
        })

        class _Resp:
            def __init__(self, body: bytes):
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, _limit):
                return self._body

        for mode, endpoint in (
            ("remote", "https://laya.test/v1/systemone"),
            ("jev", "https://gateway.test/v1/chat/completions"),
            ("workers_ai", "https://api.cloudflare.com/client/v4/accounts/acc-1/ai/run"),
        ):
            def fake_urlopen(req, timeout=0, _mode=mode):
                if _mode == "jev":
                    payload = {"choices": [{"message": {"content": json.dumps(expected_answers)}}]}
                elif _mode == "workers_ai":
                    payload = {"success": True, "result": expected_answers}
                else:
                    payload = expected_answers
                return _Resp(json.dumps(payload).encode("utf-8"))

            with patch.object(laya_module, "urlopen", side_effect=fake_urlopen):
                client = LayaDecisionClient(mode=mode, endpoint=endpoint)
                result = await client.classify_questions(model_state, questions, timeout_seconds=5.0)
                bundle = parse_turn_intent_bundle(result, asked_questions=questions)
                self.assertTrue(bundle.is_laya_bundle, mode)
                self.assertEqual(bundle.media_request, "none", mode)

        # Local mode
        with (
            patch.object(laya_module, "_cuda_available", return_value=True),
            patch.object(laya_module, "_local_predict", return_value=expected_answers) as mock_local,
        ):
            local_client = LayaDecisionClient(mode="local")
            result = await local_client.classify_questions(model_state, questions)
            mock_local.assert_called_once()
            bundle = parse_turn_intent_bundle(result, asked_questions=questions)
            self.assertEqual(bundle.memory_recall_need, "none")

    async def test_single_pass_router_zero_duplicate_calls_and_group_decision_reuse(self):
        with TemporaryDirectory(prefix="pc-pr57-router-") as directory:
            root = Path(directory)
            runtime = StorageRuntime.open(data_root=root / "rt", installation_id="router-test")
            try:
                store = LayaSettingsStore(root / "cfg")
                store.update(store.raw()["revision"], {
                    "enabled": True,
                    "turn_intent_bundle_enabled": True,
                })
                self.assertTrue(store.read()["turn_intent_bundle_enabled"])

                call_log = []

                def fake_local_predict(state, questions):
                    call_log.append((json.loads(state), dict(questions)))
                    return _choice_answers({
                        "turn_posture": "playful",
                        "media_request": "none",
                        "turn_tone": "playful",
                        "memory_recall_need": "light",
                        "group_mood": "playful_tease",
                        "turn_state": "complete",
                        "action": "reply",
                        "reply_intent": "acknowledge",
                        "reply_style": "playful",
                        "reply_form": "text",
                        "segment_mode": "single",
                        "tool_need": "none",
                    })

                service = LayaDecisionService(
                    store, runtime=runtime, origin_key="group:1", client_factory=LayaDecisionClient,
                )
                prepared = {"channel": "group", "turn_id": "t-1", "text": "笑死我真的生气了"}
                extras = {}
                event = NS(
                    message_str="笑死我真的生气了",
                    set_extra=lambda k, v: extras.__setitem__(k, v),
                    get_extra=lambda k: extras.get(k),
                )

                with (
                    patch.object(laya_module, "_cuda_available", return_value=True),
                    patch.object(laya_module, "_local_predict", side_effect=fake_local_predict),
                ):
                    bundle1 = await prepare_turn_intent_bundle(
                        event=event,
                        prepared=prepared,
                        scope_kind="group",
                        user_text="笑死我真的生气了",
                        service=service,
                        include_group_decision=True,
                    )
                    self.assertIsNotNone(bundle1)
                    self.assertEqual(bundle1.group_mood, "playful_tease")
                    self.assertEqual(len(call_log), 1)
                    self.assertIs(get_event_turn_intent_bundle(event), bundle1)
                    self.assertIn("_laya_bundle_decision", prepared)

                    # Re-calling prepare_turn_intent_bundle with populated prepared -> 0 extra calls!
                    bundle2 = await prepare_turn_intent_bundle(
                        event=event,
                        prepared=prepared,
                        scope_kind="group",
                        user_text="笑死我真的生气了",
                        service=service,
                        include_group_decision=True,
                    )
                    self.assertIs(bundle2, bundle1)
                    self.assertEqual(len(call_log), 1)

                    # Downstream prepare_core_reply_decision reuses _laya_bundle_decision -> 0 extra calls!
                    app = NS(laya_decision_resolver=lambda _ctx: service)
                    decision = await prepare_core_reply_decision(event, prepared, application=app)
                    self.assertEqual(decision["status"], "ok")
                    self.assertEqual(decision["applied_decision"]["action"], "reply")
                    self.assertEqual(len(call_log), 1, "Must NOT make a second Laya call!")
            finally:
                runtime.close()

    async def test_graceful_none_when_disabled_opted_out_rules_only_or_timeout(self):
        with TemporaryDirectory(prefix="pc-pr57-fallback-") as directory:
            root = Path(directory)
            # 1. Disabled Laya -> None, 0 calls
            store = LayaSettingsStore(root / "disabled")
            service = LayaDecisionService(store, client_factory=LayaDecisionClient)
            self.assertIsNone(
                await prepare_turn_intent_bundle(scope_kind="private", user_text="继续", service=service)
            )

            # 2. Enabled Laya defaults to turn_intent_bundle_enabled=True; explicitly disabling opts out -> None, 0 calls
            self.assertTrue(store.read()["turn_intent_bundle_enabled"])
            store.update(store.raw()["revision"], {"enabled": True, "turn_intent_bundle_enabled": False})
            self.assertIsNone(
                await prepare_turn_intent_bundle(scope_kind="private", user_text="继续", service=service)
            )

            # 3. rules_only mode -> None, 0 calls
            rules_only_service = NS(
                store=NS(raw=lambda: {"enabled": True, "mode": "rules_only", "turn_intent_bundle_enabled": True}),
                classify_questions=AsyncMock(side_effect=AssertionError("rules_only must not call Laya")),
            )
            self.assertIsNone(
                await prepare_turn_intent_bundle(scope_kind="private", user_text="继续", service=rules_only_service)
            )
            rules_only_service.classify_questions.assert_not_awaited()

            # 4. Timeout / transport error -> gracefully returns None, never raises
            async def slow_classify(*_args, **_kwargs):
                await asyncio.sleep(5)
                return {"status": "ok", "answers": {}}

            slow_client = NS(classify_questions=slow_classify)
            self.assertIsNone(
                await prepare_turn_intent_bundle(
                    scope_kind="private", user_text="继续", client=slow_client, timeout_seconds=0.02,
                )
            )

            failing_client = NS(
                classify_questions=AsyncMock(side_effect=LayaClientError("laya_transport_failed", "down"))
            )
            self.assertIsNone(
                await prepare_turn_intent_bundle(
                    scope_kind="private", user_text="继续", client=failing_client,
                )
            )

    def test_external_memory_request_forwards_bundle_payload_only_when_active(self):
        from dataclasses import dataclass as _dc

        @_dc(frozen=True)
        class _Audience:
            scope: ScopeRef
            recipients: tuple[SubjectRef, ...]

        scope = ScopeRef("inst-1", "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1")
        user_subj = SubjectRef("inst-1", SubjectKind.HUMAN, "u-1")
        role_subj = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
        ctx = NS(
            scope=scope,
            actor=NS(
                subject=user_subj,
                principal={"platform": "onebot", "native_account_id": "u-1"},
            ),
            audience=_Audience(scope=scope, recipients=(user_subj,)),
            role_binding=NS(role=role_subj, revision=1),
            key="ctx-mem",
        )
        # Without bundle -> legacy payload shape unchanged
        plain_req = memory_read_request(ctx, purpose="recall", query="今天好累")
        self.assertNotIn("laya_turn_bundle", plain_req)

        # With active Laya bundle -> forwards memory_recall_need + turn_tone + turn_posture
        bundle = _bundle(memory_recall_need="deep", turn_tone="stressed", turn_posture="serious")
        bundled_req = memory_read_request(ctx, purpose="recall", query="你还记得上次约定吗", turn_intent_bundle=bundle)
        self.assertEqual(bundled_req["laya_turn_bundle"]["memory_recall_need"], "deep")
        self.assertEqual(bundled_req["laya_turn_bundle"]["turn_tone"], "stressed")
        self.assertEqual(bundled_req["laya_turn_bundle"]["turn_posture"], "serious")

        # Fallback bundle is NOT forwarded as authoritative Laya bundle
        fb_req = memory_read_request(ctx, purpose="recall", query="你好", turn_intent_bundle=TurnIntentBundle.fallback())
        self.assertNotIn("laya_turn_bundle", fb_req)


from tests.group_host_support import GroupFixture as _GroupFixture


class MultiSessionSinglePassIntegrationTests(_GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def test_prepare_core_reply_runs_single_pass_bundle_and_shares_to_memory_and_consumers(self):
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        self.controller = self.make_controller()
        app = await self.start_host()
        store = LayaSettingsStore(self.controller.data_root)
        store.update(store.raw()["revision"], {
            "enabled": True,
            "turn_intent_bundle_enabled": True,
        })

        def resolver(context):
            return LayaDecisionService(
                store,
                runtime=app.runtime,
                origin_key=context.key,
                scope=context.scope,
                client_factory=LayaDecisionClient,
            )

        app.attach_laya_decision(resolver)

        memory_requests = []
        plugin_marker = object()
        self.native.get_all_stars = lambda: [NS(star_cls=plugin_marker, activated=True)]
        api = UnifiedCompanionExtensionAPI(self.controller)
        token = api.register_memory_provider(
            "external_mem_test",
            plugin=plugin_marker,
            read=lambda req: (memory_requests.append(dict(req)), {"items": [{"content": "上周约好看电影"}]})[1],
            handles_model_memory=False,
        )
        self.addCleanup(lambda: api.unregister_memory_provider(token))

        laya_calls = []

        def fake_predict(state, questions):
            laya_calls.append((json.loads(state), dict(questions)))
            return _choice_answers({
                "turn_posture": "playful",
                "media_request": "none",
                "turn_tone": "warm",
                "memory_recall_need": "deep",
                "sticker_pref_signal": "none",
                "voice_lang": "ja",
            })

        event = self.event(identifier="single-pass-e2e", text="他说别发表情包，对了用大阪腔念一句")
        target = self.controller.settings.target("first")
        with (
            patch.object(laya_module, "_cuda_available", return_value=True),
            patch.object(laya_module, "_local_predict", side_effect=fake_predict),
        ):
            prepared = (await self.controller.prepare_core_reply(event, target)).unwrap()
            # Prepare closing consumes prepared["laya_turn_bundle"] with 0 extra Laya calls
            closing = prepare_private_closing_decision(
                event, prepared, application=app, now=self.clock.now,
            )

        self.assertEqual(len(laya_calls), 1, "Single-pass entry must invoke Laya exactly once")
        bundle = prepared.get("laya_turn_bundle")
        self.assertIsInstance(bundle, TurnIntentBundle)
        self.assertEqual(bundle.source, "laya_bundle")
        self.assertEqual(bundle.memory_recall_need, "deep")
        self.assertEqual(bundle.turn_tone, "warm")
        self.assertEqual(bundle.sticker_pref_signal, "none")

        # External memory received shared bundle payload
        self.assertEqual(len(memory_requests), 1)
        self.assertEqual(memory_requests[0]["laya_turn_bundle"]["memory_recall_need"], "deep")
        self.assertEqual(memory_requests[0]["laya_turn_bundle"]["turn_tone"], "warm")

        # Reaction preference did NOT falsely opt out on "他说别发表情包"
        semantic = getattr(app.tools, "semantic", None)
        if semantic is not None:
            disabled, _ = semantic.reaction_preferences.state(prepared["context"], prepared["turn_id"])
            self.assertFalse(disabled)

        # Closing guard did not fire an extra Laya call
        self.assertEqual(closing["status"], "ok")
        self.assertEqual(len(laya_calls), 1)

        # Turning off turn_intent_bundle_enabled restores 0-call offline path cleanly
        store.update(store.raw()["revision"], {"turn_intent_bundle_enabled": False})
        event2 = self.event(identifier="offline-fallback-e2e", text="继续")
        with (
            patch.object(laya_module, "_cuda_available", return_value=True),
            patch.object(laya_module, "_local_predict", side_effect=fake_predict),
        ):
            prepared2 = (await self.controller.prepare_core_reply(event2, target)).unwrap()
        self.assertEqual(len(laya_calls), 1)
        self.assertIsNone(prepared2.get("laya_turn_bundle"))


if __name__ == "__main__":
    unittest.main()
