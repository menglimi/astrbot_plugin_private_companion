"""Regression tests for group+QZone album aggregation, t2i backslash sanitization, and MemoryPageAPI photo export."""

from __future__ import annotations

import base64
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from PIL import Image

from tests import astrbot_data_root  # noqa: F401
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_t2i import apply_deferred_core_t2i, sanitize_markdown_for_t2i
from astrbot_host.management_identity import dashboard_operator
from astrbot_host.memory_page_api import (
    MEMORY_PAGE_PHOTO_VERSION,
    MEMORY_PLUGIN_ID,
    MemoryPageAPI,
    MemoryPageUnavailable,
)
from companion_v2.conversation.media.external_generated_album import (
    allowed_origin_keys,
    record_external_generated_image,
)
from companion_v2.conversation.media.models import ImageDescriptor
from companion_v2.conversation.media.output_settings import (
    GROUP as OUTPUT_GROUP, ImageOutputConfigurationOwner, configuration_fields as output_fields,
)
from companion_v2.execution.models import (
    TaskContext,
    TaskSpec,
    digest,
    encode,
)
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.qzone.life_images import INVOCATION_PREFIX as QZONE_INVOCATION_PREFIX, KIND as QZONE_KIND, TASK_PREFIX as QZONE_TASK_PREFIX
from companion_v2.references.daily_outfit import PREFIX as DAILY_OUTFIT_PREFIX
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.storage.image_payloads import image_root, store_image
from companion_v2.storage.runtime import StorageRuntime
from tests import test_core_reply_images as _core_reply_images_mod


def _png_bytes(color: str, size: tuple[int, int] = (256, 256)) -> bytes:
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return stream.getvalue()


def _derive_context(
    base: TaskContext,
    *,
    kind: ScopeKind,
    native_scope_id: str,
    role_id: str | None = None,
    peer_id: str = "user-other",
) -> TaskContext:
    scope = replace(
        base.scope,
        kind=kind,
        native_scope_id=native_scope_id,
        conversation_id=f"conv-{native_scope_id}",
        session_id=f"sess-{native_scope_id}",
    )
    inst = scope.installation_id
    role_subject = (
        SubjectRef(inst, SubjectKind.BOT, role_id)
        if role_id is not None
        else base.role_binding.role
    )
    role_binding = replace(base.role_binding, scope=scope, role=role_subject)
    if kind is ScopeKind.GROUP:
        audience = AudienceRef(
            scope,
            (SubjectRef(inst, SubjectKind.GROUP, native_scope_id), base.actor.subject),
        )
        actor = base.actor
    else:
        peer = SubjectRef(inst, SubjectKind.HUMAN, peer_id)
        audience = AudienceRef(scope, (peer,))
        actor = replace(base.actor, subject=peer)
    return TaskContext(actor, role_binding, audience)


class _CoreReplyImageHarness(_core_reply_images_mod.CoreReplyImagesTests):
    """Reuse CoreReplyImagesTests fixture without re-running its unrelated test methods."""


for _attr in [name for name in dir(_CoreReplyImageHarness) if name.startswith("test_")]:
    setattr(_CoreReplyImageHarness, _attr, None)


