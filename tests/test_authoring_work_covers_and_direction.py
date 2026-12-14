"""Comprehensive tests for Issue #1282: work covers end-to-end, direction prompt, renewal & budget."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from PIL import Image

from tests import astrbot_data_root  # noqa: F401 - isolate SDK root before AstrBot imports
from astrbot.api.web import PluginMultiDict
from astrbot_host import works_api
from astrbot_host.native_extensions.scheduled_authoring import ScheduledAuthoring
from astrbot_host.works_api import WorksWebAPI
from companion_v2.agenda.models import Schedule
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.content.catalogue import content_database
from companion_v2.content.models import (
    Call,
    Chapter,
    JsonObject,
    Origin,
    WorkOwner,
    digest as content_digest,
    manuscript as content_manuscript,
)
from companion_v2.content.repository import ContentRepository
from companion_v2.content.service import ContentService
from companion_v2.conversation.content import authoring_service, cover_assets
from companion_v2.conversation.content.access import ContentAccess, document, owner_for
from companion_v2.conversation.content.authoring_tasks import (
    AUTHORING_DEFAULT_OUTPUT_TOKENS,
    AUTHORING_MIN_OUTPUT_TOKENS,
    DRAFT_KIND,
    authoring_output_budget,
    authoring_profiles,
)
from companion_v2.conversation.content.cover_generator import WorkCoverGenerator, build_cover_prompt
from companion_v2.conversation.external_tools import ExternalToolResponse
from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor
from companion_v2.conversation.native_tool_media import publish_native_images
from companion_v2.execution.models import ProviderBinding, TaskContext, TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SourceRef, VersionRef
from companion_v2.sources.models import SourceRecord
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.model_gateway.models import MAX_MODEL_OUTPUT_TOKENS, ToolCall
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.storage.image_payloads import image_root, store_image
from tests.native_content_support import NativeContentFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_role_tool_loop import answered, requested


def _make_png_bytes(color=(128, 164, 140), size=(64, 96)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _seed_scoped_conversation_image(app, context, png_bytes: bytes, *, source_id: str, at, legacy_blob: bool = False) -> str:
    content_hash = hashlib.sha256(png_bytes).hexdigest()
    with Image.open(BytesIO(png_bytes)) as opened:
        width, height = opened.size
    parent_ref = SourceRef(source_id, "image.native", context.scope, VersionRef(source_id, 1), at)
    payload = encode({"source": source_id})
    require(
        app.messages.sources.publish(
            SourceRecord(parent_ref, context.audience, digest(payload), payload),
            observed_at=at,
        )
    )
    descriptor = ImageDescriptor(
        position=0,
        mime_type="image/png",
        width=width,
        height=height,
        byte_count=len(png_bytes),
        content_hash=content_hash,
    )
    publish_native_images(
        app.messages,
        context,
        parent_ref,
        "image.generate",
        (CapturedImage(descriptor, png_bytes),),
        at=at,
    )
    if legacy_blob:
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE conversation_image_payloads SET content = ? WHERE parent_id = ?",
                (png_bytes, source_id),
            )
    return content_hash


def _json_response_body(response) -> dict:
    if isinstance(response, dict):
        return response
    return json.loads(response.body.decode("utf-8"))


def _request_proxy(username: str, *, query=None, headers=None, body: bytes = b""):
    async def _read_body():
        return body

    return NS(
        username=username,
        query=query if query is not None else PluginMultiDict([]),
        headers=headers or {},
        body=_read_body,
    )


class AuthoringBudgetAndPromptUnitTests(unittest.TestCase):
    def test_authoring_profiles_default_budget_and_provider_clamping(self):
        default_profile = authoring_profiles("primary")[0]
        self.assertEqual(default_profile.kind, DRAFT_KIND)
        self.assertEqual(default_profile.max_output_tokens, AUTHORING_DEFAULT_OUTPUT_TOKENS)
        self.assertGreaterEqual(default_profile.max_output_tokens, 16_384)

        # Explicit override is still honored directly.
        self.assertEqual(authoring_profiles("primary", draft_tokens=87)[0].max_output_tokens, 87)

        # Low host reply budget lifts to AUTHORING_MIN_OUTPUT_TOKENS when provider allows it.
        large_providers = (NS(maximum_output_tokens=MAX_MODEL_OUTPUT_TOKENS),)
        self.assertEqual(authoring_output_budget(2048, large_providers), AUTHORING_MIN_OUTPUT_TOKENS)

        # Larger explicit host budget is preserved up to product ceiling.
        self.assertEqual(authoring_output_budget(24_576, large_providers), 24_576)
        self.assertEqual(authoring_output_budget(999_999, large_providers), MAX_MODEL_OUTPUT_TOKENS)

        # Smaller declared provider ceiling safely clamps the budget.
        small_providers = (NS(maximum_output_tokens=65_536), NS(maximum_output_tokens=8192))
        self.assertEqual(authoring_output_budget(2048, small_providers), 8192)

    def test_direction_prompt_truncation_and_deduplication(self):
        self.assertEqual(authoring_service.normalize_direction_prompt("   "), "")
        long_text = "海风与旧钟表" * 400
        truncated = authoring_service.normalize_direction_prompt(long_text)
        self.assertLessEqual(len(truncated), authoring_service.MAX_DIRECTION_PROMPT_CHARS)
        self.assertTrue(truncated.endswith("…"))

        # Deduplication prevents double-splicing when ScheduledAuthoring already included direction.
        settings = authoring_service.AuthoringSettings(enabled=True, direction_prompt="偏好温柔克制的散文，偏向长篇连载。")
        req_with_dir = authoring_service.prepare(
            action="draft",
            brief="写一篇开篇\n创作方向：偏好温柔克制的散文，偏向长篇连载。",
        )
        rendered = authoring_service.prompt(req_with_dir, {}, settings=settings)
        self.assertEqual(rendered.count("偏好温柔克制的散文，偏向长篇连载。"), 1)

    def test_build_cover_prompt_is_concise_and_visual_only(self):
        prompt = build_cover_prompt(
            title="雨夜钟楼",
            work_type="短篇小说",
            body="潮湿的石板路上，只有钟楼顶端的暖黄灯光还亮着。\n" * 30,
        )
        self.assertIn("雨夜钟楼", prompt)
        self.assertIn("短篇小说", prompt)
        self.assertIn("no text", prompt)
        self.assertLessEqual(len(prompt), 1200)


class PlanContinuationRenewalTests(unittest.TestCase):
    def _make_service(self, *, last_status=None):
        reserved = []
        admitted = []
        app = NS(
            runtime=NS(read_one=lambda *a, **k: ({"value": json.dumps(last_status)} if last_status else None)),
            calendar=NS(records=NS(role_key=lambda ctx: "role-key")),
            now=lambda: NOW,
        )
        consumer = NS(application=app, access=object())
        service = ScheduledAuthoring(consumer)
        service.ready = lambda ctx, window=None: True

        def fake_admit(ctx, action):
            admitted.append(action)
            return NS(service=NS(repository=NS(path=Path("unused.db"))))

        service.admit = fake_admit
        return service, reserved, admitted

    def test_all_finished_works_respect_cooldown_then_schedule_new_work(self):
        settings = {"planning_enabled": True, "planning_timezone": "UTC"}
        page = {"scan_truncated": False, "occurrences_truncated": False, "items": ()}
        finished_work_recent = {
            "work_id": "work-1",
            "title": "旧作",
            "state": "finished",
            "needs_writing": False,
            "created_at": stamp(NOW - timedelta(hours=6)),
            "candidate_at": None,
        }

        # Within 24h cooldown -> does NOT schedule yet.
        service, reserved, admitted = self._make_service()
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[finished_work_recent]), \
                patch("astrbot_host.native_extensions.scheduled_authoring.reserve_routine_slot",
                      side_effect=lambda *a, **kw: reserved.append(kw) or "slot-early"):
            res_early = service.plan_continuation(NS(key="ctx-1"), NOW, settings, page, sleep_plan=None)
        self.assertIsNone(res_early)
        self.assertEqual(reserved, [])
        self.assertNotIn("create", admitted)

        # After 24h cooldown -> automatically reserves a new writing window.
        finished_work_old = {
            **finished_work_recent,
            "created_at": stamp(NOW - timedelta(hours=25)),
        }
        service2, reserved2, admitted2 = self._make_service()
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[finished_work_old]), \
                patch("astrbot_host.native_extensions.scheduled_authoring.reserve_routine_slot",
                      side_effect=lambda *a, **kw: reserved2.append(kw) or "slot-new"):
            res_ready = service2.plan_continuation(NS(key="ctx-1"), NOW, settings, page, sleep_plan=None)
        self.assertEqual(res_ready, "slot-new")
        self.assertIn("create", admitted2)
        self.assertEqual(len(reserved2), 1)
        self.assertEqual(reserved2[0]["routine"], "writing")
        self.assertEqual(reserved2[0]["title"], "文学创作")

        # Unfinished work still takes priority as continuation (save_candidate).
        unfinished_work = {
            **finished_work_recent,
            "work_id": "work-2",
            "state": "writing",
            "needs_writing": True,
        }
        service3, reserved3, admitted3 = self._make_service()
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[unfinished_work]), \
                patch("astrbot_host.native_extensions.scheduled_authoring.reserve_routine_slot",
                      side_effect=lambda *a, **kw: reserved3.append(kw) or "slot-cont"):
            res_cont = service3.plan_continuation(NS(key="ctx-1"), NOW, settings, page, sleep_plan=None)
        self.assertEqual(res_cont, "slot-cont")
        self.assertIn("save_candidate", admitted3)
        self.assertIsNone(reserved3[0]["title"])

    def test_plan_continuation_handles_naive_now_head_adopted_cooldown_failure_retention_and_dedup(self):
        settings = {"planning_enabled": True, "planning_timezone": "UTC"}
        empty_page = {"scan_truncated": False, "occurrences_truncated": False, "items": ()}

        # 1. Offset-naive `now` is normalized to UTC before calling reserve_routine_slot (no TypeError).
        naive_now = NOW.replace(tzinfo=None)
        old_work = {
            "work_id": "work-old",
            "title": "旧作",
            "state": "finished",
            "needs_writing": False,
            "created_at": stamp(NOW - timedelta(days=5)),
            "head_created_at": stamp(NOW - timedelta(days=2)),
            "candidate_at": None,
        }
        service_naive, reserved_naive, _ = self._make_service()
        created_commands = []
        service_naive.app.calendar = NS(
            records=NS(role_key=lambda ctx: "role-key", get=lambda ctx, ident: None),
            command=lambda *a, **kw: created_commands.append(kw),
        )
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[old_work]):
            planned_naive = service_naive.plan_continuation(
                NS(key="ctx-1"), naive_now, settings, empty_page, sleep_plan=None
            )
        self.assertIsNotNone(planned_naive)
        self.assertEqual(len(created_commands), 1)
        self.assertEqual(created_commands[0]["planning"], {"mode": "routine", "routine": "writing"})

        # 2. Adopted finishing version (candidate_at=None, old created_at, fresh head_created_at) honors 24h cooldown.
        recently_adopted = {
            "work_id": "work-adopted",
            "title": "刚完结的长篇",
            "state": "finished",
            "needs_writing": False,
            "created_at": stamp(NOW - timedelta(days=5)),
            "head_created_at": stamp(NOW - timedelta(hours=2)),
            "candidate_at": None,
        }
        service_adopted, reserved_adopted, _ = self._make_service()
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[recently_adopted]), \
                patch("astrbot_host.native_extensions.scheduled_authoring.reserve_routine_slot",
                      side_effect=lambda *a, **kw: reserved_adopted.append(kw) or "slot-bad"):
            res_adopted = service_adopted.plan_continuation(
                NS(key="ctx-1"), NOW, settings, empty_page, sleep_plan=None
            )
        self.assertIsNone(res_adopted)
        self.assertEqual(reserved_adopted, [])

        # 3. Subsequent failed scheduled run does NOT erase last_written_at cooldown.
        failed_after_write = {
            "state": "failed",
            "code": "model_timeout",
            "at": stamp(NOW - timedelta(minutes=15)),
            "last_written_at": stamp(NOW - timedelta(hours=3)),
        }
        service_failed, reserved_failed, _ = self._make_service(last_status=failed_after_write)
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[old_work]), \
                patch("astrbot_host.native_extensions.scheduled_authoring.reserve_routine_slot",
                      side_effect=lambda *a, **kw: reserved_failed.append(kw) or "slot-bad"):
            res_failed = service_failed.plan_continuation(
                NS(key="ctx-1"), NOW, settings, empty_page, sleep_plan=None
            )
        self.assertIsNone(res_failed)
        self.assertEqual(reserved_failed, [])

        # 4. Existing active/future writing window in page["items"] blocks duplicate scheduling at method entry.
        shanghai_future_end = (NOW + timedelta(hours=2)).astimezone(timezone(timedelta(hours=8))).isoformat()
        page_with_writing = {
            "scan_truncated": False,
            "occurrences_truncated": False,
            "items": (
                {
                    "id": "existing-writing",
                    "kind": "role_plan",
                    "state": "accepted",
                    "title": "文学创作",
                    "planning": {"mode": "routine", "routine": "writing"},
                    "start": stamp(NOW + timedelta(hours=1)),
                    "end": shanghai_future_end,
                },
            ),
        }
        service_dup, reserved_dup, admitted_dup = self._make_service()
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[old_work]), \
                patch("astrbot_host.native_extensions.scheduled_authoring.reserve_routine_slot",
                      side_effect=lambda *a, **kw: reserved_dup.append(kw) or "slot-dup"):
            res_dup = service_dup.plan_continuation(
                NS(key="ctx-1"), NOW, settings, page_with_writing, sleep_plan=None
            )
        self.assertIsNone(res_dup)
        self.assertEqual(reserved_dup, [])
        self.assertEqual(admitted_dup, [])


class CoverToolWiringAndScheduledFlowTests(NativeContentFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += authoring_profiles("primary", draft_tokens=256)
        self.registry = FieldRegistry(
            version="issue-1282-test.v1",
            fields=configuration_fields(self.profiles),
        )

    def _configure_authoring(self, context, **changes):
        owner = SparseConfigurationOwner(self.runtime)
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.ROLE,
            context.role_binding.role,
            bot_id=context.scope.bot_id,
        )
        owner.write(
            target,
            cover_assets.ALL_FIELDS,
            changes={cover_assets.AUTHORING_GROUP + "." + name: value for name, value in changes.items()},
            reset=(),
            expected_revision=owner.read(target, cover_assets.ALL_FIELDS).revision,
            observed_at=self.clock.now(),
        )

    def _private_context(self, actor=None):
        subject = actor or self.important
        return TaskContext(
            subject,
            require(self.identity.resolve_role(SCOPE, observed_at=self.clock.now())),
            AudienceRef(SCOPE, (subject.subject,)),
        )

    async def test_manifest_schema_and_record_cover_via_content_work_tools(self):
        host = await self.content_host()
        app = host.application
        manifest = self.content_port.manifest()
        tools = {tool["action"]: tool["parameters"] for tool in manifest["tools"]}

        # Schema exposes optional cover fields while preserving additionalProperties=False.
        for action in ("content.work.create", "content.work.save_candidate"):
            props = tools[action]["properties"]
            self.assertIn("cover_asset_id", props)
            self.assertIn("cover_content_hash", props)
            self.assertIn("cover_purpose", props)
            self.assertNotIn("cover_asset_id", tools[action]["required"])
            self.assertNotIn("cover_content_hash", tools[action]["required"])
            self.assertIs(tools[action]["additionalProperties"], False)

        context = self._private_context()
        png_1 = _make_png_bytes((110, 145, 120))
        hash_1 = _seed_scoped_conversation_image(
            app, context, png_1, source_id="img-src-1", at=self.clock.now()
        )

        # 1. With cover_enabled=False: work still commits, cover is gracefully skipped.
        async def create_disabled_model(envelope):
            if not envelope.tool_history:
                return requested(ToolCall("c1", "content.work.create", encode({
                    "title": "关闭封面测试",
                    "work_type": "随笔",
                    "chapters": [{"chapter_id": "ch-1", "text": "正文依然成功保存。"}],
                    "cover_asset_id": "work-cover-disabled",
                    "cover_content_hash": hash_1,
                })))
            return answered("保存完成。")

        self.model_behavior = create_disabled_model
        with self.assertLogs("astrbot_host.native_extensions.content", level="WARNING") as logs:
            batch1 = host.receive(self.event("ev-cover-off")).unwrap()
            state1 = await self.done(app, batch1)
        self.assertEqual(state1["state"], "complete", state1)
        self.assertTrue(any("content_cover_disabled" in line for line in logs.output), logs.output)
        work1_row = self.content_port.service.repository._connection.execute(
            "SELECT * FROM content_v2_works WHERE title=?", ("关闭封面测试",)
        ).fetchone()
        self.assertIsNotNone(work1_row)
        covers = cover_assets.ContentCoverService(self.runtime, context=context)
        self.assertEqual(covers.list(work1_row["work_id"]), ())

        # 2. Enable covers -> create binds active cover, save_candidate binds candidate cover, adopt promotes it.
        self._configure_authoring(context, cover_enabled=True, max_covers_per_work=2)
        png_2 = _make_png_bytes((185, 130, 95))
        hash_2 = _seed_scoped_conversation_image(
            app, context, png_2, source_id="img-src-2", at=self.clock.now()
        )
        png_3 = _make_png_bytes((80, 120, 175))
        hash_3 = _seed_scoped_conversation_image(
            app, context, png_3, source_id="img-src-3", at=self.clock.now()
        )

        # Seed a private image belonging to ANOTHER role/scope on the same installation.
        other_scope = ScopeRef(
            context.scope.installation_id,
            "onebot",
            ScopeKind.PRIVATE,
            "native-other-user",
            "bot-other",
            "login-other",
            "conv-other",
            "sess-other",
        )
        other_context = TaskContext(
            context.actor,
            replace(context.role_binding, scope=other_scope),
            AudienceRef(other_scope, (context.actor.subject,)),
        )
        secret_png = _make_png_bytes((220, 40, 40))
        secret_hash = _seed_scoped_conversation_image(
            app, other_context, secret_png, source_id="img-other-scope-secret", at=self.clock.now()
        )

        created_receipt = {}
        cand_receipt = {}

        async def full_cover_flow_model(envelope):
            nonlocal created_receipt, cand_receipt
            stage = len(envelope.tool_history)
            materials = [
                json.loads(m.payload)["native"]["result"]
                for m in envelope.original.context.materials
                if m.owner == "content.native"
            ]
            if stage == 0:
                return requested(ToolCall("c-create", "content.work.create", encode({
                    "title": "带封面的诗",
                    "work_type": "诗歌",
                    "chapters": [{"chapter_id": "ch-1", "text": "星辰落进咖啡杯。"}],
                    "cover_asset_id": "cover-v1",
                    "cover_content_hash": hash_1.upper(),
                })))
            created_receipt = created_receipt or materials[0]["receipt"]
            if stage == 1:
                return requested(ToolCall("c-cand", "content.work.save_candidate", encode({
                    "work_id": created_receipt["work_id"],
                    "base_revision": 1,
                    "base_version": created_receipt["version_id"],
                    "chapters": [
                        {"chapter_id": "ch-1", "text": "星辰落进咖啡杯。"},
                        {"chapter_id": "ch-2", "text": "清晨微风拂过窗台。"},
                    ],
                    "cover_asset_id": "cover-v2",
                    "cover_content_hash": hash_2,
                })))
            cand_receipt = cand_receipt or materials[1]["receipt"]
            if stage == 2:
                return requested(ToolCall("c-adopt", "content.work.adopt", encode({
                    "work_id": created_receipt["work_id"],
                    "version_id": cand_receipt["version_id"],
                    "expected_revision": 1,
                })))
            return answered("新版本和封面已同步。")

        self.model_behavior = full_cover_flow_model
        batch2 = host.receive(self.event("ev-cover-on")).unwrap()
        state2 = await self.done(app, batch2)
        self.assertEqual(state2["state"], "complete", state2)
        effective = covers.effective(created_receipt["work_id"])
        self.assertIsNotNone(effective)
        self.assertEqual(effective.version_id, cand_receipt["version_id"])
        self.assertEqual(effective.asset["asset_id"], "cover-v2")
        v1_cover = covers.for_version(created_receipt["work_id"], created_receipt["version_id"])
        self.assertIsNotNone(v1_cover)
        self.assertEqual(v1_cover.state, "historical")
        self.assertEqual(v1_cover.asset["asset_id"], "cover-v1")
        self.assertEqual(v1_cover.asset["content_hash"], hash_1)

        # 3. Direct ContentAccess.record_cover enforces scope ownership, hash validation, stale version & quota.
        access = ContentAccess(app)
        fake_inv = NS(context=context)
        with self.assertRaises(TaskError) as stale_err:
            access.record_cover(
                fake_inv,
                {
                    "work_id": created_receipt["work_id"],
                    "version_id": "wrong-version",
                    "cover_asset_id": "cover-bad",
                    "cover_content_hash": hash_1,
                },
                version_id=cand_receipt["version_id"],
                content_hash="b" * 64,
            )
        self.assertEqual(stale_err.exception.code, "content_cover_stale")

        with self.assertRaises(TaskError) as bad_id_err:
            access.record_cover(
                fake_inv,
                {
                    "work_id": created_receipt["work_id"],
                    "version_id": cand_receipt["version_id"],
                    "cover_asset_id": "../../etc/passwd",
                    "cover_content_hash": hash_1,
                },
                version_id=cand_receipt["version_id"],
                content_hash="b" * 64,
            )
        self.assertEqual(bad_id_err.exception.code, "content_cover_invalid")

        # Cross-scope hash theft and hallucinated hashes MUST fail with content_cover_unverified
        # and MUST NOT consume max_covers_per_work quota.
        for bad_hash in ("fake-hash", "f" * 64, secret_hash):
            with self.assertRaises(TaskError) as unverified_err:
                access.record_cover(
                    fake_inv,
                    {
                        "work_id": created_receipt["work_id"],
                        "version_id": cand_receipt["version_id"],
                        "cover_asset_id": "cover-stolen",
                        "cover_content_hash": bad_hash,
                    },
                    version_id=cand_receipt["version_id"],
                    content_hash="b" * 64,
                    head_version=cand_receipt["version_id"],
                )
            self.assertEqual(unverified_err.exception.code, "content_cover_unverified", bad_hash)
        self.assertEqual(len(covers.list_for_version(created_receipt["work_id"], cand_receipt["version_id"])), 1)

        # Second valid scoped cover on cand_receipt succeeds (1 -> 2), third raises content_cover_limit.
        second = access.record_cover(
            fake_inv,
            {
                "work_id": created_receipt["work_id"],
                "version_id": cand_receipt["version_id"],
                "cover_asset_id": "cover-v2-alt",
                "cover_content_hash": hash_1,
            },
            version_id=cand_receipt["version_id"],
            content_hash="b" * 64,
            head_version=cand_receipt["version_id"],
        )
        self.assertEqual(second.state, "active")
        with self.assertRaises(TaskError) as limit_err:
            access.record_cover(
                fake_inv,
                {
                    "work_id": created_receipt["work_id"],
                    "version_id": cand_receipt["version_id"],
                    "cover_asset_id": "cover-v2-third",
                    "cover_content_hash": hash_3,
                },
                version_id=cand_receipt["version_id"],
                content_hash="b" * 64,
                head_version=cand_receipt["version_id"],
            )
        self.assertEqual(limit_err.exception.code, "content_cover_limit")

        # 4. ContentConsumer.adopt() catches non-TaskError DB/IO exceptions cleanly without losing manuscript.
        async def create_with_db_busy_cover(envelope):
            if not envelope.tool_history:
                return requested(ToolCall("c-busy", "content.work.create", encode({
                    "title": "封面落盘异常保正文",
                    "work_type": "随笔",
                    "chapters": [{"chapter_id": "ch-1", "text": "即便封面遇到瞬时锁冲突，正文仍必须安然无恙。"}],
                    "cover_asset_id": "cover-busy",
                    "cover_content_hash": hash_1,
                })))
            return answered("已妥善保存。")

        self.model_behavior = create_with_db_busy_cover
        with patch.object(
            ContentAccess,
            "record_cover",
            side_effect=sqlite3.OperationalError("database is locked"),
        ), self.assertLogs("astrbot_host.native_extensions.content", level="WARNING") as busy_logs:
            batch3 = host.receive(self.event("ev-cover-db-busy")).unwrap()
            state3 = await self.done(app, batch3)
        self.assertEqual(state3["state"], "complete", state3)
        self.assertTrue(any("OperationalError" in line for line in busy_logs.output), busy_logs.output)
        work3_row = self.content_port.service.repository._connection.execute(
            "SELECT * FROM content_v2_works WHERE title=?", ("封面落盘异常保正文",)
        ).fetchone()
        self.assertIsNotNone(work3_row)

        # Also verify content.work.adopt survives non-TaskError failure in on_head_adopted.
        async def adopt_with_io_err(envelope):
            stage = len(envelope.tool_history)
            materials = [
                json.loads(m.payload)["native"]["result"]
                for m in envelope.original.context.materials
                if m.owner == "content.native"
            ]
            if stage == 0:
                return requested(ToolCall("c-cand-io", "content.work.save_candidate", encode({
                    "work_id": work3_row["work_id"],
                    "base_revision": 1,
                    "base_version": work3_row["head_version"],
                    "chapters": [{"chapter_id": "ch-1", "text": "修订版正文依然落地。"}],
                })))
            if stage == 1:
                cand_ver = materials[0]["receipt"]["version_id"]
                return requested(ToolCall("c-adopt-io", "content.work.adopt", encode({
                    "work_id": work3_row["work_id"],
                    "version_id": cand_ver,
                    "expected_revision": 1,
                })))
            return answered("采用完成。")

        self.model_behavior = adopt_with_io_err
        with patch.object(
            cover_assets.ContentCoverService,
            "on_head_adopted",
            side_effect=OSError("transient disk error"),
        ), self.assertLogs("astrbot_host.native_extensions.content", level="WARNING") as adopt_io_logs:
            batch4 = host.receive(self.event("ev-adopt-io-err")).unwrap()
            state4 = await self.done(app, batch4)
        self.assertEqual(state4["state"], "complete", state4)
        self.assertTrue(any("OSError" in line for line in adopt_io_logs.output), adopt_io_logs.output)
        adopted_row = self.content_port.service.repository._connection.execute(
            "SELECT revision FROM content_v2_works WHERE work_id=?", (work3_row["work_id"],)
        ).fetchone()
        self.assertEqual(adopted_row["revision"], 2)

    async def test_scheduled_authoring_splices_direction_and_generates_or_degrades_cover(self):
        host = await self.content_host()
        await self.content_lease.start()
        app = host.application
        policy = ObjectAccessPolicy(self.runtime)
        policy.set_tier(
            self.important.subject,
            AuthorizationTier.CORE,
            expected_revision=policy.revision,
            observed_at=self.clock.now(),
        )
        core_actor = self.identity.resolve_authenticated(
            self.important.principal, observed_at=self.clock.now()
        ).unwrap()
        context = self._private_context(core_actor)
        self._configure_authoring(
            context,
            enabled=True,
            direction_prompt="体裁偏向海滨抒情散文，可分三节连载，节奏舒缓。",
            cover_enabled=True,
        )

        life = app.life_runtime.bind(context, "原角色人格")
        manager = RoleLifeManagement(app, context)
        status = manager.status(self.core)
        (await manager.command(
            self.core,
            dict(
                action="configure",
                changes={"enabled": True},
                edit_token=status["edit_token"],
                view_token=status["view_token"],
                operation_key="enable-life-1282",
            ),
        )).unwrap()
        life.refresh()

        seen_instructions = []

        async def writing_model(envelope):
            seen_instructions.append(envelope.original.instruction)
            return answered(encode({
                "title": "潮声手记",
                "work_type": "散文",
                "body": "午后的海风穿过百叶窗，在桌面投下斜斜的光影。",
                "finished": True,
            }))

        self.model_behavior = writing_model
        png_cover = _make_png_bytes((92, 132, 155), (120, 160))
        cover_hash = hashlib.sha256(png_cover).hexdigest()
        marker = store_image(self.runtime.data_root, png_cover, mime_type="image/png")

        cover_calls = []

        async def fake_generate(ctx, *, work_id, version_id, title, work_type="", body="", operation_key=""):
            cover_calls.append((work_id, version_id, title, work_type))
            return {
                "asset_id": "work-cover-" + cover_hash[:24],
                "owner": "image.native",
                "content_hash": cover_hash,
                "marker": marker.decode("ascii"),
                "mime_type": "image/png",
                "width": 120,
                "height": 160,
                "size_bytes": len(png_cover),
            }

        app.work_covers.available = lambda ctx, at=None: True
        app.work_covers.generate = fake_generate

        start = self.clock.now()
        app.calendar.command(
            context,
            identifier="write-slot-1",
            action="create",
            expected_revision=0,
            operation_key="write-slot-1",
            planning={"mode": "routine", "routine": "writing"},
            data={
                "kind": "role_plan",
                "title": "文学创作",
                "detail": "记录海边午后",
                "schedule": json.loads(encode(Schedule(start, "UTC"))),
                "duration_minutes": 30,
                "presence": "写作中",
            },
        )
        window = app.calendar.occurrences(
            context, start=start - timedelta(minutes=1), end=start + timedelta(hours=1), diagnostics=True
        )["items"][0]

        outcome = await app.scheduled_authoring.run(life, window)
        self.assertTrue(outcome.is_success, outcome)
        result = outcome.unwrap()
        self.assertEqual(result["state"], "written")
        self.assertEqual(result["cover_asset_id"], "work-cover-" + cover_hash[:24])
        self.assertEqual(len(cover_calls), 1)
        self.assertEqual(cover_calls[0][2], "潮声手记")
        # direction_prompt spliced exactly once and without short-only contradiction.
        self.assertEqual(len(seen_instructions), 1)
        self.assertEqual(seen_instructions[0].count("体裁偏向海滨抒情散文，可分三节连载，节奏舒缓。"), 1)
        self.assertNotIn("完成一篇可独立阅读的短作", seen_instructions[0])

        covers = cover_assets.ContentCoverService(self.runtime, context=context)
        attached = covers.effective(result["work_id"])
        self.assertIsNotNone(attached)
        self.assertEqual(attached.version_id, result["version_id"])
        self.assertEqual(attached.asset["asset_id"], "work-cover-" + cover_hash[:24])

        # Graceful degradation: image generation throws RuntimeError -> work STILL saves cleanly!
        async def failing_generate(*args, **kwargs):
            raise RuntimeError("image backend timed out")

        app.work_covers.generate = failing_generate
        start2 = start + timedelta(hours=2)
        self.clock.advance(timedelta(hours=2))
        app.calendar.command(
            context,
            identifier="write-slot-2",
            action="create",
            expected_revision=0,
            operation_key="write-slot-2",
            planning={"mode": "routine", "routine": "writing"},
            data={
                "kind": "role_plan",
                "title": "写一篇新作",
                "detail": "傍晚街景",
                "schedule": json.loads(encode(Schedule(start2, "UTC"))),
                "duration_minutes": 30,
                "presence": "写作中",
            },
        )
        window2 = next(
            item for item in app.calendar.occurrences(
                context, start=start2 - timedelta(minutes=1), end=start2 + timedelta(hours=1), diagnostics=True
            )["items"]
            if item["id"] == "write-slot-2"
        )
        with self.assertLogs("astrbot_host.native_extensions.scheduled_authoring", level="WARNING") as deg_logs:
            outcome2 = await app.scheduled_authoring.run(life, window2)
        self.assertTrue(outcome2.is_success, outcome2)
        result2 = outcome2.unwrap()
        self.assertEqual(result2["state"], "written")
        self.assertNotIn("cover_asset_id", result2)
        self.assertIsNone(covers.effective(result2["work_id"]))
        self.assertTrue(any("降级" in line for line in deg_logs.output), deg_logs.output)

    async def test_work_cover_generator_executes_scene_only_image_and_stores_asset(self):
        host = await self.content_host()
        app = host.application
        context = self._private_context()
        png_bytes = _make_png_bytes((75, 110, 145), (96, 128))
        content_hash = hashlib.sha256(png_bytes).hexdigest()
        descriptor = ImageDescriptor(
            position=0,
            mime_type="image/png",
            width=96,
            height=128,
            byte_count=len(png_bytes),
            content_hash=content_hash,
        )
        captured = CapturedImage(descriptor, png_bytes)
        dispatched = []

        class FakeImagePort:
            def role_image_route(self, ctx, identity=None):
                return NS(host_tool_id="native:image.generate")

            async def generate_role_image(self, run, prompt, identity, *, invocation_id, call_id, subject_mode=None):
                run.begin_effect()
                dispatched.append((prompt, identity, call_id, subject_mode))
                payload = encode({"native": {"state": "succeeded"}})
                source = SourceRecord(
                    SourceRef("native:" + invocation_id, "image.native", context.scope, VersionRef(invocation_id, 1), NOW),
                    context.audience,
                    digest(payload),
                    payload,
                )
                return ExternalToolResponse(
                    invocation_id,
                    context.key,
                    "a" * 64,
                    ProviderBinding("image.generate", "image.native", "1", "test-gen-1"),
                    "succeeded",
                    "committed",
                    source=source,
                    operation_id="op-cover-1",
                    receipt_ref="receipt-cover-1",
                    images=(captured,),
                )

        app.work_covers.port = FakeImagePort()
        asset = await app.work_covers.generate(
            context,
            work_id="work-gen-1",
            version_id="ver-gen-1",
            title="山间茶馆",
            work_type="随笔",
            body="雾气从松林间缓缓升起，茶壶发出轻响。",
            operation_key="op-key-1",
        )
        self.assertIsNotNone(asset)
        self.assertEqual(asset["asset_id"], "work-cover-" + content_hash[:24])
        self.assertEqual(asset["content_hash"], content_hash)
        self.assertEqual(asset["mime_type"], "image/png")
        self.assertEqual((asset["width"], asset["height"]), (96, 128))
        self.assertEqual(len(dispatched), 1)
        self.assertIsNone(dispatched[0][1])
        self.assertEqual(dispatched[0][3], "scene_only")
        self.assertTrue((image_root(self.runtime.data_root) / f"{content_hash}.png").is_file())


class WorksAPICoverAndSecurityTests(NativeContentFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += authoring_profiles("primary", draft_tokens=256)
        self.registry = FieldRegistry(
            version="issue-1282-api.v1",
            fields=configuration_fields(self.profiles),
        )

    def _make_controller(self, app, context):
        return NS(
            _terminated=False,
            _control_lock=asyncio.Lock(),
            runtime=self.runtime,
            session=NS(application=app),
            last_session=None,
            now=self.clock.now,
            settings=NS(
                installation_id=context.scope.installation_id,
                personas=(NS(bot_id=context.scope.bot_id, role_id=context.role_binding.role.subject_id),),
                target=lambda tid: NS(target_id=tid, bot_id=context.scope.bot_id) if tid == "t-priv" else None,
                window_link_for_target=lambda _tid: None,
            ),
            authority=NS(context=lambda _tid, _rid: context),
        )

    def _seed_work(self, context, *, title, text, key):
        repo = ContentRepository(self.runtime.data_root / "extensions" / "content")
        try:
            service = ContentService(repo, NS(check=lambda _req: None))
            owner = WorkOwner(**owner_for(context))
            origin = Origin(
                key,
                JsonObject.capture({"schema": "companion.calendar-authoring.v1", "finished": True}),
                JsonObject.capture(document(context.actor)),
                JsonObject.capture(document(context.role_binding)),
                JsonObject.capture(document(context.audience)),
            )
            contributor = JsonObject.capture({
                "kind": "role_output",
                "role": document(context.role_binding.role),
                "requested_by": document(context.actor.subject),
            })
            chapters = (Chapter("ch-1", text, title),)
            receipt = service.create(
                Call(origin, lambda: None),
                owner,
                operation_key=key,
                title=title,
                work_type="短篇小说",
                chapters=chapters,
                contributor=contributor,
                sources=(),
            )
            basis_hash = content_digest(content_manuscript(chapters))
            return receipt.work_id, receipt.version_id, basis_hash
        finally:
            repo.close()

    async def test_library_preview_cover_endpoint_and_traversal_defenses(self):
        host = await self.content_host()
        app = host.application
        context = TaskContext(
            self.important,
            require(self.identity.resolve_role(SCOPE, observed_at=self.clock.now())),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        # Enable covers for role
        owner = SparseConfigurationOwner(self.runtime)
        cfg_target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.ROLE,
            context.role_binding.role,
            bot_id=context.scope.bot_id,
        )
        owner.write(
            cfg_target,
            cover_assets.ALL_FIELDS,
            changes={cover_assets.AUTHORING_GROUP + ".cover_enabled": True},
            reset=(),
            expected_revision=owner.read(cfg_target, cover_assets.ALL_FIELDS).revision,
            observed_at=self.clock.now(),
        )

        # Create two works: one with cover, one without cover.
        work_a, ver_a, hash_a = self._seed_work(context, title="有封面之书", text="正文一", key="seed-work-a")
        work_b, ver_b, _hash_b = self._seed_work(context, title="素面之书", text="正文二", key="seed-work-b")

        png_a = _make_png_bytes((155, 118, 92), (100, 140))
        img_hash_a = hashlib.sha256(png_a).hexdigest()
        marker_a = store_image(self.runtime.data_root, png_a, mime_type="image/png")
        asset_id_a = "work-cover-" + img_hash_a[:24]
        cover_service = cover_assets.ContentCoverService(self.runtime, context=context)
        cover_service.associate(
            work_id=work_a,
            version_id=ver_a,
            basis_hash=hash_a,
            purpose="cover",
            asset={
                "asset_id": asset_id_a,
                "owner": "image.native",
                "content_hash": img_hash_a,
                "marker": marker_a.decode("ascii"),
                "mime_type": "image/png",
                "width": 100,
                "height": 140,
                "size_bytes": len(png_a),
            },
            at=self.clock.now(),
            head_version=ver_a,
        )

        controller = self._make_controller(app, context)
        api = WorksWebAPI(controller)
        role_id = context.role_binding.role.subject_id

        # 1. library() returns cover metadata + thumbnail for work_a, None/[] for work_b.
        lib_query = PluginMultiDict([("target_id", "t-priv"), ("role_id", role_id)])
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=lib_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            lib_resp = await api.library()
        self.assertEqual(lib_resp["status"], "ok", lib_resp)
        by_id = {item["work_id"]: item for item in lib_resp["data"]["works"]}
        self.assertIsNotNone(by_id[work_a]["cover"])
        self.assertEqual(by_id[work_a]["cover"]["asset_id"], asset_id_a)
        self.assertTrue(by_id[work_a]["cover"]["available"])
        self.assertTrue(by_id[work_a]["cover"]["thumbnail"].startswith("data:image/"))
        self.assertIn("/works/cover?", by_id[work_a]["cover_url"])
        self.assertEqual(len(by_id[work_a]["covers"]), 1)
        self.assertIsNone(by_id[work_b]["cover"])
        self.assertIsNone(by_id[work_b]["cover_url"])
        self.assertEqual(by_id[work_b]["covers"], [])

        # 2. preview() returns version-bound cover metadata.
        prev_query = PluginMultiDict([
            ("target_id", "t-priv"), ("role_id", role_id),
            ("work_id", work_a), ("version_id", ver_a),
        ])
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=prev_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            prev_resp = await api.preview()
        self.assertEqual(prev_resp["status"], "ok", prev_resp)
        self.assertEqual(prev_resp["data"]["cover"]["asset_id"], asset_id_a)
        self.assertEqual(len(prev_resp["data"]["chapters"]), 1)

        # 3. cover(format=json) returns JSONResponse with private/no-store + nosniff security headers.
        cover_json_query = PluginMultiDict([
            ("target_id", "t-priv"), ("role_id", role_id),
            ("work_id", work_a), ("version_id", ver_a),
            ("asset_id", asset_id_a), ("format", "json"),
        ])
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=cover_json_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            json_resp = await api.cover()
        self.assertEqual(json_resp.status_code, 200)
        self.assertEqual(json_resp.headers.get("cache-control"), "private, no-store")
        self.assertEqual(json_resp.headers.get("x-content-type-options"), "nosniff")
        json_body = _json_response_body(json_resp)
        self.assertEqual(json_body["status"], "ok", json_body)
        self.assertEqual(json_body["data"]["mime_type"], "image/png")
        self.assertTrue(json_body["data"]["data_url"].startswith("data:image/png;base64,"))
        etag = json_body["data"]["etag"]

        # 3b. Oversized cover in format=json is gracefully downscaled in worker thread under MAX_COVER_JSON_BYTES.
        large_png = _make_png_bytes((65, 95, 130), (1600, 1200))
        large_hash = hashlib.sha256(large_png).hexdigest()
        large_marker = store_image(self.runtime.data_root, large_png, mime_type="image/png")
        large_asset_id = "work-cover-large-" + large_hash[:12]
        work_big, ver_big, hash_big = self._seed_work(context, title="大图封面", text="正文三", key="seed-work-big")
        cover_service.associate(
            work_id=work_big,
            version_id=ver_big,
            basis_hash=hash_big,
            purpose="cover",
            asset={
                "asset_id": large_asset_id,
                "owner": "image.native",
                "content_hash": large_hash,
                "marker": large_marker.decode("ascii"),
                "mime_type": "image/png",
                "width": 1600,
                "height": 1200,
                "size_bytes": len(large_png),
            },
            at=self.clock.now(),
            head_version=ver_big,
        )
        big_json_query = PluginMultiDict([
            ("target_id", "t-priv"), ("role_id", role_id),
            ("work_id", work_big), ("version_id", ver_big),
            ("asset_id", large_asset_id), ("format", "json"),
        ])
        # Force compression branch by lowering MAX_COVER_JSON_BYTES below len(large_png) yet above compressed output.
        with patch.object(works_api, "MAX_COVER_JSON_BYTES", max(1024, len(large_png) - 1)), \
                patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=big_json_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            resized_resp = await api.cover()
        resized_body = _json_response_body(resized_resp)
        self.assertEqual(resized_body["status"], "ok", resized_body)
        self.assertLessEqual(max(resized_body["data"]["width"], resized_body["data"]["height"]), works_api.COVER_JSON_MAX_EDGE)
        self.assertIn(resized_body["data"]["mime_type"], ("image/webp", "image/jpeg"))
        # Impossibly small cap triggers controlled work_cover_too_large rejection.
        with patch.object(works_api, "MAX_COVER_JSON_BYTES", 8), \
                patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=big_json_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            too_big_resp = await api.cover()
        self.assertEqual(too_big_resp["status"], "error")
        self.assertEqual(too_big_resp["data"]["code"], "work_cover_too_large")

        # 3c. Thumbnail cache hit skips full disk read & SHA-256 on repeated library() calls.
        with works_api._COVER_THUMBNAIL_LOCK:
            works_api._COVER_THUMBNAIL_CACHE.clear()
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=lib_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            first_lib = await api.library()
        self.assertEqual(first_lib["status"], "ok")
        with patch.object(works_api, "_read_contained_image", side_effect=AssertionError("must not re-read on cache hit")), \
                patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=lib_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            cached_lib = await api.library()
        self.assertEqual(cached_lib["status"], "ok")
        cached_a = {item["work_id"]: item for item in cached_lib["data"]["works"]}[work_a]
        self.assertTrue(cached_a["cover"]["available"])
        self.assertEqual(cached_a["cover"]["mime_type"], "image/png")
        self.assertEqual((cached_a["cover"]["width"], cached_a["cover"]["height"]), (100, 140))
        self.assertTrue(cached_a["cover"]["thumbnail"].startswith("data:image/"))

        # 3d. library(), preview(), and cover() release controller._control_lock before blocking I/O.
        lock_states = []
        orig_attach = works_api._attach_library_covers
        orig_version_covers = works_api._version_covers
        orig_resolve = works_api._resolve_cover_file

        def spy_attach(*a, **kw):
            lock_states.append(("library", controller._control_lock.locked()))
            return orig_attach(*a, **kw)

        def spy_version_covers(*a, **kw):
            lock_states.append(("preview", controller._control_lock.locked()))
            return orig_version_covers(*a, **kw)

        def spy_resolve(*a, **kw):
            lock_states.append(("cover", controller._control_lock.locked()))
            return orig_resolve(*a, **kw)

        with patch.object(works_api, "_attach_library_covers", side_effect=spy_attach), \
                patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=lib_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            await api.library()
        with patch.object(works_api, "_version_covers", side_effect=spy_version_covers), \
                patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=prev_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            await api.preview()
        with patch.object(works_api, "_resolve_cover_file", side_effect=spy_resolve), \
                patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=cover_json_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            await api.cover()
        self.assertEqual(lock_states, [("library", False), ("preview", False), ("cover", False)])

        # 4. cover(format=raw) returns FileResponse with nosniff + ETag, and 304 on If-None-Match.
        cover_raw_query = PluginMultiDict([
            ("target_id", "t-priv"), ("role_id", role_id),
            ("work_id", work_a), ("version_id", ver_a),
            ("asset_id", asset_id_a),
        ])
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=cover_raw_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            raw_resp = await api.cover()
        self.assertEqual(raw_resp.media_type, "image/png")
        self.assertEqual(raw_resp.headers.get("x-content-type-options"), "nosniff")
        self.assertTrue(Path(raw_resp.path).resolve().is_relative_to(image_root(self.runtime.data_root).resolve()))

        with patch(
            "astrbot_host.works_api.request",
            _request_proxy("core-admin", query=cover_raw_query, headers={"If-None-Match": f'"{etag}"'}),
        ), patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            not_mod = await api.cover()
        self.assertEqual(not_mod.status_code, 304)

        # 5. Security: path traversal, unauthenticated, api_key, cross-work asset theft all rejected!
        for bad_asset in ("../../etc/passwd", "..\\windows\\win.ini", "a/b.png", ""):
            bad_q = PluginMultiDict([
                ("target_id", "t-priv"), ("role_id", role_id),
                ("work_id", work_a), ("version_id", ver_a),
                ("asset_id", bad_asset),
            ])
            with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=bad_q)), \
                    patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
                bad_resp = await api.cover()
            self.assertEqual(bad_resp["status"], "error", bad_asset)
            self.assertEqual(bad_resp["data"]["code"], "work_cover_invalid", bad_asset)

        # Cross-work theft: asset_id_a belongs to work_a, requesting it under work_b MUST fail.
        cross_q = PluginMultiDict([
            ("target_id", "t-priv"), ("role_id", role_id),
            ("work_id", work_b), ("version_id", ver_b),
            ("asset_id", asset_id_a),
        ])
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=cross_q)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            cross_resp = await api.cover()
        self.assertEqual(cross_resp["status"], "error")
        self.assertEqual(cross_resp["data"]["code"], "work_cover_not_found")

        # Unauthenticated / api_key rejected.
        for bad_user in ("", "api_key:secret"):
            with patch("astrbot_host.works_api.request", _request_proxy(bad_user, query=cover_raw_query)):
                auth_resp = await api.cover()
            self.assertEqual(auth_resp["status"], "error")
            self.assertEqual(auth_resp["data"]["code"], "dashboard_identity_required")

        # Tampered file bytes (hash mismatch) rejected safely.
        stored_file = image_root(self.runtime.data_root) / f"{img_hash_a}.png"
        stored_file.write_bytes(b"<svg><script>alert(1)</script></svg>")
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=cover_raw_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            tampered_resp = await api.cover()
        self.assertEqual(tampered_resp["status"], "error")
        self.assertEqual(tampered_resp["data"]["code"], "work_cover_not_found")

        # 6. P0-1 & P1-1 security defenses:
        # (a) Unscoped global hash on disk is NEVER readable without trusted marker or same-scope DB row.
        other_scope = ScopeRef(
            context.scope.installation_id,
            "onebot",
            ScopeKind.PRIVATE,
            "native-victim",
            "bot-victim",
            "login-victim",
            "conv-victim",
            "sess-victim",
        )
        other_context = TaskContext(
            context.actor,
            replace(context.role_binding, scope=other_scope),
            AudienceRef(other_scope, (context.actor.subject,)),
        )
        victim_png = _make_png_bytes((210, 50, 70), (80, 120))
        victim_hash = _seed_scoped_conversation_image(
            app, other_context, victim_png, source_id="victim-private-photo", at=self.clock.now()
        )
        # Even if a forged association (no marker) points at victim_hash, _resolve_cover_file MUST return None!
        forged_assoc = cover_assets.CoverAssociation(
            association_id="cover-forged",
            work_id=work_b,
            version_id=ver_b,
            basis_hash="h",
            purpose="cover",
            revision=1,
            state="active",
            attached_at=stamp(self.clock.now()),
            asset={"asset_id": "forged-victim", "owner": "image.native", "content_hash": victim_hash},
        )
        self.assertIsNone(works_api._resolve_cover_file(self.runtime, context, forged_assoc))

        # (b) Same-scope conversation_image_payloads (both marker and legacy BLOB) resolves cleanly,
        #     while oversized files are rejected via stat() BEFORE read_bytes().
        same_scope_png = _make_png_bytes((90, 160, 110), (72, 96))
        same_scope_hash = _seed_scoped_conversation_image(
            app, context, same_scope_png, source_id="own-scoped-photo", at=self.clock.now()
        )
        same_scope_assoc = cover_assets.CoverAssociation(
            association_id="cover-scoped",
            work_id=work_b,
            version_id=ver_b,
            basis_hash="h",
            purpose="cover",
            revision=1,
            state="active",
            attached_at=stamp(self.clock.now()),
            asset={"asset_id": "scoped-ok", "owner": "image.native", "content_hash": same_scope_hash},
        )
        resolved_scoped = works_api._resolve_cover_file(self.runtime, context, same_scope_assoc)
        self.assertIsNotNone(resolved_scoped)
        self.assertEqual(resolved_scoped[3], same_scope_hash)
        # Pre-read stat ceiling blocks oversized marker file without calling read_bytes().
        with patch.object(works_api, "MAX_COVER_BYTES", len(same_scope_png) - 1), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("must reject oversized before read_bytes")):
            self.assertIsNone(works_api._resolve_cover_file(self.runtime, context, same_scope_assoc))

        # Legacy BLOB row in same scope works within cap and is rejected when exceeding MAX_COVER_BYTES.
        blob_png = _make_png_bytes((140, 110, 180), (60, 80))
        blob_hash = _seed_scoped_conversation_image(
            app, context, blob_png, source_id="own-legacy-blob", at=self.clock.now(), legacy_blob=True
        )
        blob_assoc = cover_assets.CoverAssociation(
            association_id="cover-blob",
            work_id=work_b,
            version_id=ver_b,
            basis_hash="h",
            purpose="cover",
            revision=1,
            state="active",
            attached_at=stamp(self.clock.now()),
            asset={"asset_id": "scoped-blob", "owner": "image.native", "content_hash": blob_hash},
        )
        resolved_blob = works_api._resolve_cover_file(self.runtime, context, blob_assoc)
        self.assertIsNotNone(resolved_blob)
        self.assertIsNone(resolved_blob[0])
        self.assertEqual(resolved_blob[3], blob_hash)
        with patch.object(works_api, "MAX_COVER_BYTES", len(blob_png) - 1):
            self.assertIsNone(works_api._resolve_cover_file(self.runtime, context, blob_assoc))

        # (c) Intermediate parent symlink (<data_root>/media) is rejected by _safe_image_root().
        media_dir = Path(self.runtime.data_root) / "media"
        orig_is_symlink = Path.is_symlink

        def fake_media_symlink(path_self):
            if path_self == media_dir:
                return True
            return orig_is_symlink(path_self)

        with patch.object(Path, "is_symlink", fake_media_symlink):
            self.assertIsNone(works_api._safe_image_root(self.runtime.data_root))
            self.assertIsNone(works_api._resolve_cover_file(self.runtime, context, same_scope_assoc))

        # (d) library.catalogue() exposes head_created_at + non-breaking excerpt/char_count/chapter_count metadata.
        with patch("astrbot_host.works_api.request", _request_proxy("core-admin", query=lib_query)), \
                patch("astrbot_host.works_api.dashboard_operator", return_value=self.core):
            lib_after = await api.library()
        self.assertTrue(all(item.get("head_created_at") for item in lib_after["data"]["works"]))
        self.assertTrue(all("excerpt" in item and isinstance(item["excerpt"], str) for item in lib_after["data"]["works"]))
        self.assertTrue(all(isinstance(item.get("char_count"), int) and item["char_count"] >= 0 for item in lib_after["data"]["works"]))
        self.assertTrue(all(isinstance(item.get("chapter_count"), int) and item["chapter_count"] >= 1 for item in lib_after["data"]["works"]))


if __name__ == "__main__":
    unittest.main()
