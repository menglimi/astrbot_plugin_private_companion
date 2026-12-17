"""Layer 2 quoted image self-healing tests (5/5 scenarios + security/isolation)."""

from __future__ import annotations

import base64
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root as _isolated_root  # noqa: F401
from astrbot.core.message.components import Image, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain
from PIL import Image as PILImage

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
from astrbot_host.core_reply_media import (
    _BOT_OUTBOUND_IMAGE_CACHE,
    _REACTION_MD5_CACHE,
    _QuotedImages,
    clear_session_bot_sent_images,
    find_session_bot_sent_image_by_md5,
    find_session_outbound_image_by_md5,
    find_session_reaction_image_by_md5,
    frozen_image_locators,
    record_outbound_bot_images,
    repair_quoted_bot_generated_images,
    repair_quoted_images_for_core_llm,
)
from astrbot_host.core_reply_media_delivery import _OneBotEmojiImage
from astrbot_host.core_reply_tools import inject_core_reply_tools
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    GROUP as OUTPUT_GROUP,
    ImageOutputConfigurationOwner,
    configuration_fields as output_fields,
)
from companion_v2.conversation.recalls import MessageRecall
from companion_v2.execution.models import TaskContext, TaskError, require
from companion_v2.expression.reaction_preferences import ReactionPreferences
from companion_v2.expression.semantic_service import SemanticService
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SubjectKind, SubjectRef
from companion_v2.identity_policy.group_audience import group_audience
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.storage.semantic import SemanticStore
from tests import test_core_reply_images as image_support
from tests.native_image_support import NativeImageFixture
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE


def _make_image_bytes(fmt: str = "PNG", *, color=(220, 40, 40), size=(32, 32)) -> bytes:
    buf = io.BytesIO()
    if fmt.upper() == "GIF":
        f1 = PILImage.new("RGB", size, color)
        f2 = PILImage.new("RGB", size, (color[2], color[0], color[1]))
        f1.save(buf, format="GIF", save_all=True, append_images=[f2], duration=100, loop=0)
    else:
        img = PILImage.new("RGB", size, color)
        img.save(buf, format=fmt.upper())
    return buf.getvalue()