class GroupAndQzoneAlbumAggregationTests(_CoreReplyImageHarness):
    async def test_dashboard_aggregates_group_and_qzone_while_chat_turn_stays_isolated(self):
        # 1. Generate a private native image using the existing harness.
        self.configure_images(ImageOutputConfigurationOwner(self.runtime), output_fields(),
                              {OUTPUT_GROUP + ".inspect_generated_image": True})
        event, request = self.prepare("album-priv-1")
        priv_res = self.result(
            await self.call(event, request, "image.generate", {"prompt": "私聊花园"}, "gen-priv"),
            "red",
        )
        priv_image_id = f"generated-image:{priv_res['invocation_id']}:0"

        # 2. Seed a group native image for the SAME role + account/bot in group "group-9001"
        #    by duplicating the governed native operation ledger under a group TaskContext.
        from companion_v2.conversation.native_tool_results import PREFIX as NATIVE_PREFIX
        from companion_v2.conversation.media import native_generated_album
        from companion_v2.sources.models import SourceRecord

        at = self.clock.now()
        priv_op = native_generated_album._operation_or_none(self.runtime, priv_res["invocation_id"])
        priv_task_row = self.runtime.read_one(
            "SELECT * FROM execution_tasks WHERE task_id = ?",
            (priv_op["task_id"],),
        )
        priv_task_doc = json.loads(priv_task_row["record_json"])
        group_ctx = _derive_context(
            self.context,
            kind=ScopeKind.GROUP,
            native_scope_id="group-9001",
        )
        other_role_group_ctx = _derive_context(
            self.context,
            kind=ScopeKind.GROUP,
            native_scope_id="group-9001",
            role_id="other-role-beta",
        )

        # Record external images in private, group-9001 (same role), group-9002 (same role), and other role.
        group_ctx_2 = _derive_context(
            self.context,
            kind=ScopeKind.GROUP,
            native_scope_id="group-9002",
        )
        with self.runtime.transaction() as conn:
            for idx, ctx in enumerate((group_ctx, group_ctx_2, other_role_group_ctx), 1):
                conn.execute(
                    """INSERT INTO conversation_native_turns(
                           turn_id, context_key, context_json, role_instruction,
                           observed_at, generation_state, phase_at
                       ) VALUES (?, ?, ?, '', ?, 'completed', ?)""",
                    (
                        f"turn-grp-{idx}",
                        ctx.key,
                        encode(ctx),
                        (at + timedelta(seconds=idx)).isoformat(),
                        (at + timedelta(seconds=idx)).isoformat(),
                    ),
                )

        ext_grp_1 = record_external_generated_image(
            self.runtime,
            origin_key=group_ctx.key,
            content=_png_bytes("#2266aa"),
            created_at=(at + timedelta(seconds=10)).isoformat(),
            tool_name="nai_draw",
            prompt="群聊一号湖畔晚霞",
        )
        ext_grp_2 = record_external_generated_image(
            self.runtime,
            origin_key=group_ctx_2.key,
            content=_png_bytes("#22aa66"),
            created_at=(at + timedelta(seconds=11)).isoformat(),
            tool_name="nai_draw",
            prompt="群聊二号清晨音乐厅",
        )
        ext_other_role = record_external_generated_image(
            self.runtime,
            origin_key=other_role_group_ctx.key,
            content=_png_bytes("#aa2288"),
            created_at=(at + timedelta(seconds=12)).isoformat(),
            tool_name="nai_draw",
            prompt="其他角色的群聊图",
        )

        # Seed a native group-generated image under group_ctx (valid governed source + execution_task + payload).
        group_inv_id = "inv-group-native-001"
        group_task_id = "task-group-native-001"
        group_op_id = "op-group-native-001"
        group_receipt_ref = "rcpt-group-native-001"
        group_img_bytes = _png_bytes("#cc8822", (40, 30))
        group_img_hash = hashlib.sha256(group_img_bytes).hexdigest()
        group_art_id = "imgart_group_native_001"
        group_desc = ImageDescriptor(0, "image/png", 40, 30, len(group_img_bytes), group_img_hash)

        priv_parent_doc = json.loads(priv_op["result_source_json"])
        orig_source_row = self.runtime.read_one(
            "SELECT * FROM sources WHERE source_id = ? AND lineage_id = ? AND source_revision = ?",
            (
                priv_parent_doc["source_id"],
                priv_parent_doc["version"]["lineage_id"],
                priv_parent_doc["version"]["revision"],
            ),
        )
        orig_payload_str = json.loads(orig_source_row["payload_json"])
        orig_payload = json.loads(orig_payload_str) if isinstance(orig_payload_str, str) else orig_payload_str
        group_payload_dict = {
            "native": {
                **orig_payload["native"],
                "operation_id": group_op_id,
                "receipt_ref": group_receipt_ref,
                "result": {
                    "operation_id": group_op_id,
                    "original_invocation_id": group_inv_id,
                    "operation": "generate",
                    "artifact_ids": [group_art_id],
                },
                "artifacts": [
                    {
                        "artifact_id": group_art_id,
                        "operation_id": group_op_id,
                        "content_hash": group_img_hash,
                        "mime_type": "image/png",
                        "size_bytes": len(group_img_bytes),
                    }
                ],
            }
        }
        group_payload_str = encode(group_payload_dict)
        from companion_v2.foundation.refs import SourceRef, VersionRef
        group_parent_ref = SourceRef(
            "src-group-native-001",
            orig_source_row["owner"],
            group_ctx.scope,
            VersionRef("lin-group-native-001", 1),
            at + timedelta(seconds=15),
        )
        group_source_rec = SourceRecord(
            reference=group_parent_ref,
            audience=group_ctx.audience,
            content_hash=digest(group_payload_str),
            payload=group_payload_str,
        )
        group_result_hash = digest(group_source_rec)
        group_created = (at + timedelta(seconds=15)).isoformat()
        group_spec = TaskSpec(
            group_task_id,
            group_ctx,
            priv_task_doc["definition"]["kind"],
            group_inv_id,
            "idem-group-native-001",
            at + timedelta(seconds=15),
            at + timedelta(seconds=315),
        )
        group_task_record = {
            **priv_task_doc,
            "spec": json.loads(encode(group_spec)),
            "effect": "committed",
            "operation_id": group_op_id,
            "result_ref": group_inv_id,
            "receipt_ref": group_receipt_ref,
        }
        priv_raw_meta = json.loads(
            self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (NATIVE_PREFIX + priv_res["invocation_id"],),
            )["value"]
        )
        group_op_doc = {
            **priv_raw_meta,
            "invocation_id": group_inv_id,
            "task_id": group_task_id,
            "origin_key": group_ctx.key,
            "state": "succeeded",
            "effect": "committed",
            "source": json.loads(encode(group_parent_ref)),
            "source_hash": group_result_hash,
            "arguments_json": json.dumps({"prompt": "群聊原生画廊测试"}, ensure_ascii=False),
            "result": {
                **(priv_raw_meta.get("result") or {}),
                "state": "succeeded",
                "effect": "committed",
                "invocation_id": group_inv_id,
                "operation_id": group_op_id,
                "receipt_ref": group_receipt_ref,
            },
            "images": [json.loads(encode(group_desc))],
        }

        with self.runtime.transaction() as conn:
            # Insert parent source, child image source, child asset, payload, execution_task, metadata.
            for s_id, l_id, s_rev, payload_txt, c_hash in (
                (
                    group_parent_ref.source_id,
                    group_parent_ref.version.lineage_id,
                    group_parent_ref.version.revision,
                    encode(group_payload_str),
                    group_source_rec.content_hash,
                ),
                (
                    "src-group-img-001",
                    "lin-group-img-001",
                    1,
                    "{}",
                    digest("{}"),
                ),
            ):
                conn.execute(
                    """INSERT INTO sources(
                           source_id, lineage_id, source_revision, owner, installation_id, platform,
                           scope_kind, native_scope_id, bot_id, account_id, conversation_id, session_id,
                           issued_at, expires_at, recipients_json, content_hash, payload_json,
                           state, governance_revision, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 1, ?, ?)""",
                    (
                        s_id,
                        l_id,
                        s_rev,
                        orig_source_row["owner"],
                        group_ctx.scope.installation_id,
                        group_ctx.scope.platform,
                        group_ctx.scope.kind.value,
                        group_ctx.scope.native_scope_id,
                        group_ctx.scope.bot_id,
                        group_ctx.scope.account_id,
                        group_ctx.scope.conversation_id,
                        group_ctx.scope.session_id,
                        group_parent_ref.issued_at.isoformat(),
                        None,
                        encode(list(group_ctx.audience.recipients)),
                        c_hash,
                        payload_txt,
                        group_created,
                        group_created,
                    ),
                )
            conn.execute(
                """INSERT INTO assets(
                       asset_id, lineage_id, asset_revision, owner, installation_id, platform,
                       scope_kind, native_scope_id, bot_id, account_id, conversation_id, session_id,
                       recipients_json, content_hash, state, governance_revision, created_at, updated_at
                   ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 1, ?, ?)""",
                (
                    "asset-group-img-001",
                    "lin-asset-group-001",
                    orig_source_row["owner"],
                    group_ctx.scope.installation_id,
                    group_ctx.scope.platform,
                    group_ctx.scope.kind.value,
                    group_ctx.scope.native_scope_id,
                    group_ctx.scope.bot_id,
                    group_ctx.scope.account_id,
                    group_ctx.scope.conversation_id,
                    group_ctx.scope.session_id,
                    encode(list(group_ctx.audience.recipients)),
                    group_img_hash,
                    group_created,
                    group_created,
                ),
            )
            conn.execute(
                "INSERT INTO conversation_image_payloads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    group_parent_ref.source_id,
                    group_parent_ref.version.lineage_id,
                    group_parent_ref.version.revision,
                    0,
                    "src-group-img-001",
                    "lin-group-img-001",
                    1,
                    "asset-group-img-001",
                    "lin-asset-group-001",
                    1,
                    encode(group_desc),
                    store_image(self.runtime.data_root, group_img_bytes, mime_type="image/png"),
                ),
            )
            conn.execute(
                """INSERT INTO execution_tasks(
                       task_id, origin_key, kind, lane, dedupe_key, request_hash, revision,
                       state, generation, attempt_no, attempt_id, next_run_at, deadline_at,
                       created_at, updated_at, record_json
                   ) VALUES (?, ?, ?, 'foreground', ?, 'req-grp-1', 1,
                             'succeeded', 1, 1, 'att-grp-1', ?, ?, ?, ?, ?)""",
                (
                    group_task_id,
                    group_ctx.key,
                    priv_task_doc["definition"]["kind"],
                    "idem-group-native-001",
                    group_created,
                    (at + timedelta(seconds=315)).isoformat(),
                    group_created,
                    group_created,
                    encode(group_task_record),
                ),
            )
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (NATIVE_PREFIX + group_inv_id, encode(group_op_doc)),
            )

        # 3. Seed a QZone life image generated from a DIFFERENT private peer window of the same role.
        other_priv_ctx = _derive_context(
            self.context,
            kind=ScopeKind.PRIVATE,
            native_scope_id="private-peer-other",
            peer_id="user-other",
        )
        qzone_op_key = "qzone-life-op-001"
        qzone_suffix = digest([other_priv_ctx.key, qzone_op_key])
        qzone_task_id = QZONE_TASK_PREFIX + qzone_suffix
        qzone_inv_id = QZONE_INVOCATION_PREFIX + qzone_suffix
        qzone_img_bytes = _png_bytes("#55aa44", (44, 34))
        qzone_img_hash = hashlib.sha256(qzone_img_bytes).hexdigest()
        qzone_created = (at + timedelta(seconds=20)).isoformat()
        qzone_spec = TaskSpec(
            qzone_task_id,
            other_priv_ctx,
            QZONE_KIND,
            qzone_inv_id,
            qzone_op_key,
            at + timedelta(seconds=20),
            at + timedelta(seconds=320),
        )
        qzone_record = {
            "spec": json.loads(encode(qzone_spec)),
            "effect": "committed",
            "result_ref": qzone_inv_id,
            "operation_id": "op-qzone-001",
            "receipt_ref": "rcpt-qzone-001",
        }
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO execution_tasks(
                       task_id, origin_key, kind, lane, dedupe_key, request_hash, revision,
                       state, generation, attempt_no, attempt_id, next_run_at, deadline_at,
                       created_at, updated_at, record_json
                   ) VALUES (?, ?, ?, 'background', ?, 'req-qz-1', 1,
                             'succeeded', 1, 1, 'att-qz-1', ?, ?, ?, ?, ?)""",
                (
                    qzone_task_id,
                    other_priv_ctx.key,
                    QZONE_KIND,
                    qzone_op_key,
                    qzone_created,
                    (at + timedelta(seconds=320)).isoformat(),
                    qzone_created,
                    qzone_created,
                    encode(qzone_record),
                ),
            )
        generated = self.app.messages.generated_images
        generated.read_qzone_life_image = lambda spec, op_id, rcpt, load_content=True: (
            {
                "media_type": "image/png",
                "width": 44,
                "height": 34,
                "size_bytes": len(qzone_img_bytes),
                "sha256": qzone_img_hash,
            },
            qzone_img_bytes if load_content else b"",
        )
        generated.read_qzone_life_image_prompt = lambda spec, op_id, rcpt: "雨后的维也纳老城街角与一杯热茶"
        qzone_image_id = f"generated-image:{qzone_inv_id}:0"
        group_native_image_id = f"generated-image:{group_inv_id}:0"
        query_at = at + timedelta(seconds=60)

        # Verify A: Chat-turn LLM isolation is 100% untouched (default include_groups=False).
        chat_page = generated.album_page(self.context, query_at, limit=24)
        chat_ids = {item.image_id for item in chat_page["items"]}
        self.assertIn(priv_image_id, chat_ids)
        self.assertIn(qzone_image_id, chat_ids)  # QZone life image shared across same-role private windows
        self.assertNotIn(group_native_image_id, chat_ids)
        self.assertNotIn(ext_grp_1["image_id"], chat_ids)
        self.assertNotIn(ext_grp_2["image_id"], chat_ids)
        self.assertNotIn(ext_other_role["image_id"], chat_ids)
        # External allowed_origin_keys stays strictly single-window!
        self.assertNotIn(group_ctx.key, allowed_origin_keys(self.runtime, self.context))

        # Verify B: QZone album_prompt_excerpt works!
        self.assertEqual(
            generated.album_prompt_excerpt(self.context, query_at, qzone_image_id),
            "雨后的维也纳老城街角与一杯热茶",
        )

        # Verify C: Dashboard ReferenceMaterialManagement aggregates private + group native + group external + QZone
        # while NEVER leaking another role's group images.
        manager = ReferenceMaterialManagement(self.app)
        operator = dashboard_operator(self.runtime, "album-admin", at=query_at)
        all_resp = manager.album(operator, self.context, at=query_at, limit=24)
        all_by_id = {entry["image_id"]: entry for entry in all_resp["items"]}
        self.assertEqual(
            set(all_by_id),
            {priv_image_id, group_native_image_id, ext_grp_1["image_id"], ext_grp_2["image_id"], qzone_image_id},
        )
        self.assertEqual(all_resp["total"], 5)
        self.assertNotIn(ext_other_role["image_id"], all_by_id)

        self.assertEqual(all_by_id[priv_image_id]["origin_kind"], "private")
        self.assertEqual(all_by_id[group_native_image_id]["origin_kind"], "group")
        self.assertEqual(all_by_id[group_native_image_id]["origin_scope_id"], "group-9001")
        self.assertEqual(all_by_id[ext_grp_1["image_id"]]["origin_kind"], "group")
        self.assertEqual(all_by_id[ext_grp_1["image_id"]]["origin_scope_id"], "group-9001")
        self.assertEqual(all_by_id[ext_grp_2["image_id"]]["origin_kind"], "group")
        self.assertEqual(all_by_id[ext_grp_2["image_id"]]["origin_scope_id"], "group-9002")
        self.assertEqual(all_by_id[qzone_image_id]["origin_kind"], "qzone")

        # Verify D: origin_kind and origin_scope_id filtering agree between items and total.
        group_only = manager.album(operator, self.context, at=query_at, limit=24, origin_kind="group")
        self.assertEqual(
            {entry["image_id"] for entry in group_only["items"]},
            {group_native_image_id, ext_grp_1["image_id"], ext_grp_2["image_id"]},
        )
        self.assertEqual(group_only["total"], 3)

        group_9001 = manager.album(
            operator, self.context, at=query_at, limit=24, origin_kind="group", origin_scope_id="group-9001",
        )
        self.assertEqual(
            {entry["image_id"] for entry in group_9001["items"]},
            {group_native_image_id, ext_grp_1["image_id"]},
        )
        self.assertEqual(group_9001["total"], 2)

        qzone_only = manager.album(operator, self.context, at=query_at, limit=24, origin_kind="qzone")
        self.assertEqual([entry["image_id"] for entry in qzone_only["items"]], [qzone_image_id])
        self.assertEqual(qzone_only["total"], 1)

        priv_only = manager.album(operator, self.context, at=query_at, limit=24, origin_kind="private")
        self.assertEqual([entry["image_id"] for entry in priv_only["items"]], [priv_image_id])
        self.assertEqual(priv_only["total"], 1)

        # Verify E: Dashboard full-image read works for group native, group external, and QZone!
        for target_id, expected_kind in (
            (group_native_image_id, "group"),
            (ext_grp_1["image_id"], "group"),
            (qzone_image_id, "qzone"),
        ):
            full = manager.album_image(operator, self.context, at=query_at, image_id=target_id)
            self.assertEqual(full["origin_kind"], expected_kind)
            self.assertTrue(full["data_url"].startswith("data:image/png;base64,"))


class CoreReplyT2ISanitizeTests(unittest.IsolatedAsyncioTestCase):
    def test_windows_trailing_backslash_inline_code_is_safely_padded_and_idempotent(self):
        raw = (
            "目录位于 `runtime\\media\\generated-album\\<role_id>\\` "
            "和 `media\\images\\<sha256>.png`，表前缀 `astrbot.core-tool.*` 与 `C:\\`。"
        )
        sanitized = sanitize_markdown_for_t2i(raw)
        self.assertIn("`` runtime\\media\\generated-album\\<role_id>\\ ``", sanitized)
        self.assertIn("`` C:\\ ``", sanitized)
        # Normal inline spans without trailing backslash remain untouched.
        self.assertIn("`media\\images\\<sha256>.png`", sanitized)
        self.assertIn("`astrbot.core-tool.*`", sanitized)
        # No backslash directly precedes a closing backtick anywhere.
        self.assertNotIn("\\`", sanitized)
        # Idempotent on repeated calls.
        self.assertEqual(sanitize_markdown_for_t2i(sanitized), sanitized)

    def test_fenced_code_blocks_and_escaped_backticks_remain_untouched(self):
        raw = (
            "普通转义 \\`C:\\temp\\\\` 不改。\n"
            "```powershell\n"
            "dir `C:\\foo\\bar\\`\n"
            "```\n"
            "外部 `media\\out\\` 会保护。"
        )
        sanitized = sanitize_markdown_for_t2i(raw)
        self.assertIn("```powershell\ndir `C:\\foo\\bar\\`\n```", sanitized)
        self.assertIn("普通转义 \\`C:\\temp\\\\` 不改。", sanitized)
        self.assertIn("外部 `` media\\out\\ `` 会保护。", sanitized)

    async def test_apply_deferred_core_t2i_passes_sanitized_markdown_to_renderer(self):
        raw_text = "请检查目录 `media\\conversation-images\\` 下的 `<sha256>.png` 与 `astrbot.core-tool.*` 文件。" + ("说明" * 40)
        part = MessageChain([Plain(raw_text)])
        event = SimpleNamespace(
            _extras={
                CORE_REPLY_CONTEXT_EXTRA: {
                    "_deferred_t2i": {
                        "enabled": True,
                        "mode": "per_segment",
                        "word_threshold": 50,
                        "use_network": False,
                        "template_name": "base",
                        "endpoint": "",
                        "use_file_service": False,
                        "callback_api_base": "",
                    }
                }
            },
            get_extra=lambda key, default=None: event._extras.get(key, default),
        )
        render_mock = AsyncMock(return_value="https://example.invalid/rendered.png")
        with patch("astrbot.core.html_renderer.render_t2i", render_mock):
            rendered = await apply_deferred_core_t2i(event, part)
        render_mock.assert_awaited_once()
        passed_markdown = render_mock.await_args.args[0]
        self.assertIn("`` media\\conversation-images\\ ``", passed_markdown)
        self.assertIn("`<sha256>.png`", passed_markdown)
        self.assertNotEqual(rendered, part)


class MemoryPagePhotoExportTests(unittest.IsolatedAsyncioTestCase):
    async def test_export_snapshot_and_read_photo_return_verified_photos_without_paths(self):
        with tempfile.TemporaryDirectory(prefix="companion-v2-mem-photos-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-photo")
            try:
                outfit_bytes = _png_bytes("#338844", (48, 48))
                outfit_hash = hashlib.sha256(outfit_bytes).hexdigest()
                outfit_marker = store_image(runtime.data_root, outfit_bytes, mime_type="image/png").decode("ascii")

                recent_bytes = _png_bytes("#3355aa", (64, 48))
                recent_hash = hashlib.sha256(recent_bytes).hexdigest()
                recent_marker = store_image(runtime.data_root, recent_bytes, mime_type="image/png").decode("ascii")

                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (
                            f"{DAILY_OUTFIT_PREFIX}owner1234:2026-11-28",
                            json.dumps({
                                "photo": {
                                    "marker": outfit_marker,
                                    "content_hash": outfit_hash,
                                    "created_at": "2026-11-28T01:30:00+00:00",
                                    "mime_type": "image/png",
                                }
                            }),
                        ),
                    )
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (
                            f"external-generated-album.v1:origin-a:2026-11-28T05:00:00+00:00:{recent_hash[:12]}",
                            json.dumps({
                                "origin_key": "origin-a",
                                "marker": recent_marker,
                                "content_hash": recent_hash,
                                "created_at": "2026-11-28T05:00:00+00:00",
                                "mime_type": "image/png",
                            }),
                        ),
                    )

                api = MemoryPageAPI(SimpleNamespace(runtime=runtime))
                snapshot = await api.export_snapshot(
                    target_plugin_id=MEMORY_PLUGIN_ID,
                    selected_date="2026-11-28",
                )
                self.assertIn("2026-11-28", snapshot["available_dates"])
                photos = snapshot["day"]["photos"]
                self.assertEqual(len(photos), 2)
                by_kind = {item["kind"]: item for item in photos}
                self.assertEqual(set(by_kind), {"daily_outfit", "recent_photo"})

                # Verify exact contract fields and zero filesystem paths in snapshot JSON.
                serialized = json.dumps(snapshot, ensure_ascii=False).lower()
                self.assertNotIn(tmp.lower().replace("\\", "/"), serialized.replace("\\\\", "/"))
                self.assertNotIn("conversation-images", serialized)
                self.assertNotIn("pcimg1", serialized)

                photo_id_re = re.compile(r"^photo_[A-Za-z0-9_-]{22}$")
                photo_ref_re = re.compile(rf"^mphoto_{api.instance_generation[:12]}_[A-Za-z0-9_-]{{22}}$")
                expected_keys = {"id", "date", "kind", "generated_at", "available", "error_code", "photo_ref"}
                for item in photos:
                    self.assertEqual(set(item), expected_keys)
                    self.assertRegex(item["id"], photo_id_re)
                    self.assertRegex(item["photo_ref"], photo_ref_re)
                    self.assertEqual(item["date"], "2026-11-28")
                    self.assertIs(item["available"], True)
                    self.assertEqual(item["error_code"], "")

                # Verify read_photo returns exact companion.memory-page-photo.v1 contract.
                read_outfit = await api.read_photo(
                    target_plugin_id=MEMORY_PLUGIN_ID,
                    photo_ref=by_kind["daily_outfit"]["photo_ref"],
                )
                self.assertEqual(
                    set(read_outfit),
                    {
                        "version",
                        "source_plugin_id",
                        "instance_generation",
                        "photo_ref",
                        "mime_type",
                        "size",
                        "sha256",
                        "content_base64",
                    },
                )
                self.assertEqual(read_outfit["version"], MEMORY_PAGE_PHOTO_VERSION)
                self.assertEqual(read_outfit["mime_type"], "image/png")
                self.assertEqual(read_outfit["size"], len(outfit_bytes))
                self.assertEqual(read_outfit["sha256"], outfit_hash)
                self.assertEqual(base64.b64decode(read_outfit["content_base64"], validate=True), outfit_bytes)

                # Verify error codes for invalid / stale / unknown photo_refs and tampered file.
                with self.assertRaises(MemoryPageUnavailable) as invalid_err:
                    await api.read_photo(target_plugin_id=MEMORY_PLUGIN_ID, photo_ref="../etc/passwd")
                self.assertEqual(invalid_err.exception.code, "memory_page_photo_ref_invalid")

                wrong_gen = ("0" * 12) if not api.instance_generation.startswith("0" * 12) else ("f" * 12)
                with self.assertRaises(MemoryPageUnavailable) as stale_err:
                    await api.read_photo(
                        target_plugin_id=MEMORY_PLUGIN_ID,
                        photo_ref=f"mphoto_{wrong_gen}_abcdefghijklmnopqrstuv",
                    )
                self.assertEqual(stale_err.exception.code, "memory_page_photo_ref_stale")

                with self.assertRaises(MemoryPageUnavailable) as expired_err:
                    await api.read_photo(
                        target_plugin_id=MEMORY_PLUGIN_ID,
                        photo_ref=f"mphoto_{api.instance_generation[:12]}_abcdefghijklmnopqrstuv",
                    )
                self.assertEqual(expired_err.exception.code, "memory_page_photo_ref_expired")

                # Tamper file on disk -> read_photo must detect hash mismatch.
                img_file = image_root(runtime.data_root) / f"{recent_hash}.png"
                img_file.write_bytes(_png_bytes("#ff0000", (16, 16)))
                with self.assertRaises(MemoryPageUnavailable) as changed_err:
                    await api.read_photo(
                        target_plugin_id=MEMORY_PLUGIN_ID,
                        photo_ref=by_kind["recent_photo"]["photo_ref"],
                    )
                self.assertEqual(changed_err.exception.code, "memory_page_photo_changed")
            finally:
                runtime.close()

    async def test_traversal_marker_and_corrupted_file_are_never_exported_as_available(self):
        with tempfile.TemporaryDirectory(prefix="companion-v2-mem-sec-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-sec")
            try:
                secret_file = Path(tmp) / "outside.png"
                secret_bytes = _png_bytes("#990000")
                secret_file.write_bytes(secret_bytes)
                secret_hash = hashlib.sha256(secret_bytes).hexdigest()
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (
                            f"{DAILY_OUTFIT_PREFIX}owner1234:2026-11-29",
                            json.dumps({
                                "photo": {
                                    "marker": "\x00PCIMG1/../../outside.png",
                                    "content_hash": secret_hash,
                                    "created_at": "2026-11-29T01:30:00+00:00",
                                    "mime_type": "image/png",
                                }
                            }),
                        ),
                    )
                api = MemoryPageAPI(SimpleNamespace(runtime=runtime))
                snapshot = await api.export_snapshot(
                    target_plugin_id=MEMORY_PLUGIN_ID,
                    selected_date="2026-11-29",
                )
                self.assertEqual(snapshot["day"]["photos"], [])
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