class QuotedImage4TierRecoveryTests(NativeImageFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    call = image_support.CoreReplyImagesTests.call
    result = image_support.CoreReplyImagesTests.result

    def setUp(self):
        super().setUp()
        _BOT_OUTBOUND_IMAGE_CACHE.clear()
        _REACTION_MD5_CACHE.clear()
        self.native_registry = self.create_image_port(self.root.parent / "image-native-v2", self.clock.now)
        self.native_registry._default_handlers = True
        self.providers = tuple(replace(provider, capabilities=("text", "tools", "image")) for provider in self.providers)
        self.sender = replace(self.sender, supports_images=True)
        self.package = self.native_registry.declarations()[0].descriptor.package
        self.capabilities = CapabilityRepository(self.runtime)
        require(self.capabilities.register_descriptor(self.package, registered_at=NOW))
        require(self.capabilities.acquire(
            extension_id=self.package.extension_id, package_id=self.package.package_id,
            package_version=self.package.package_version, expected_revision=0, observed_at=NOW,
        ))
        require(self.capabilities.set_role_enabled(
            extension_id=self.package.extension_id, role=self.window.role,
            bot_id=SCOPE.bot_id, enabled=True, expected_revision=0, observed_at=NOW,
        ))
        self.private_scope = replace(
            SCOPE, account_id="100", native_scope_id="200", session_id="200", conversation_id="conv-test-priv",
        )
        self.group_scope = replace(
            SCOPE, kind=ScopeKind.GROUP, account_id="100", native_scope_id="88015",
            session_id="88015", conversation_id="conv-test-grp",
        )
        numeric_principal = replace(self.important.principal, native_account_id="200", account_id="100")
        self.identity.bind(
            binding_id="test-numeric-bind", principal=numeric_principal, subject=self.important.subject,
            valid_from=NOW, expected_revision=self.identity.revision,
        )
        self.numeric_actor = require(self.identity.resolve_authenticated(numeric_principal, observed_at=NOW))
        self.personas.register_route(
            ConversationRoute(self.private_scope, user=self.important.subject), observed_at=NOW,
        )
        self.personas.register_route(
            ConversationRoute(self.group_scope, group_id=self.group_scope.native_scope_id), observed_at=NOW,
        )
        for scope in (SCOPE, self.private_scope, self.group_scope):
            for action in ("text", "conversation.reply", "extension.tool.invoke"):
                self.grant(self.numeric_actor, scope, action)
            for capability in self.package.capabilities:
                require(self.capabilities.set_authorization(
                    extension_id=self.package.extension_id, capability_id=capability,
                    subject=self.important.subject, scope=scope, state=CapabilityAuthorizationState.ACTIVE,
                    expected_revision=0, observed_at=NOW,
                ))

        # Second peer for cross-session isolation tests (same role, different private peer).
        self.other_scope = replace(
            self.private_scope, native_scope_id="999", session_id="999", conversation_id="conv-test-other",
        )
        self.other_subject = SubjectRef(self.other_scope.installation_id, SubjectKind.HUMAN, "test-other-peer")
        other_principal = replace(self.numeric_actor.principal, native_account_id="999")
        self.identity.bind(
            binding_id="test-other-bind", principal=other_principal, subject=self.other_subject,
            valid_from=NOW, expected_revision=self.identity.revision,
        )
        self.policy.set_tier(
            self.other_subject, AuthorizationTier.STANDARD,
            expected_revision=self.policy.revision, observed_at=NOW,
        )
        self.personas.register_route(
            ConversationRoute(self.other_scope, user=self.other_subject), observed_at=NOW,
        )
        self.other_actor = require(self.identity.resolve_authenticated(other_principal, observed_at=NOW))
        self.other_role = require(self.identity.resolve_role(self.other_scope, observed_at=NOW))
        self.other_context = TaskContext(
            self.other_actor, self.other_role, AudienceRef(self.other_scope, (self.other_subject,)),
        )

        # Second group member in the SAME group (for group sticker quote by another member).
        self.group_bob_subject = SubjectRef(self.group_scope.installation_id, SubjectKind.HUMAN, "test-group-bob")
        bob_principal = replace(self.numeric_actor.principal, native_account_id="300")
        self.identity.bind(
            binding_id="test-bob-bind", principal=bob_principal, subject=self.group_bob_subject,
            valid_from=NOW, expected_revision=self.identity.revision,
        )
        self.policy.set_tier(
            self.group_bob_subject, AuthorizationTier.STANDARD,
            expected_revision=self.policy.revision, observed_at=NOW,
        )
        self.bob_actor = require(self.identity.resolve_authenticated(bob_principal, observed_at=NOW))
        self.tracked_temp_files: list[Path] = []

    def tearDown(self):
        for p in self.tracked_temp_files:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        if getattr(self, "semantic_store", None) is not None:
            self.semantic_store.close()
        _BOT_OUTBOUND_IMAGE_CACHE.clear()
        _REACTION_MD5_CACHE.clear()
        super().tearDown()

    async def asyncSetUp(self):
        await image_support.CoreReplyImagesTests.asyncSetUp(self)
        semantic_root = self.root / "semantic-data"
        semantic_root.mkdir(parents=True, exist_ok=True)
        self.semantic_store = SemanticStore(semantic_root, persistent_reader=True)
        self.app.tools.semantic = NS(
            store=self.semantic_store,
            owner=SemanticService.owner,
            reaction_owner=SemanticService.reaction_owner,
            catalog=(),
            reaction_capable=lambda _ctx: False,
            reaction_available=lambda *_a, **_kw: False,
            slang_available=lambda *_a, **_kw: False,
            check=lambda *_a, **_kw: None,
            reaction_preferences=NS(
                actor=ReactionPreferences.actor,
                prepare_native=lambda *a, **kw: None,
                state=lambda *a, **kw: (False, False),
            ),
        )
        self.private_context = TaskContext(
            self.numeric_actor,
            require(self.identity.resolve_role(self.private_scope, observed_at=NOW)),
            AudienceRef(self.private_scope, (self.important.subject,)),
        )
        self.group_context = TaskContext(
            self.numeric_actor,
            require(self.identity.resolve_role(self.group_scope, observed_at=NOW)),
            group_audience(self.group_scope, self.important.subject),
        )
        self.group_bob_context = TaskContext(
            self.bob_actor,
            require(self.identity.resolve_role(self.group_scope, observed_at=NOW)),
            group_audience(self.group_scope, self.group_bob_subject),
        )
        self.context = self.private_context
        # Switch image_delivery_mode to model_review so image.generate/edit return CallToolResult in tests.
        owner = ImageOutputConfigurationOwner(self.runtime)
        target = ConfigTarget(
            SCOPE.installation_id, ConfigLayer.ROLE, self.context.role_binding.role, bot_id=SCOPE.bot_id,
        )
        owner.write(
            target,
            output_fields(),
            changes={OUTPUT_GROUP + ".image_delivery_mode": "model_review"},
            reset=(),
            expected_revision=owner.read(target, output_fields()).revision,
            observed_at=self.clock.now(),
        )

    def _make_event_and_prepared(
        self,
        identifier: str,
        parts: list,
        *,
        context: TaskContext | None = None,
        dispatch=None,
        self_id: str | None = None,
        umo: str | None = None,
        inject_tools: bool = False,
        astrbot_context=None,
    ):
        ctx = context or self.private_context
        scope = ctx.scope
        event = FakeEvent()
        if umo is None:
            msg_kind = "GroupMessage" if scope.kind is ScopeKind.GROUP else "FriendMessage"
            umo = f"onebot_qq:{msg_kind}:{scope.native_scope_id}"
        event.unified_msg_origin = umo
        event.message_obj = NS(
            message=list(parts),
            self_id=self_id if self_id is not None else scope.account_id,
            raw_message={"self_id": self_id if self_id is not None else scope.account_id},
        )
        if dispatch is not None:
            event.bot = NS(api=NS(call_action=dispatch))
        tracked: list[str] = []

        def _track(path_str: str):
            tracked.append(path_str)
            self.tracked_temp_files.append(Path(path_str))

        event.track_temporary_local_file = _track
        route = (
            ConversationRoute(scope, group_id=scope.native_scope_id)
            if scope.kind is ScopeKind.GROUP
            else ConversationRoute(scope, user=ctx.actor.subject)
        )
        original = NativeConversationInput(
            identifier, ctx.actor.principal, route, ctx.audience,
            "看看这张引用图", self.clock.now(), ctx.role_binding.role, "原人格",
        )
        prepared = {
            "context": ctx,
            "event_id": identifier,
            "native_input": original,
            "channel": scope.kind.value,
        }

        async def authorize(value):
            return self.app.tasks.check_context_access(
                value["context"], action="conversation.reply", observed_at=self.clock.now(),
            )

        prepare_core_reply_event(
            event, prepared, authorize=authorize, application=self.app, astrbot_context=astrbot_context,
        )
        request = NS(func_tool=None, system_prompt="原人格", image_urls=[])
        if inject_tools:
            inject_core_reply_tools(event, request, application=self.app)
        return event, prepared, request, tracked

    def _seed_reaction(
        self,
        context: TaskContext,
        raw_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        record_delivery: bool = True,
        record_use: bool = False,
        enabled: bool = True,
        delivered_at: float = 1700000000.0,
    ) -> tuple[str, str]:
        sha_hex = hashlib.sha256(raw_bytes).hexdigest()
        md5_hex = hashlib.md5(raw_bytes).hexdigest().lower()
        catalog_owner = SemanticService.reaction_owner(context)
        scope_owner = SemanticService.owner(context)
        actor = ReactionPreferences.actor(context)
        self.semantic_store.put(
            catalog_owner,
            "reaction",
            sha_hex,
            {
                "name": "test-sticker",
                "descriptor": {
                    "position": 0,
                    "mime_type": mime_type,
                    "width": 32,
                    "height": 32,
                    "byte_count": len(raw_bytes),
                    "content_hash": sha_hex,
                },
            },
            expected=0,
            content=raw_bytes,
            enabled=enabled,
        )
        with self.semantic_store.db() as db:
            if record_delivery:
                db.execute(
                    "INSERT OR IGNORE INTO reaction_deliveries VALUES (?,?,?,?,?,NULL,NULL)",
                    (scope_owner, actor, f"batch-{md5_hex[:8]}", sha_hex, delivered_at),
                )
            if record_use:
                db.execute(
                    "INSERT OR IGNORE INTO uses VALUES (?,?,?,?)",
                    (catalog_owner, sha_hex, f"use-{md5_hex[:8]}", delivered_at),
                )
        return sha_hex, md5_hex

    # ------------------------------------------------------------------
    # Precision trigger: ZERO wasted RPCs
    # ------------------------------------------------------------------

    async def test_already_localized_and_plain_text_replies_incur_zero_rpc(self):
        local_img = self.root / "already_localized.png"
        local_img.write_bytes(_make_image_bytes("PNG", color=(10, 200, 10)))
        rpc_calls = []

        async def dispatch(action, **params):
            rpc_calls.append((action, params))
            return {}

        # 1) Already-localized local file in Reply.chain -> 0 RPC.
        ev1, prep1, _, tracked1 = self._make_event_and_prepared(
            "turn-local",
            [Reply(id="7001", sender_id="200", chain=[Image(file=str(local_img), url=str(local_img))])],
            dispatch=dispatch,
        )
        self.assertEqual(await repair_quoted_images_for_core_llm(ev1, prep1, application=self.app), 0)
        self.assertEqual(rpc_calls, [])
        self.assertEqual(tracked1, [])

        # 2) Inline base64:// Image in Reply.chain -> 0 RPC.
        b64_ref = "base64://" + base64.b64encode(_make_image_bytes("PNG")).decode("ascii")
        ev2, prep2, _, _ = self._make_event_and_prepared(
            "turn-b64",
            [Reply(id="7002", sender_id="200", chain=[Image(file=b64_ref, url=b64_ref)])],
            dispatch=dispatch,
        )
        self.assertEqual(await repair_quoted_images_for_core_llm(ev2, prep2, application=self.app), 0)
        self.assertEqual(rpc_calls, [])

        # 3) Ordinary pure-text reply -> 0 RPC.
        ev3, prep3, _, _ = self._make_event_and_prepared(
            "turn-text",
            [Reply(id="7003", sender_id="200", chain=[Plain("今天天气不错")])],
            dispatch=dispatch,
        )
        self.assertEqual(await repair_quoted_images_for_core_llm(ev3, prep3, application=self.app), 0)
        self.assertEqual(rpc_calls, [])

    # ------------------------------------------------------------------
    # Scenario 1: Quoting another user's image (Tier 1 universal OneBot)
    # ------------------------------------------------------------------

    async def test_tier1_recovers_other_user_image_via_get_image_base64_and_negative_id_and_self_id(self):
        png_bytes = _make_image_bytes("PNG", color=(30, 120, 240))
        md5_hex = hashlib.md5(png_bytes).hexdigest().lower()
        bare_file = f"{md5_hex}.png"
        calls = []

        async def dispatch(action, **params):
            calls.append((action, dict(params)))
            if action == "get_msg":
                # Strict OneBot server: ONLY accepts signed negative int + self_id.
                if params.get("message_id") == -1827364521 and params.get("self_id") == "100":
                    return {
                        "status": "ok",
                        "retcode": 0,
                        "data": {
                            "message_id": -1827364521,
                            "message_type": "group",
                            "group_id": 88015,
                            "self_id": 100,
                            "sender": {"user_id": 300},
                            "user_id": 300,
                            "message": [{"type": "image", "data": {"file": bare_file, "url": ""}}],
                        },
                    }
                return {"status": "failed", "retcode": 100, "data": None}
            if action == "get_image" and params.get("file") == bare_file and params.get("self_id") == "100":
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {
                        "file": "/container/unreachable/cache.png",
                        "base64": base64.b64encode(png_bytes).decode("ascii"),
                    },
                }
            return {"status": "failed", "retcode": 100}

        ev, prep, _, tracked = self._make_event_and_prepared(
            "turn-grp-neg",
            [Reply(id="-1827364521", sender_id="300", chain=[Image(file=bare_file, url="")])],
            context=self.group_context,
            dispatch=dispatch,
            self_id="100",
        )
        repaired = await repair_quoted_images_for_core_llm(ev, prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(tracked), 1)
        temp_path = Path(tracked[0])
        self.assertTrue(temp_path.is_file())
        self.assertEqual(temp_path.suffix, ".png")
        self.assertEqual(temp_path.read_bytes(), png_bytes)
        img_comp = ev.message_obj.message[0].chain[0]
        self.assertEqual(img_comp.file, str(temp_path))
        self.assertEqual(img_comp.path, str(temp_path))
        self.assertEqual(img_comp.url, str(temp_path))
        # Verify convert_to_file_path works directly (bypassing vanilla Core L179 starvation).
        self.assertEqual(await img_comp.convert_to_file_path(), str(temp_path))
        # Verify signed negative int + self_id were sent on the very first get_msg call.
        self.assertEqual(calls[0][0], "get_msg")
        self.assertEqual(calls[0][1]["message_id"], -1827364521)
        self.assertEqual(calls[0][1]["self_id"], "100")

    async def test_tier1_path_mapping_supports_extensionless_cache_and_rejects_non_image_files(self):
        webp_bytes = _make_image_bytes("WEBP", color=(180, 90, 210))
        host_dir = self.root / "mapped_qq_cache"
        host_dir.mkdir(parents=True, exist_ok=True)
        # Extensionless / .image NTQQ cache file with real WebP magic bytes.
        cache_file = host_dir / "ntqq_blob.image"
        cache_file.write_bytes(webp_bytes)
        # Non-image text file must be rejected even if mapped.
        not_an_image = host_dir / "secret.txt"
        not_an_image.write_text("not an image", encoding="utf-8")

        fake_ctx = NS(
            get_config=lambda umo=None: {
                "platform_settings": {
                    "path_mapping": [f"/app/.config/QQ:{host_dir.as_posix()}"],
                }
            }
        )
        rpc_calls = []

        async def dispatch(action, **params):
            rpc_calls.append((action, params))
            return {}

        ev, prep, _, tracked = self._make_event_and_prepared(
            "turn-pathmap-ok",
            [Reply(id="7100", sender_id="200", chain=[Image(file="/app/.config/QQ/ntqq_blob.image", url="")])],
            dispatch=dispatch,
            astrbot_context=fake_ctx,
        )
        repaired = await repair_quoted_images_for_core_llm(
            ev, prep, application=self.app, native_context=fake_ctx,
        )
        self.assertEqual(repaired, 1)
        self.assertEqual(rpc_calls, [])  # Resolved via host path_mapping with 0 RPC!
        self.assertEqual(len(tracked), 1)
        self.assertEqual(Path(tracked[0]).suffix, ".webp")
        self.assertEqual(Path(tracked[0]).read_bytes(), webp_bytes)

        # Non-image file under path_mapping must NOT be materialized.
        ev_bad, prep_bad, _, tracked_bad = self._make_event_and_prepared(
            "turn-pathmap-bad",
            [Reply(id="7101", sender_id="200", chain=[Image(file="/app/.config/QQ/secret.txt", url="")])],
            dispatch=dispatch,
            astrbot_context=fake_ctx,
        )
        self.assertEqual(
            await repair_quoted_images_for_core_llm(ev_bad, prep_bad, application=self.app, native_context=fake_ctx),
            0,
        )
        self.assertEqual(tracked_bad, [])

    async def test_tier1_recovers_expired_http_url_left_over_from_preprocess_stage(self):
        fresh_bytes = _make_image_bytes("JPEG", color=(40, 200, 120))
        md5_hex = hashlib.md5(fresh_bytes).hexdigest().lower()
        bare_file = f"{md5_hex}.png"
        expired_url = "https://multimedia.nt.qq.com.cn/download?rkey=EXPIRED_TOKEN"
        fresh_url = "https://multimedia.nt.qq.com.cn/download?rkey=FRESH_TOKEN"

        async def dispatch(action, **params):
            if action == "get_msg":
                return {
                    "data": {
                        "message_id": 7200,
                        "message_type": "private",
                        "sender": {"user_id": 200},
                        "user_id": 200,
                        "message": [{"type": "image", "data": {"file": bare_file, "url": expired_url}}],
                    }
                }
            if action == "get_image":
                return {"data": {"url": fresh_url}}
            return {}

        async def fake_loader(locator, **_kwargs):
            if locator.locator == fresh_url:
                from astrbot_host.media import inspect_image
                return inspect_image(fresh_bytes, 0)
            raise TaskError("host_image_fetch_failed", "403 expired rkey")

        ev, prep, _, tracked = self._make_event_and_prepared(
            "turn-expired-http",
            [Reply(id="7200", sender_id="200", chain=[Image(file=bare_file, url=expired_url)])],
            dispatch=dispatch,
        )
        with patch("astrbot_host.core_reply_media.load_native_image", side_effect=fake_loader):
            repaired = await repair_quoted_images_for_core_llm(ev, prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(tracked), 1)
        self.assertEqual(Path(tracked[0]).suffix, ".jpg")
        self.assertEqual(Path(tracked[0]).read_bytes(), fresh_bytes)

    # ------------------------------------------------------------------
    # Scenario 2: Bot self-sent reaction sticker (Tier 2 — 10:00 / 10:02 fix!)
    # ------------------------------------------------------------------

    async def test_tier2_recovers_bot_self_sent_jpg_reaction_reported_as_bare_md5_png_and_supports_edit(self):
        jpg_bytes = _make_image_bytes("JPEG", color=(250, 180, 40))
        _sha, md5_hex = self._seed_reaction(self.private_context, jpg_bytes, mime_type="image/jpeg")
        # Seed a decoy sticker too so we verify MD5 cache skips non-matching disk reads on repeat calls.
        decoy_bytes = _make_image_bytes("PNG", color=(10, 10, 10))
        self._seed_reaction(
            self.private_context, decoy_bytes, mime_type="image/png", delivered_at=1700000100.0,
        )
        # Reproduce exact 10:00 / 10:02 symptom: OneBot reports JPEG sticker as "<md5>.png" with url="".
        reported_file = f"{md5_hex}.png"

        async def snowluma_dispatch(action, **params):
            row = {
                "message_id": 800001,
                "message_type": "private",
                "sub_type": "friend",
                "sender": {"user_id": 100},
                "user_id": 100,
                "target_id": 200,
                "time": int(self.clock.now().timestamp()),
                "message": [{"type": "image", "data": {"file": reported_file, "url": ""}}],
            }
            if action == "get_msg":
                return {"data": row}
            if action == "get_friend_msg_history":
                if params.get("message_id") == 800001:
                    return {"messages": [row]}
                return {"messages": [{**row, "message_id": 800999}]}
            # SnowLuma get_image cannot resolve bot-sent base64:// stickers.
            return {"status": "failed", "retcode": 100}

        ev, prep, req, tracked = self._make_event_and_prepared(
            "turn-10-00",
            [Reply(id="800001", sender_id="100", chain=[Image(file=reported_file, url="")])],
            dispatch=snowluma_dispatch,
            inject_tools=True,
        )
        repaired = await repair_quoted_images_for_core_llm(ev, prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(tracked), 1)
        temp_path = Path(tracked[0])
        self.assertTrue(temp_path.is_file())
        # Real MIME is JPEG -> written with .jpg extension despite OneBot reporting .png!
        self.assertEqual(temp_path.suffix, ".jpg")
        self.assertEqual(temp_path.read_bytes(), jpg_bytes)
        img_comp = ev.message_obj.message[0].chain[0]
        self.assertEqual(img_comp.file, str(temp_path))
        self.assertEqual(img_comp.path, str(temp_path))
        self.assertEqual(img_comp.url, str(temp_path))

        # Process-level (sha256, rev) -> md5 cache avoids reading decoy sticker bytes on second lookup!
        real_get = self.semantic_store.get
        get_ids: list[str] = []

        def tracked_get(owner, kind, identifier, *, include_content=True):
            get_ids.append(identifier)
            return real_get(owner, kind, identifier, include_content=include_content)

        with patch.object(self.semantic_store, "get", side_effect=tracked_get):
            hit = find_session_reaction_image_by_md5(self.app, self.private_context, md5_hex)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.content, jpg_bytes)
        # Only the matching sticker was read from disk; the decoy sticker was skipped via MD5 cache!
        self.assertEqual(get_ids, [_sha])

        # Shared find_session_bot_sent_image_by_md5 also powers image.edit on the quoted reaction sticker!
        self.image_backend.calls.clear()
        received = await self.call(ev, req, "image.edit", {"prompt": "加上墨镜"}, "edit-sticker-1")
        self.result(received, "blue")
        self.assertEqual(len(self.image_backend.calls), 1)
        self.assertEqual(self.image_backend.calls[0][1][0].data, jpg_bytes)

    async def test_tier2_group_other_member_quotes_bot_sticker_and_verified_role_catalog_fallback(self):
        # 1) Bot sent sticker to Alice in group -> Bob quotes it in the SAME group -> Tier 2 hits!
        group_sticker = _make_image_bytes("JPEG", color=(90, 200, 230))
        _sha1, md5_1 = self._seed_reaction(self.group_context, group_sticker, mime_type="image/jpeg", record_delivery=True)
        hit_bob = find_session_reaction_image_by_md5(self.app, self.group_bob_context, md5_1)
        self.assertIsNotNone(hit_bob)
        self.assertEqual(hit_bob.content, group_sticker)

        # 2) Older enabled role sticker NOT in recent reaction_deliveries -> only recovered when
        #    allow_role_catalog_fallback=True (after OneBot scope verification), and disabled stickers stay excluded!
        old_enabled = _make_image_bytes("PNG", color=(150, 75, 200))
        _sha2, md5_2 = self._seed_reaction(
            self.private_context, old_enabled, mime_type="image/png",
            record_delivery=False, record_use=True, enabled=True,
        )
        disabled_sticker = _make_image_bytes("PNG", color=(11, 22, 33))
        _sha3, md5_3 = self._seed_reaction(
            self.private_context, disabled_sticker, mime_type="image/png",
            record_delivery=False, record_use=True, enabled=False,
        )
        self.assertIsNone(
            find_session_reaction_image_by_md5(self.app, self.private_context, md5_2, allow_role_catalog_fallback=False)
        )
        hit_old = find_session_reaction_image_by_md5(
            self.app, self.private_context, md5_2, allow_role_catalog_fallback=True,
        )
        self.assertIsNotNone(hit_old)
        self.assertEqual(hit_old.content, old_enabled)
        self.assertIsNone(
            find_session_reaction_image_by_md5(self.app, self.private_context, md5_3, allow_role_catalog_fallback=True)
        )

    # ------------------------------------------------------------------
    # Scenario 3: Tier 3 generated image & Tier 4 external plugin LRU + /reset
    # ------------------------------------------------------------------

    async def test_tier3_generated_image_and_backwards_compat_alias(self):
        gen_ev, _, gen_req, _ = self._make_event_and_prepared("gen-test-1", [Plain("画一张图")], inject_tools=True)
        received = await self.call(gen_ev, gen_req, "image.generate", {"prompt": "一幅测试画面"}, "gen-test-call-1")
        generated_bytes = base64.b64decode(received.content[1].data)
        md5_hex = hashlib.md5(generated_bytes).hexdigest().lower()
        bare_file = f"{md5_hex}.png"

        ev, prep, _, tracked = self._make_event_and_prepared(
            "quote-gen-w5",
            [Reply(id="810001", sender_id="100", chain=[Image(file=bare_file, url="")])],
        )
        # Verify thin compatibility alias repair_quoted_bot_generated_images still works cleanly.
        repaired = await repair_quoted_bot_generated_images(ev, prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(tracked), 1)
        self.assertEqual(Path(tracked[0]).read_bytes(), generated_bytes)

    async def test_tier4_external_plugin_outbound_image_lru_edit_and_reset_clear(self):
        # External plugin (e.g. nai_image / pic_toolbox) sends image via event.send while delivery_guard_active=False.
        ext_bytes = _make_image_bytes("PNG", color=(12, 180, 99), size=(40, 40))
        ext_md5 = hashlib.md5(ext_bytes).hexdigest().lower()
        ext_b64 = base64.b64encode(ext_bytes).decode("ascii")

        send_ev, _, _, _ = self._make_event_and_prepared("ext-send-turn", [Plain("画个图")])
        await send_ev.send(MessageChain(chain=[Image.fromBase64(ext_b64)]))

        # Also test _OneBotEmojiImage recording directly.
        emoji_bytes = _make_image_bytes("JPEG", color=(240, 100, 10))
        emoji_md5 = hashlib.md5(emoji_bytes).hexdigest().lower()
        emoji_comp = _OneBotEmojiImage(file="base64://" + base64.b64encode(emoji_bytes).decode("ascii"))
        self.assertEqual(record_outbound_bot_images(send_ev, MessageChain(chain=[emoji_comp])), 1)
        self.assertIsNotNone(find_session_outbound_image_by_md5(self.private_context, emoji_md5))

        # User quotes the external plugin image on SnowLuma (bare MD5, empty url, failed get_image).
        bare_file = f"{ext_md5}.png"

        async def snowluma_dispatch(action, **params):
            row = {
                "message_id": 820001,
                "message_type": "private",
                "sub_type": "friend",
                "sender": {"user_id": 100},
                "user_id": 100,
                "target_id": 200,
                "time": int(self.clock.now().timestamp()),
                "message": [{"type": "image", "data": {"file": bare_file, "url": ""}}],
            }
            if action == "get_msg":
                return {"data": row}
            if action == "get_friend_msg_history":
                if params.get("message_id") == 820001:
                    return {"messages": [row]}
                return {"messages": [{**row, "message_id": 820999}]}
            return {"status": "failed", "retcode": 100}

        quote_ev, quote_prep, quote_req, tracked = self._make_event_and_prepared(
            "quote-ext-turn",
            [Reply(id="820001", sender_id="100", chain=[Image(file=bare_file, url="")])],
            dispatch=snowluma_dispatch,
            inject_tools=True,
        )
        repaired = await repair_quoted_images_for_core_llm(quote_ev, quote_prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(tracked), 1)
        self.assertEqual(Path(tracked[0]).read_bytes(), ext_bytes)

        # Shared find_session_bot_sent_image_by_md5 also powers image.edit on external plugin images!
        self.image_backend.calls.clear()
        edited = await self.call(quote_ev, quote_req, "image.edit", {"prompt": "换成夜景"}, "edit-ext-1")
        self.result(edited, "blue")
        self.assertEqual(self.image_backend.calls[0][1][0].data, ext_bytes)

        # Bounded LRU capacity check: 35 distinct images -> oldest 3 evicted, newest 32 retained.
        md5_seq = []
        for idx in range(35):
            raw = _make_image_bytes("PNG", color=((idx * 7) % 256, (idx * 13) % 256, (idx * 29) % 256))
            md5_seq.append(hashlib.md5(raw).hexdigest().lower())
            record_outbound_bot_images(
                send_ev,
                MessageChain(chain=[Image.fromBase64(base64.b64encode(raw).decode("ascii"))]),
            )
        self.assertIsNone(find_session_outbound_image_by_md5(self.private_context, md5_seq[0]))
        self.assertIsNone(find_session_outbound_image_by_md5(self.private_context, md5_seq[2]))
        self.assertIsNotNone(find_session_outbound_image_by_md5(self.private_context, md5_seq[3]))
        self.assertIsNotNone(find_session_outbound_image_by_md5(self.private_context, md5_seq[-1]))

        # Record in another session to prove /reset clears ONLY the reset session!
        other_ev, _, _, _ = self._make_event_and_prepared("other-send", [Plain("hi")], context=self.other_context)
        other_bytes = _make_image_bytes("PNG", color=(99, 88, 77))
        other_md5 = hashlib.md5(other_bytes).hexdigest().lower()
        record_outbound_bot_images(
            other_ev,
            MessageChain(chain=[Image.fromBase64(base64.b64encode(other_bytes).decode("ascii"))]),
        )

        # /reset wipes private_context session cache while preserving other_context!
        cleared = clear_session_bot_sent_images(event=send_ev)
        self.assertEqual(cleared, 32)
        self.assertIsNone(find_session_outbound_image_by_md5(self.private_context, md5_seq[-1]))
        self.assertIsNotNone(find_session_outbound_image_by_md5(self.other_context, other_md5))

    # ------------------------------------------------------------------
    # Scenario 4: QQ Mall Sticker `mface` dropped by vanilla aiocqhttp
    # ------------------------------------------------------------------

    async def test_tier1_recovers_mface_mall_sticker_when_vanilla_aiocqhttp_leaves_empty_reply_chain(self):
        gif_bytes = _make_image_bytes("GIF", color=(255, 100, 150))
        mface_url = "https://gxh.vip.qq.com/club/item/parcel/item/ab/abcdef/raw300.gif"

        async def dispatch(action, **params):
            if action == "get_msg" and params.get("message_id") == -900001:
                return {
                    "data": {
                        "message_id": -900001,
                        "message_type": "private",
                        "sender": {"user_id": 200},
                        "user_id": 200,
                        "message": [
                            {
                                "type": "mface",
                                "data": {
                                    "url": mface_url,
                                    "emoji_package_id": 12345,
                                    "emoji_id": "abcdef",
                                    "summary": "[开心贴纸]",
                                },
                            }
                        ],
                    }
                }
            return {}

        async def fake_loader(locator, **_kwargs):
            if locator.locator == mface_url:
                from astrbot_host.media import inspect_image
                return inspect_image(gif_bytes, 0)
            raise TaskError("host_image_fetch_failed", "unexpected url")

        # Vanilla aiocqhttp does `elif t == "mface": continue`, leaving Reply.chain == [] and sender_id=0!
        ev, prep, _, tracked = self._make_event_and_prepared(
            "turn-mface",
            [Reply(id="-900001", sender_id=0, chain=[])],
            dispatch=dispatch,
        )
        with patch("astrbot_host.core_reply_media.load_native_image", side_effect=fake_loader):
            repaired = await repair_quoted_images_for_core_llm(ev, prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(tracked), 1)
        temp_path = Path(tracked[0])
        self.assertEqual(temp_path.suffix, ".gif")
        self.assertEqual(temp_path.read_bytes(), gif_bytes)
        reply_chain = ev.message_obj.message[0].chain
        self.assertEqual(len(reply_chain), 1)
        self.assertIsInstance(reply_chain[0], Image)
        self.assertEqual(await reply_chain[0].convert_to_file_path(), str(temp_path))

    # ------------------------------------------------------------------
    # Scenario 5: Recall isolation, cross-session isolation, follow-ups & multitarget
    # ------------------------------------------------------------------

    async def test_recall_isolation_cross_session_isolation_and_self_quote_protection(self):
        sticker_bytes = _make_image_bytes("JPEG", color=(200, 120, 60))
        _sha, sticker_md5 = self._seed_reaction(self.private_context, sticker_bytes, mime_type="image/jpeg")
        bare_file = f"{sticker_md5}.png"

        # 1) Cross-session direct lookup isolation: other_context (different peer, same role) returns None!
        self.assertIsNone(find_session_bot_sent_image_by_md5(self.app, self.other_context, sticker_md5))

        # 2) Cross-session OneBot peer mismatch: Peer B quotes Peer A's bot message -> rejected!
        async def wrong_peer_dispatch(action, **params):
            row_peer_a = {
                "message_id": 850001,
                "message_type": "private",
                "sub_type": "friend",
                "sender": {"user_id": 100},
                "user_id": 100,
                "target_id": 200,  # Belongs to peer 200, NOT peer 999!
                "message": [{"type": "image", "data": {"file": bare_file, "url": ""}}],
            }
            if action == "get_msg":
                return {"data": row_peer_a}
            return {"messages": []}

        ev_cross, prep_cross, _, tracked_cross = self._make_event_and_prepared(
            "turn-cross",
            [Reply(id="850001", sender_id="100", chain=[Image(file=bare_file, url="")])],
            context=self.other_context,
            dispatch=wrong_peer_dispatch,
        )
        self.assertEqual(await repair_quoted_images_for_core_llm(ev_cross, prep_cross, application=self.app), 0)
        self.assertEqual(tracked_cross, [])

        # 3) Non-bot sender in the SAME session must NOT recover bot's local sticker when get_image fails!
        async def user_msg_no_image(action, **params):
            if action == "get_msg":
                return {
                    "data": {
                        "message_id": 850002,
                        "message_type": "private",
                        "sender": {"user_id": 200},
                        "user_id": 200,
                        "message": [{"type": "image", "data": {"file": bare_file, "url": ""}}],
                    }
                }
            return {"status": "failed", "retcode": 100}

        ev_user, prep_user, _, tracked_user = self._make_event_and_prepared(
            "turn-nonbot",
            [Reply(id="850002", sender_id="200", chain=[Image(file=bare_file, url="")])],
            dispatch=user_msg_no_image,
        )
        self.assertEqual(await repair_quoted_images_for_core_llm(ev_user, prep_user, application=self.app), 0)
        self.assertEqual(tracked_user, [])

        # 4) Recalled mface (even when Reply.sender_id=0 initially!) must NEVER be recovered!
        require(self.app.messages.recalls.accept(MessageRecall.from_scope(self.private_scope, "-850003", "200")))
        mface_url = "https://gxh.vip.qq.com/club/recalled.gif"

        async def recalled_mface_dispatch(action, **params):
            if action == "get_msg" and params.get("message_id") == -850003:
                return {
                    "data": {
                        "message_id": -850003,
                        "message_type": "private",
                        "sender": {"user_id": 200},
                        "user_id": 200,
                        "message": [{"type": "mface", "data": {"url": mface_url}}],
                    }
                }
            return {}

        ev_rec, prep_rec, _, tracked_rec = self._make_event_and_prepared(
            "turn-rec-mface",
            [Reply(id="-850003", sender_id=0, chain=[])],
            dispatch=recalled_mface_dispatch,
        )
        loader_mock = AsyncMock()
        with patch("astrbot_host.core_reply_media.load_native_image", loader_mock):
            self.assertEqual(await repair_quoted_images_for_core_llm(ev_rec, prep_rec, application=self.app), 0)
        self.assertEqual(tracked_rec, [])
        loader_mock.assert_not_awaited()

        # 5) Self-quote cycle (Reply.id == original.event_id) is skipped.
        ev_self, prep_self, _, tracked_self = self._make_event_and_prepared(
            "850009",
            [Reply(id="850009", sender_id="100", chain=[Image(file=bare_file, url="")])],
        )
        self.assertEqual(await repair_quoted_images_for_core_llm(ev_self, prep_self, application=self.app), 0)
        self.assertEqual(tracked_self, [])

    async def test_group_multitarget_absorbed_slot_and_post_handoff_followup_reply_repair(self):
        # 1) Group multitarget absorbed slot with bare-MD5 bot sticker gets repaired and tracked on leader event.
        grp_sticker = _make_image_bytes("JPEG", color=(40, 180, 220))
        _sha, grp_md5 = self._seed_reaction(self.group_context, grp_sticker, mime_type="image/jpeg")
        bare_file = f"{grp_md5}.png"

        leader_ev, leader_prep, _, leader_tracked = self._make_event_and_prepared(
            "grp-leader-1",
            [Plain("顺便问一句")],
            context=self.group_context,
        )
        slot_reply = Reply(id="860001", sender_id="100", chain=[Image(file=bare_file, url="")])
        slot_ev, _, _, _ = self._make_event_and_prepared(
            "grp-slot-2",
            [slot_reply, Plain("这个表情包好好笑")],
            context=self.group_bob_context,
        )
        slot_loc = _QuotedImages(
            position=0,
            message_id="860001",
            sender_id="100",
            sent_at=None,
            images=(),
            event=slot_ev,
            client=None,
        )
        leader_ev.set_extra(
            GROUP_MULTITARGET_EXTRA,
            {
                "slots": (
                    {"slot": "1", "sender_id": "200", "recalled": False, "image_locators": ()},
                    {"slot": "2", "sender_id": "300", "recalled": False, "image_locators": (slot_loc,)},
                )
            },
        )
        repaired = await repair_quoted_images_for_core_llm(leader_ev, leader_prep, application=self.app)
        self.assertEqual(repaired, 1)
        self.assertEqual(len(leader_tracked), 1)
        self.assertEqual(Path(leader_tracked[0]).read_bytes(), grp_sticker)
        self.assertEqual(slot_reply.chain[0].url, leader_tracked[0])
        updated_locs = frozen_image_locators(leader_ev)
        self.assertEqual(len(updated_locs), 1)
        self.assertEqual(updated_locs[0].images[0].locator, leader_tracked[0])

        # 2) Post-handoff private follow-up Reply repair injects local temp path into request.image_urls.
        from tests.test_main_no_reply import ENTRY

        priv_sticker = _make_image_bytes("JPEG", color=(230, 80, 120))
        _psha, priv_md5 = self._seed_reaction(self.private_context, priv_sticker, mime_type="image/jpeg")
        owner_ev, _, owner_req, owner_tracked = self._make_event_and_prepared(
            "priv-owner-1",
            [Plain("先发一句")],
            context=self.private_context,
        )
        followup_reply = Reply(id="860002", sender_id="100", chain=[Image(file=f"{priv_md5}.png", url="")])
        owner_state = owner_ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        owner_state["_followup_replies_to_repair"] = [followup_reply]
        localized = await ENTRY.PrivateCompanionV2StagingPlugin._localize_event_followup_images(owner_ev, owner_req)
        self.assertEqual(localized, 1)
        self.assertEqual(len(owner_tracked), 1)
        self.assertIn(owner_tracked[0], owner_req.image_urls)
        self.assertEqual(Path(owner_tracked[0]).read_bytes(), priv_sticker)

        # 3) Main plugin observe_companion_context_reset clears Tier 4 outbound cache for the reset session.
        import importlib
        from companion_v2.foundation.outcome import Outcome

        entry_media = importlib.import_module(f"{ENTRY.__package__}.astrbot_host.core_reply_media")
        reset_img = _make_image_bytes("PNG", color=(77, 155, 222))
        reset_md5 = hashlib.md5(reset_img).hexdigest().lower()
        entry_media.record_outbound_bot_images(
            owner_ev,
            MessageChain(chain=[Image.fromBase64(base64.b64encode(reset_img).decode("ascii"))]),
        )
        self.assertIsNotNone(entry_media.find_session_outbound_image_by_md5(self.private_context, reset_md5))
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(
            observe_context_reset=AsyncMock(return_value=Outcome.success({"handled": True, "replayed": False})),
            target_for_event=lambda _ev: None,
            runtime=self.runtime,
        )
        await plugin.observe_companion_context_reset(owner_ev)
        self.assertIsNone(entry_media.find_session_outbound_image_by_md5(self.private_context, reset_md5))


if __name__ == "__main__":
    unittest.main()
